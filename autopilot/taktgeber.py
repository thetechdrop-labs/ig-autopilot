"""Taktgeber-Bruecke (bis ein externer Cron-Dienst laeuft): rechnet den naechsten Slot aus, wartet darauf und loest
dann `repository_dispatch` (event_type slot) aus; danach event_type taktgeber, damit die Kette weiterlaeuft.
Postet nie selbst; die Sperre je Slot in run.py verhindert Doppelposts.

python -m autopilot.taktgeber            (in Actions: wartet, ruft die API)
python -m autopilot.taktgeber --plan     (nur ausrechnen und ausgeben)"""
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone

import requests

from . import takt
from .konfig import ROOT, lade_config

PUFFER_MIN = 1          # Ausloesung Slot + 1 Min
MAX_WARTEN_S = 5 * 3600 + 30 * 60


def plan(slots, jetzt, ausser=()):
    """(slot, wartezeit_s, faellig): faellig = juengster Slot ist <= 50 Min vorbei (Wartezeit 0).
    Sonst der naechste Slot (auch ueber Mitternacht) und die Sekunden bis Slot + PUFFER_MIN. `ausser`: Slots, die
    nicht in Frage kommen (schon ausgeloest/gepostet)."""
    frei = [s for s in slots if s not in ausser] or list(slots)
    f = takt.letzter_faelliger_slot(frei, jetzt.strftime("%H:%M"))
    if f:
        return f, 0, True
    jetzt_s = jetzt.hour * 3600 + jetzt.minute * 60 + jetzt.second
    best = None
    for s in frei:
        w = (takt._minuten(s) * 60 + PUFFER_MIN * 60 - jetzt_s) % 86400
        if best is None or w < best[1]:
            best = (s, w)
    return best[0], best[1], False


def schon_gepostet(posten, slot, jetzt):
    """True, wenn der Slot am Lauf-Datum schon einen Log-Eintrag hat (Post, Fehler, Uebersprungen)."""
    datum = takt.lauf_datum(slot, jetzt)
    return any(e.get("datum") == datum and e.get("slot") == slot for e in posten)


def dispatch(repo, token, event_type, payload=None, session=requests):
    r = session.post(f"https://api.github.com/repos/{repo}/dispatches",
                     headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
                     data=json.dumps({"event_type": event_type, "client_payload": payload or {}}), timeout=30)
    return r.status_code == 204


def faellige_anstoesse(jetzt, frei, min_vorrat):
    """Kandidaten (art, einmal_je_tag). waechter: immer; strategie: sonntags ab 03:50 UTC (vor themen); themen: Vorrat < min_vorrat;
    insights: ab 05:00 UTC. Das 1x je Tag prueft `lief_heute`."""
    hm = jetzt.strftime("%H:%M")
    out = [("waechter", False)]
    if jetzt.weekday() == 6 and hm >= "03:50":
        out.append(("strategie", True))   # sonntags vor themen
    if frei is not None and frei < min_vorrat:
        out.append(("themen", True))
    if hm >= "05:00":
        out.append(("insights", True))
    return out


def lief_heute(repo, token, art, jetzt, session=requests):
    """True/False: gab es heute (UTC) einen nicht abgebrochenen Lauf von <art>.yml? API-Fehler -> None."""
    try:
        r = session.get(f"https://api.github.com/repos/{repo}/actions/workflows/{art}.yml/runs",
                        params={"created": f">={jetzt.strftime('%Y-%m-%d')}", "per_page": 20},
                        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}, timeout=30)
        if r.status_code != 200:
            return None
        return any(x.get("conclusion") != "cancelled" for x in r.json().get("workflow_runs", []))
    except Exception:
        return None


def breitentest_anstoesse(env, jetzt, root=ROOT):
    """Breitentest-Anstoesse am Listenende: kommentare bei WORT_AN ja/test, vorproduktion bei vorproduktion_faellig.
    Jeder Fehler ergibt [] (die alten Anstoesse bleiben unberuehrt). Das genaue Ziel liest vorproduktion.yml frisch."""
    out = []
    try:
        if (env.get("WORT_AN") or "") in ("ja", "test"):
            out.append(("kommentare", False))
    except Exception as e:
        print(f"::warning::kommentare-Anstoss-Planung fehlgeschlagen ({type(e).__name__})")
    try:
        from . import breitentest
        if breitentest.vorproduktion_faellig(lade_config(overlay=False), env, root, jetzt):
            out.append(("vorproduktion", False))
    except Exception as e:
        print(f"::warning::vorproduktion-Anstoss-Planung fehlgeschlagen ({type(e).__name__})")
    return out


def anstossen(repo, token, env, jetzt, session=requests, root=ROOT, frei=None, min_vorrat=21):
    """Stoesst waechter/themen/insights/strategie (+ kommentare/vorproduktion im Breitentest) an. Jeder Fehler wird nur
    geloggt (Slot-Dispatch laeuft unabhaengig)."""
    try:
        if frei is None:
            try:
                from .themen_auffuellen import freie_themen
                frei = len(freie_themen(root, jetzt.date()))
                min_vorrat = (lade_config(overlay=False).get("themen") or {}).get("min_vorrat", 21)
            except Exception as e:
                print(f"::warning::Themenvorrat nicht lesbar ({type(e).__name__})")
        todo = faellige_anstoesse(jetzt, frei, min_vorrat)
    except Exception as e:
        print(f"::warning::Anstoss-Planung fehlgeschlagen ({type(e).__name__})")
        return []
    todo = list(todo) + breitentest_anstoesse(env, jetzt, root)
    getan = []
    for art, einmal in todo:
        try:
            if einmal:
                lief = lief_heute(repo, token, art, jetzt, session)
                if lief is None:
                    print(f"::warning::{art}: Lauf-Abfrage fehlgeschlagen, nicht angestossen")
                    continue
                if lief:
                    continue
            if dispatch(repo, token, art, {}, session):
                print(f"{art}-Dispatch ok")
                getan.append(art)
            else:
                print(f"::warning::{art}-Dispatch fehlgeschlagen")
        except Exception as e:
            print(f"::warning::{art}-Anstoss Fehler ({type(e).__name__})")
    return getan


def lade_slots(config, env, jetzt):
    """Slots des Laufs: slots_utc plus die Zusatz-Slots des Breitentests (nur mit Schalter und im Fenster). Jede
    Ausnahme (auch beim Import) ergibt slots_utc: die 7 Slots duerfen nie am Testcode scheitern. STADT_AN=ja: nur die Serien-Slots."""
    stadt = takt.stadt_slots(config, env)
    if stadt:
        return sorted(stadt)
    basis = sorted(config.get("slots_utc") or [])
    try:
        from . import breitentest
        return sorted(breitentest.takt_slots(config, env, jetzt)) or basis
    except Exception as e:
        print(f"::warning::takt_slots fehlgeschlagen ({type(e).__name__}): nur slots_utc")
        return basis


def main(argv=None, env=None, jetzt=None, schlafe=time.sleep, session=requests, posten=None):
    argv = sys.argv[1:] if argv is None else argv
    env = os.environ if env is None else env
    if env.get("TAKTGEBER_AN") == "nein":
        print("Taktgeber aus (TAKTGEBER_AN=nein).")
        return 0
    config = lade_config(overlay=False)
    if not config.get("slots_utc"):
        print("::error::keine slots_utc")
        return 1
    jetzt = jetzt or datetime.now(timezone.utc)
    # Variablen gelten nur vom Laufstart: ein wartender Lauf kennt spaeter gesetzte Schalter nicht. Die Kette liest sie
    # nach jedem Slot neu; ein Zusatz-Slot, der nur wegen eines spaet gesetzten Schalters fehlt, kommt vom Mac-Ausloeser.
    slots = lade_slots(config, env, jetzt)
    # Schutz vor Schleife: der Slot, den die Vorgaengerkette gerade ausgeloest hat (ZULETZT="datum|slot"), bleibt aussen vor
    zuletzt = str(env.get("ZULETZT") or "")
    ausser = [s for s in slots if zuletzt == f"{takt.lauf_datum(s, jetzt)}|{s}"]
    slot, warte, faellig = plan(slots, jetzt, ausser)
    print(f"Slot {slot}, faellig={faellig}, Wartezeit {warte} s")
    if "--plan" in argv:
        return 0
    repo, token = env.get("GITHUB_REPOSITORY"), env.get("GITHUB_TOKEN")
    if not repo or not token:
        print("::error::GITHUB_REPOSITORY/GITHUB_TOKEN fehlen")
        return 1
    if faellig:
        if posten is None:
            try:
                from .run import origin_log
                posten = origin_log(ROOT, env)
            except Exception as e:   # ohne Log weiterlaufen: die Sperre in run.py faengt Doppelposts
                print(f"::warning::origin-Log nicht lesbar ({type(e).__name__})")
                posten = []
        if schon_gepostet(posten, slot, jetzt):
            print(f"Slot {slot} laut origin-Log schon bearbeitet.")
            slot, warte, faellig = plan(slots, jetzt, ausser + [slot])
    if warte > MAX_WARTEN_S:
        warte, slot = MAX_WARTEN_S, None   # Kette nur weiterreichen
    if warte:
        schlafe(warte)
        jetzt = jetzt + timedelta(seconds=warte)
    payload = {}
    if slot:
        if dispatch(repo, token, "slot", {"slot": slot}, session):
            print("slot-Dispatch ok")
            payload = {"zuletzt": f"{takt.lauf_datum(slot, jetzt)}|{slot}"}
        else:
            print("::warning::slot-Dispatch fehlgeschlagen")
    if env.get("ANSTOESSE") != "nein":
        anstossen(repo, token, env, jetzt, session, root=ROOT)
    ok = dispatch(repo, token, "taktgeber", payload, session)
    print("Kette weiter" if ok else "::error::Kette-Dispatch fehlgeschlagen")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
