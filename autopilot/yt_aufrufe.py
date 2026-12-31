"""YouTube-Aufrufe je Video aus dem oeffentlichen Kanal-Feed (15 neueste) nach log/youtube-aufrufe.jsonl.
Laeuft als Nebenprozess im Taktgeber-Lauf: ein Fehler hier haelt nie einen Post auf. Schreibt ueber die Contents-API
genau eine eigene Datei, nie in den Minuten nach einem Slot; posts.jsonl und youtube.jsonl bleiben unberuehrt.
Fehler im Feed: eine Zeile mit "fehler", naechster Versuch erst nach ABSTAND_MIN.

python -m autopilot.yt_aufrufe        Aus: gh variable set YT_AUFRUFE_AN -b nein"""
import base64
import hashlib
import json
import os
import sys
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

import requests

from . import takt
from .konfig import lade_config

KANAL = "UCbVsKaNyfz2i_PUHcd5IiYA"
FEED = f"https://www.youtube.com/feeds/videos.xml?channel_id={KANAL}"
DATEI = "log/youtube-aufrufe.jsonl"
ABSTAND_MIN = 45
SPERRE_VOR, SPERRE_NACH = 5, 30        # Minuten um jeden Slot: dann sichern post.yml und youtube.yml ihre Logs
DAUER_S = 5 * 3600 + 45 * 60           # der Taktgeber-Lauf endet nach hoechstens 350 Minuten
NS = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015", "m": "http://search.yahoo.com/mrss/"}


def _iso(t):
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def lies_feed(xml, jetzt):
    """Zeilen je Video. ValueError/ParseError bei unbrauchbarem Feed."""
    out = []
    for e in ET.fromstring(xml).findall("a:entry", NS):
        vid, seit = e.findtext("yt:videoId", None, NS), e.findtext("a:published", None, NS)
        stat = e.find("m:group/m:community/m:statistics", NS)
        if not vid or not seit or stat is None:
            continue
        t = datetime.fromisoformat(seit.replace("Z", "+00:00"))
        out.append({"zeit": _iso(jetzt), "video_id": vid, "veroeffentlicht": _iso(t),
                    "alter_min": int((jetzt - t).total_seconds() // 60), "aufrufe": int(stat.get("views"))})
    if not out:
        raise ValueError("Feed ohne Videos")
    return out


def messen(jetzt, session=requests):
    """Ein Abruf, nie eine Wiederholung. Bei jedem Fehler genau eine Zeile mit "fehler"."""
    try:
        r = session.get(FEED, timeout=30)
        if r.status_code != 200:
            return [{"zeit": _iso(jetzt), "fehler": f"HTTP {r.status_code}"}]
        return lies_feed(r.content, jetzt)
    except Exception as e:
        return [{"zeit": _iso(jetzt), "fehler": type(e).__name__}]


def gesperrt(jetzt, slots):
    m = jetzt.hour * 60 + jetzt.minute
    return any((m - takt._minuten(s) + SPERRE_VOR) % 1440 <= SPERRE_VOR + SPERRE_NACH for s in slots)


def letzte_zeit(daten):
    for z in reversed(daten.decode("utf-8", "replace").splitlines()):
        try:
            return datetime.fromisoformat(json.loads(z)["zeit"].replace("Z", "+00:00"))
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
    return None


class Ablage:
    """Lesen und Anhaengen ueber die Contents-API. Die Pruefsumme des gelesenen Stands verhindert, dass etwas ueberschrieben wird."""

    def __init__(self, repo, token, zweig, session=requests):
        self.url, self.zweig, self.session = f"https://api.github.com/repos/{repo}/contents/{DATEI}", zweig, session
        self.kopf = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github.raw+json"}

    def lies(self):
        """Bytes, b"" ohne Datei, None bei Fehler."""
        r = self.session.get(self.url, headers=self.kopf, params={"ref": self.zweig}, timeout=30)
        return r.content if r.status_code == 200 else b"" if r.status_code == 404 else None

    def haenge_an(self, alt, zeilen):
        neu = alt + (b"\n" if alt and not alt.endswith(b"\n") else b"") + "".join(json.dumps(z) + "\n" for z in zeilen).encode()
        d = {"message": "log youtube-aufrufe [skip ci]", "branch": self.zweig, "content": base64.b64encode(neu).decode()}
        if alt:
            d["sha"] = hashlib.sha1(b"blob %d\0" % len(alt) + alt).hexdigest()
        return self.session.put(self.url, headers=self.kopf, data=json.dumps(d), timeout=60).status_code


def runde(ablage, jetzt, session=requests):
    """Eine Messung, wenn die letzte im Log mindestens ABSTAND_MIN alt ist. Rueckgabe: Zeit, ab der der Abstand zaehlt."""
    alt = ablage.lies()
    if alt is None:
        print("::warning::Aufrufe-Log nicht lesbar", flush=True)
        return jetzt
    vor = letzte_zeit(alt)
    if vor and 0 <= (jetzt - vor).total_seconds() < ABSTAND_MIN * 60:
        return vor
    zeilen = messen(jetzt, session)
    code = ablage.haenge_an(alt, zeilen)
    print(f"{_iso(jetzt)} Zeilen {len(zeilen)} {zeilen[0].get('fehler') or 'ok'}, Ablage HTTP {code}", flush=True)
    return jetzt


def main(env=None, session=requests, schlafe=time.sleep, uhr=lambda: datetime.now(timezone.utc)):
    env = os.environ if env is None else env
    repo, token = env.get("GITHUB_REPOSITORY"), env.get("GITHUB_TOKEN")
    if env.get("YT_AUFRUFE_AN") == "nein" or not repo or not token:
        print("Aufrufe-Messung aus.")
        return 0
    config = lade_config(overlay=False)
    slots = sorted(takt.stadt_slots(config, env) or config.get("slots_utc") or [])
    ablage = Ablage(repo, token, env.get("GITHUB_REF_NAME") or "main", session)
    start, zuletzt = uhr(), None
    while (uhr() - start).total_seconds() < DAUER_S:
        jetzt = uhr()
        if not gesperrt(jetzt, slots) and (zuletzt is None or (jetzt - zuletzt).total_seconds() >= ABSTAND_MIN * 60):
            try:
                zuletzt = runde(ablage, jetzt, session)
            except Exception as e:
                print(f"::warning::Aufrufe-Messung ({type(e).__name__})", flush=True)
                zuletzt = jetzt
        schlafe(60)
    return 0


if __name__ == "__main__":
    sys.exit(main())
