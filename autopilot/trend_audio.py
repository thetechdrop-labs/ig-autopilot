"""Song/Trend-Sound aus der Instagram-Bibliothek (Meta Audio API): tägliche Suche (nur lesend) und Auswahl für die Serie.

Doku: https://developers.facebook.com/docs/instagram-platform/content-publishing/audio-api
Die Feldnamen der Antwort sind nicht gesichert: unbekannte Felder werden ignoriert, ohne id zählt ein Eintrag nicht.
Suche: log/audio_suche.json. Auswahl: config.yaml stadt.trend_audio je Reihe, Schalter TREND_AUDIO_AN (Standard aus).
"""
import json
import json
import os
import re
from pathlib import Path

from .instagram import AUTH_SPERR_CODES, RETRY_CODES
from .stadt_ids import BUCHSTABEN

SUCHEN = [None, "Numbers Temporex", "Temporex", "Numbers", "Numbers slowed", "Numbers instrumental",
          "creepy music box", "eerie", "suspense", "dark ambient", "horror lullaby", "mystery", "small town mystery",
          "quirky comedy", "playful pizzicato"]   # None: Trend-Liste; danach Erkennungsmusik des Genres; die letzten zwei: komische Reihe
ARTEN = ("music", "original_sound")
MAX_EINTRAEGE, JE_SUCHE = 200, 10
STANDARD_VOLUMEN = 18
AUDIO_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")


def an(env):
    return str((env or {}).get("TREND_AUDIO_AN") or "").strip().lower() in ("1", "true", "ja", "an")


def _text(d, *namen):
    for n in namen:
        v = d.get(n)
        if isinstance(v, str) and v.strip():
            return v.strip()[:120]
    return None


def lies_antwort(body, art, wort, datum):
    """Einträge aus einer Antwort. original_sound: nur id und Titel, nie Nutzernamen."""
    liste = None
    if isinstance(body, dict):
        liste = next((body[k] for k in ("data", "audio", "audios") if isinstance(body.get(k), list)), None)
    out = []
    for d in liste or []:
        if not isinstance(d, dict):
            continue
        aid = str(d.get("audio_id") or d.get("id") or "")
        if not AUDIO_ID.fullmatch(aid):
            continue
        e = {"id": aid, "art": art, "suchwort": wort, "datum": datum}
        titel = _text(d, "title", "display_name", "name")
        if titel:
            e["titel"] = titel
        kuenstler = _text(d, "display_artist", "artist_name", "artist") if art == "music" else None
        if kuenstler:
            e["kuenstler"] = kuenstler
        out.append(e)
    return out


def lauf(client, root, datum):
    """Suche und log/audio_suche.json überschreiben. Ohne Treffer bleibt die Datei. Wirft nie; Rückgabe: Anzahl."""
    try:
        if not client.kann_audio:
            print("Audio-Suche: Host ohne Audio API, übersprungen")
            return 0
        funde, gesehen = [], set()
        for wort, art in ((w, a) for w in SUCHEN for a in (ARTEN if w is None else ARTEN[:1])):
            try:
                neu = lies_antwort(client.ig_audio(art, wort), art, wort, datum)
            except Exception as e:   # nur Zahlen: Meldungstext kann Token oder Fremdtext enthalten
                status, code = getattr(e, "status", None), getattr(e, "code", None)
                print(f"::warning::Audio-Suche: {type(e).__name__} (HTTP {status}, code {code})")
                if code in AUTH_SPERR_CODES or code in RETRY_CODES or status in (401, 403, 429):
                    break
                continue
            for x in neu[:None if wort is None else JE_SUCHE]:
                if (x["art"], x["id"]) not in gesehen:
                    gesehen.add((x["art"], x["id"]))
                    funde.append(x)
        # Suchwort-Treffer sollen neben langen Trend-Listen Platz behalten
        trend = [x for x in funde if x["suchwort"] is None]
        rest = [x for x in funde if x["suchwort"] is not None]
        funde = trend[:max(MAX_EINTRAEGE - len(rest), MAX_EINTRAEGE // 2)] + rest
        funde = funde[:MAX_EINTRAEGE]
        if not funde:
            print("Audio-Suche: keine Treffer, alter Stand bleibt")
            return 0
        ziel = Path(root) / "log" / "audio_suche.json"
        ziel.parent.mkdir(parents=True, exist_ok=True)
        tmp = ziel.with_name(".audio_suche.tmp")
        tmp.write_text(json.dumps(funde, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        os.replace(tmp, ziel)
        print(f"Audio-Suche: {len(funde)} Einträge")
        return len(funde)
    except Exception as e:
        print(f"::warning::Audio-Suche fehlgeschlagen: {type(e).__name__}")
        return 0


def waehle(config, env, folge):
    """{"audio_id", "titel", "audio_volume"} für diese Folge oder None: jede zweite Folge jeder Linie, Songs reihum.
    Testfolgen (c, d, k, r) zaehlen wie a und e: gerade Nummern bekommen den Song.
    Massgeblich ist die Zahl der Id: a und e gerade, b ungerade. So sind Song, Linie und Uhrzeit in der Auswertung getrennt."""
    try:
        if not an(env):
            return None
        liste = ((config.get("stadt") or {}).get("trend_audio") or {}).get(folge.get("serie")) or []
        liste = [x for x in liste if isinstance(x, dict) and AUDIO_ID.fullmatch(str(x.get("id") or ""))]
        m = re.fullmatch(rf"([{BUCHSTABEN}])(\d{{2,4}})", str(folge.get("id") or ""))
        if not liste or not m or int(m[2]) < 1 or int(m[2]) % 2 != (m[1] == "b"):
            return None
        nummer = int(m[2])
        x = liste[(nummer - 1 if m[1] in "ab" else nummer // 2 - 1) % len(liste)]
        vol = x.get("volumen")
        if not (isinstance(vol, int) and not isinstance(vol, bool) and 1 <= vol <= 100):
            vol = STANDARD_VOLUMEN
        return {"audio_id": str(x["id"]), "titel": str(x.get("titel") or "")[:120], "audio_volume": vol}
    except (AttributeError, TypeError, ValueError):
        return None
