"""Log des Gesamtfilm-Uploads auf dem Standard-Branch: python -m autopilot.gesamt_log vormerken|sichern <name>

`vormerken` pusht vor dem Upload "unklar" mit der Laufkennung; ohne diesen Push kein Upload, und stirbt der Runner danach, bleibt
der Name gesperrt. `sichern` haengt die Ergebnis-Zeilen dieses Laufs an. Geschrieben wird ohne Checkout: der Arbeitsbaum behaelt
den Code des gestarteten Branches."""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from .konfig import ROOT

GESAMT = re.compile(r"gesamt-[abe]\d{2,}-[abe]\d{2,}")
PFAD = "log/youtube.jsonl"
VERSUCHE = 4
PAUSE = 5


class Gesperrt(Exception):
    """Der Name ist schon hochgeladen oder von einem anderen Lauf vorgemerkt."""


class NichtGesichert(Exception):
    pass


def kennung(env):
    lauf, versuch = env.get("GITHUB_RUN_ID"), env.get("GITHUB_RUN_ATTEMPT")
    return {"lauf": lauf, "versuch": versuch} if lauf and versuch else None


def _zeilen(text, name):
    """[(Zeile, Eintrag)] zu `name`."""
    out = []
    for zeile in text.splitlines():
        try:
            e = json.loads(zeile)
        except ValueError:
            continue
        if isinstance(e, dict) and e.get("folge_id") == name:
            out.append((zeile, e))
    return out


def _von(e, marke):
    return marke is not None and (e.get("lauf"), e.get("versuch")) == (marke["lauf"], marke["versuch"])


def gesperrt(eintraege):
    return any(e.get("video_id") for e in eintraege) or bool(eintraege) and eintraege[-1].get("fehler") == "unklar"


def eigene_marke(eintraege, marke):
    """True nur, wenn der letzte Eintrag das "unklar" genau dieses Laufs ist und noch nichts gesendet wurde."""
    return (bool(eintraege) and not any(e.get("video_id") for e in eintraege) and eintraege[-1].get("fehler") == "unklar"
            and not eintraege[-1].get("gesendet") and _von(eintraege[-1], marke))


def _git(repo, *args, eingabe=None, index=None):
    env = {**os.environ, **({"GIT_INDEX_FILE": index} if index else {})}
    return subprocess.run(["git", "-c", "user.name=ig-autopilot", "-c", "user.email=ig-autopilot@users.noreply.github.com", *args],
                          cwd=repo, env=env, input=eingabe, capture_output=True, encoding="utf-8", check=True, timeout=120).stdout


def anhaengen(repo, ziel, waehle, sleep=time.sleep):
    """`waehle(Log auf origin/ziel)` liefert die fehlenden Zeilen. Jeder Versuch beginnt beim frischen Stand, darum wird nie
    doppelt angehaengt. Rueckgabe: das Log, wie es jetzt auf `ziel` liegt; nach VERSUCHE Fehlschlaegen NichtGesichert."""
    for versuch in range(1, VERSUCHE + 1):
        try:
            _git(repo, "fetch", "--no-tags", "origin", ziel)
            basis = _git(repo, "rev-parse", "FETCH_HEAD").strip()
            alt = _git(repo, "cat-file", "blob", f"{basis}:{PFAD}")
            neu = waehle(alt)
            if not neu:
                return alt
            text = alt + ("\n" if alt and not alt.endswith("\n") else "") + "".join(z + "\n" for z in neu)
            with tempfile.TemporaryDirectory() as tmp:
                index = str(Path(tmp) / "index")
                blob = _git(repo, "hash-object", "-w", "--stdin", eingabe=text).strip()
                _git(repo, "read-tree", basis, index=index)
                _git(repo, "update-index", "--add", "--cacheinfo", f"100644,{blob},{PFAD}", index=index)
                baum = _git(repo, "write-tree", index=index).strip()
            tag = datetime.now(timezone.utc).strftime("%Y-%m-%d")
            commit = _git(repo, "commit-tree", baum, "-p", basis, "-m", f"log youtube {tag}").strip()
            _git(repo, "push", "origin", f"{commit}:refs/heads/{ziel}")
            return text
        except (subprocess.SubprocessError, OSError) as e:
            print(f"::warning::Log: Versuch {versuch} von {VERSUCHE} gescheitert ({type(e).__name__})", flush=True)
            if versuch < VERSUCHE:
                sleep(PAUSE)
    raise NichtGesichert


def vormerken(repo, ziel, name, marke, sleep=time.sleep):
    zeit = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    zeile = json.dumps({"folge_id": name, "video_id": None, "zeit": zeit, "fehler": "unklar", **marke})

    def waehle(alt):
        eintraege = [e for _, e in _zeilen(alt, name)]
        if eigene_marke(eintraege, marke):   # schon angekommen, nur die Antwort ging verloren
            return []
        if gesperrt(eintraege):
            raise Gesperrt
        return [zeile]
    text = anhaengen(repo, ziel, waehle, sleep)
    (Path(repo) / PFAD).write_text(text, encoding="utf-8")   # erst nach dem Push: der Upload sieht nur, was auf `ziel` liegt


def sichern(repo, ziel, name, marke, sleep=time.sleep):
    datei = Path(repo) / PFAD
    text = datei.read_text(encoding="utf-8") if datei.is_file() else ""
    meine = [z for z, e in _zeilen(text, name) if _von(e, marke)]
    if meine:
        anhaengen(repo, ziel, lambda alt: [z for z in meine if z not in alt.splitlines()], sleep)


def main(argv=None, env=None, repo=ROOT, sleep=time.sleep):
    argv = sys.argv[1:] if argv is None else argv
    env = os.environ if env is None else env
    marke, ziel = kennung(env), env.get("ZIEL")
    if len(argv) != 2 or argv[0] not in ("vormerken", "sichern") or not GESAMT.fullmatch(argv[1]) or not marke or not ziel:
        print("::error::Log: Aufruf vormerken|sichern <name>, nur im Workflow (ZIEL und Laufkennung)")
        return 1
    try:
        (vormerken if argv[0] == "vormerken" else sichern)(repo, ziel, argv[1], marke, sleep)
    except Gesperrt:
        print(f"::error::Log: {argv[1]} ist schon hochgeladen oder vorgemerkt (im Studio pruefen), kein Upload")
        return 1
    except NichtGesichert:
        print(f"::error::Log: {argv[1]} nicht gesichert")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
