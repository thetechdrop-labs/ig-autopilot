"""Wächter: öffnet ein GitHub-Issue, wenn der Autopilot ausfällt (24 h keine media_id oder >= 3 Fehler heute).
Läuft stündlich (waechter.yml). Höchstens ein offenes Issue; keine Wiederholung bei Fehlern."""
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone

from . import pruefen, stadt_ids, takt
from .konfig import ROOT, lade_config

LABEL = "autopilot-ausfall"
MAX_ALTER = timedelta(hours=24)
MAX_FEHLER = 3
PUFFER = timedelta(minutes=90)   # ein Slot gilt erst 90 Min nach seiner Zeit als verpasst
NOT_AUS = "gh variable set POSTEN_AN -b nein -R {repo}"


def _zeit(s):
    try:
        z = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        return z if z.tzinfo else z.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def log_zeit(p):
    """Zeitpunkt (UTC) eines Log-Eintrags: ISO-Zeitstempel in `zeit`, oder Datum + `zeit` (HH:MM). Liegt die Uhrzeit vor
    dem Slot (Lauf nach Mitternacht für den 23:10-Slot), gehört sie zum Folgetag. None, wenn nicht bildbar."""
    zeit = str(p.get("zeit") or "")
    if len(zeit) == 5 and zeit[2] == ":":
        slot = str(p.get("slot") or "")
        try:
            z = datetime.fromisoformat(f"{p.get('datum')}T{zeit}:00+00:00")
        except ValueError:
            return None
        if len(slot) == 5 and slot[2] == ":" and zeit < slot and int(slot[:2]) - int(zeit[:2]) > 12:
            z += timedelta(days=1)
        return z
    return _zeit(zeit) if zeit else None


def git_zeit(media_id=None, root=ROOT):
    """Commit-Zeit: die Zeile mit media_id eingefügt hat (sonst letzter Commit auf posts.jsonl); None bei Fehler."""
    for args in ([["log", "-1", "--format=%cI", f"-S\"media_id\": \"{media_id}\"", "--", "log/posts.jsonl"]]
                 if media_id else []) + [["log", "-1", "--format=%cI", "--", "log/posts.jsonl"]]:
        try:
            r = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, timeout=30)
            if r.returncode == 0 and r.stdout.strip():
                return _zeit(r.stdout.strip())
        except (OSError, subprocess.SubprocessError):
            pass
    return None


def faellige_slots(config, insights, posten, jetzt):
    """Slots (datetime UTC) aus gestern und heute, die im Fenster der letzten 24 h lagen und samt Puffer vorbei sind.
    Plan wie run.py: takt.waehle_slots plus Karussell-Slot, wenn karussell.an."""
    slots = config.get("slots_utc") or []
    kar = config.get("karussell") if isinstance(config.get("karussell"), dict) else {}
    kslot = kar.get("slot") if kar.get("an") is True and kar.get("slot") in slots else None
    out = []
    for tage in (1, 0):
        tag = (jetzt - timedelta(days=tage)).date()
        datum = tag.isoformat()
        ziel = takt.tagesziel(config, insights, datum)
        plan = takt.waehle_slots(config, insights, posten, datum, min(ziel, 5) if kslot else ziel,
                                 ohne=(kslot,) if kslot else ())
        if kslot:
            plan = plan + [kslot]
        for sl in plan:
            h, m = (int(x) for x in sl.split(":"))
            z = datetime(tag.year, tag.month, tag.day, h, m, tzinfo=timezone.utc)
            if jetzt - MAX_ALTER <= z and z + PUFFER <= jetzt:
                out.append(z)
    return sorted(out)


def _slot_war_faellig(config, insights, posten, jetzt):
    if config is None:
        return True
    try:
        return bool(faellige_slots(config, list(insights), posten, jetzt))
    except Exception:   # Plan nicht berechenbar: lieber melden als schweigen
        return True


def befunde(posten, jetzt, zeit_fn=git_zeit, config=None, insights=()):
    """Liste von Befund-Texten (leer = alles ok). Ohne jede media_id im Log: kein Befund (frisches Repo).
    Mit `config`: 24-h-Alarm nur, wenn im Fenster ein Slot fällig war (Slots dürfen > 24 h auseinanderliegen)."""
    out = []
    mit = [p for p in posten if p.get("media_id") and not stadt_ids.ist_test_eintrag(p)]   # Testposts verdecken keinen Ausfall
    if mit:
        letzte = mit[-1]
        z = log_zeit(letzte)
        z = z or zeit_fn(letzte["media_id"])
        if z is not None and jetzt - z > MAX_ALTER and _slot_war_faellig(config, insights, posten, jetzt):
            out.append(f"Seit über 24 h keine neue media_id (letzte: {z.strftime('%Y-%m-%d %H:%M')} UTC)")
    heute = jetzt.strftime("%Y-%m-%d")
    n = sum(1 for p in posten if p.get("datum") == heute and p.get("fehler") and not stadt_ids.ist_test_eintrag(p))
    if n >= MAX_FEHLER:
        out.append(f"{n} Fehler-Einträge am {heute}")
    return out


def gh(args, env=None):
    return subprocess.run(["gh", *args], capture_output=True, text=True, timeout=60, env=env)


def lauf(posten, jetzt, env, runner=gh, zeit_fn=git_zeit, ausgabe=print, config=None, insights=()):
    """True, wenn ein Issue angelegt wurde."""
    if env.get("POSTEN_AN") == "nein":
        ausgabe("Posten bewusst aus (POSTEN_AN=nein): kein Issue.")
        return False
    b = befunde(posten, jetzt, zeit_fn, config, insights)
    if not b:
        ausgabe("ok")
        return False
    r = runner(["issue", "list", "--label", LABEL, "--state", "open", "--json", "number", "--limit", "1"])
    if r.returncode != 0:
        ausgabe("::warning::gh issue list fehlgeschlagen, kein Issue")
        return False
    if r.stdout.strip() not in ("", "[]"):
        ausgabe("Offenes Issue vorhanden: kein neues.")
        return False
    runner(["label", "create", LABEL, "--description", "Autopilot-Ausfall", "--color", "B60205"])  # existiert evtl. schon
    repo = env.get("GITHUB_REPOSITORY") or f"{lade_config(overlay=False).get('owner')}/{lade_config(overlay=False).get('repo')}"
    body = ("Befund:\n" + "\n".join(f"- {x}" for x in b)
            + f"\n\nNot-Aus (Posten stoppen):\n\n    {NOT_AUS.format(repo=repo)}\n")
    r = runner(["issue", "create", "--title", f"Autopilot: Ausfall {jetzt.strftime('%Y-%m-%d')}",
                "--label", LABEL, "--body", body])
    ausgabe("Issue angelegt." if r.returncode == 0 else "::warning::gh issue create fehlgeschlagen")
    return r.returncode == 0


def main():
    posten = pruefen.lese_log(ROOT / "log" / "posts.jsonl")
    ins, _ = takt.lade_insights_streng(ROOT / "log" / "insights.jsonl")
    lauf(posten, datetime.now(timezone.utc), os.environ, config=lade_config(overlay=False), insights=ins)
    return 0


if __name__ == "__main__":
    sys.exit(main())
