"""python -m autopilot.konkurrenz [--dry-run] [--handles a,b]: andere Konten per Business Discovery auswerten -> log/konkurrenz.jsonl.
Mit --handles (einmaliger Scout-Lauf): nur diese Handles, Ziel log/scout.jsonl, kein Musterkatalog.
Je Handle eine Zeile. Fehler je Handle werden protokolliert; Exit 1 nur, wenn ALLE Handles scheitern."""
import argparse
import logging
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import trend_audio
from .instagram import RETRY_CODES, InstagramClient
from .konfig import ROOT, lade_config
from .run import schreibe_log

log = logging.getLogger("autopilot")
MAX_CAPTION = 300
MAX_VIDEOS = 40
MAX_VIDEOS_SCOUT = 400
MAX_BYTES = 80 * 1024 * 1024


def ausreisser(roh, faktor=3.0):
    """Reels mit Likes >= faktor x Median der Likes des eigenen Kontos (nur Medien mit Like-Zahl).
    Liste (handle, verhältnis, medium), höchstes Verhältnis zuerst."""
    import statistics
    treffer = []
    for h, daten in roh:
        medien = ((daten.get("media") or {}).get("data")) or []
        likes = [m["like_count"] for m in medien if isinstance(m.get("like_count"), int)]
        if len(likes) < 5:
            continue
        med = statistics.median(likes) or 1
        for m in medien:
            if (m.get("media_product_type") == "REELS" and isinstance(m.get("like_count"), int)
                    and m["like_count"] >= faktor * med and m.get("media_url")):
                treffer.append((h, round(m["like_count"] / med, 2), m))
    return sorted(treffer, key=lambda t: -t[1])


def nach_likes(roh, min_likes):
    """Reels mit absolut mindestens `min_likes` Likes, meiste Likes zuerst: (handle, faktor zum Median, medium)."""
    import statistics
    treffer = []
    for h, daten in roh:
        medien = ((daten.get("media") or {}).get("data")) or []
        likes = [m["like_count"] for m in medien if isinstance(m.get("like_count"), int)]
        med = statistics.median(likes) if likes else 0
        treffer += [(h, round(m["like_count"] / med, 2) if med else None, m) for m in medien
                    if m.get("media_product_type") == "REELS" and isinstance(m.get("like_count"), int)
                    and m["like_count"] >= min_likes and m.get("media_url")]
    return sorted(treffer, key=lambda t: -t[2]["like_count"])


def nach_codes(roh, codes):
    """Reels, deren Kurzcode in `codes` steht (z. B. nach Views aus dem Reels-Grid gewählt), auch ohne Like-Zahl."""
    codes = set(codes)
    return [(h, None, m) for h, daten in roh for m in (((daten.get("media") or {}).get("data")) or [])
            if m.get("media_url") and (m.get("permalink") or "").rstrip("/").rsplit("/", 1)[-1] in codes]


def lade_videos(roh, ziel, get=None, faktor=3.0, extra=(), maximal=MAX_VIDEOS, nur_liste=False, min_likes=0, codes=()):
    """Nur Scout: Ausreißer-Videos der API-Antwort für die lokale Auswertung (nie in eigenen Posts).
    `extra`: weitere (quelle, faktor, medium), z. B. Hashtag-Top. Mit `nur_liste` (Standard im Workflow,
    Repo ist öffentlich): keine Videos laden, nur `urls.json` mit media_url (kurzlebig) schreiben; der
    Download passiert lokal. Ohne `nur_liste`: Videos laden, `index.json` ohne URLs."""
    import json
    import requests
    get = get or (lambda url: requests.get(url, timeout=60, stream=True))
    ziel = Path(ziel)
    ziel.mkdir(parents=True, exist_ok=True)
    index, gesehen = [], set()
    basis = nach_codes(roh, codes) if codes else nach_likes(roh, min_likes) if min_likes else ausreisser(roh, faktor)
    kandidaten = basis + [t for t in extra if t[2].get("media_url")]
    for h, verh, m in kandidaten:
        if len(index) >= maximal:
            break
        code = (m.get("permalink") or "").rstrip("/").rsplit("/", 1)[-1]
        if not re.fullmatch(r"[A-Za-z0-9_-]{5,40}", code) or code in gesehen:
            continue
        gesehen.add(code)
        eintrag = {"code": code, "handle": h, "faktor": verh, "likes": m.get("like_count"),
                   "kommentare": m.get("comments_count"), "zeit": m.get("timestamp"),
                   "permalink": m.get("permalink")}
        if nur_liste:
            index.append({**eintrag, "media_url": m["media_url"]})
            continue
        try:
            r = get(m["media_url"])
            r.raise_for_status()
            daten, n = bytearray(), 0
            for teil in r.iter_content(1 << 16):
                n += len(teil)
                if n > MAX_BYTES:
                    raise ValueError("zu groß")
                daten.extend(teil)
            (ziel / f"{code}.mp4").write_bytes(bytes(daten))
        except Exception as e:
            log.warning("Scout-Video %s: %s", code, type(e).__name__)
            continue
        index.append(eintrag)
    (ziel / ("urls.json" if nur_liste else "index.json")).write_text(json.dumps(index, ensure_ascii=False, indent=1))
    log.info("Scout-Videos: %d geladen", len(index))
    return index


def zeile(handle, daten, datum):
    """Log-Zeile aus der business_discovery-Antwort; Caption auf 300 Zeichen gekürzt.
    Bild-URLs (kurzlebig, fremde Bilder) kommen NICHT ins Log."""
    medien = ((daten.get("media") or {}).get("data")) or []
    return {"datum": datum, "handle": handle, "follower": daten.get("followers_count"),
            "medien": [{"typ": m.get("media_product_type") or m.get("media_type"),
                        "zeit": m.get("timestamp"), "likes": m.get("like_count"),
                        "kommentare": m.get("comments_count"), "permalink": m.get("permalink"),
                        "caption": (m.get("caption") or "")[:MAX_CAPTION]} for m in medien]}


def sammle(client, handles, datum, roh=None, limit=25, seiten=1):
    """(Zeilen, Fehlerliste). Ein Handle ohne Antwort oder mit Ausnahme bricht nichts ab.
    `roh` (Liste, optional): bekommt die unveränderten Antworten (mit URLs) nur für muster.py im selben Lauf."""
    zeilen, fehler = [], []
    for h in handles:
        try:
            daten = client.business_discovery(h, limit) if limit != 25 else client.business_discovery(h)
        except Exception as e:
            if getattr(e, "code", None) in RETRY_CODES:
                rest = handles[handles.index(h):]
                fehler += [f"{x}: Meta-Ratenlimit" for x in rest]
                log.warning("Meta-Ratenlimit (code %s): Abbruch, %d Handles offen", e.code, len(rest))
                break
            daten, grund = None, type(e).__name__
        else:
            grund = "keine Antwort (Konto nicht Business/Creator oder Abruf abgelehnt)"
        if not daten:
            fehler.append(f"{h}: {grund}")
            log.warning("Konkurrenz %s: %s", h, grund)
            continue
        media = daten.get("media") or {}
        for _ in range(max(1, int(seiten)) - 1):  # nur Scout: ältere Medien seitenweise nachladen
            after = ((media.get("paging") or {}).get("cursors") or {}).get("after")
            try:
                weiter = client.business_discovery_weiter(h, after, limit) if after else None
            except Exception as e:
                log.warning("Folgeseiten %s abgebrochen: %s", h, type(e).__name__)
                weiter = None
            if not weiter or not weiter.get("data"):
                break
            media = {"data": (media.get("data") or []) + weiter["data"], "paging": weiter.get("paging")}
            daten = {**daten, "media": media}
        zeilen.append(zeile(h, daten, datum))
        if roh is not None:
            roh.append((h, daten))
    return zeilen, fehler


def hashtags_sammeln(client, hashtags, datum, root, dry_run=False):
    """Scout: Top-Medien je Hashtag (höchstens 30). Erste Ablehnung durch Meta (z. B. code 10) beendet die Schleife.
    Log ohne URLs; Rückgabe [(\"#tag\", None, medium)] der Videos für den Download."""
    tags = list(dict.fromkeys(t.strip().lstrip("#").lower() for t in hashtags.split(",")
                              if re.fullmatch(r"#?[A-Za-z0-9_]{1,60}", t.strip())))[:30]
    ziel = root / "out" / "scout-hashtags.dry.jsonl" if dry_run else root / "log" / "scout-hashtags.jsonl"
    extra = []
    for t in tags:
        try:
            medien = client.hashtag_top(t)
        except Exception as e:
            print(f"::warning::Hashtag-Suche abgebrochen bei #{t}: {type(e).__name__} {getattr(e, 'code', '')}")
            break
        schreibe_log(ziel, {"datum": datum, "hashtag": t, "medien": [
            {"typ": m.get("media_type"), "zeit": m.get("timestamp"), "likes": m.get("like_count"),
             "kommentare": m.get("comments_count"), "permalink": m.get("permalink"),
             "caption": (m.get("caption") or "")[:MAX_CAPTION]} for m in medien]})
        extra += [("#" + t, None, m) for m in medien if m.get("media_type") == "VIDEO"]
        log.info("Hashtag #%s: %d Top-Medien", t, len(medien))
    return extra


def main(argv=None, root=ROOT, env=None, client=None, jetzt=None):
    p = argparse.ArgumentParser(prog="autopilot.konkurrenz")
    p.add_argument("--dry-run", action="store_true", help="nach out/konkurrenz.dry.jsonl statt log/")
    p.add_argument("--handles", default="", help="kommagetrennt; statt config.yaml, Ziel log/scout.jsonl")
    p.add_argument("--videos", default="", help="nur mit --handles: Ausreißer-Videos in diesen Ordner laden")
    p.add_argument("--nur-urls", action="store_true", help="nur Scout: statt Videos nur urls.json schreiben")
    p.add_argument("--hashtags", default="", help="nur Scout: kommagetrennt, Top-Medien je Hashtag -> log/scout-hashtags.jsonl")
    p.add_argument("--faktor", type=float, default=3.0, help="nur Scout: Ausreißer ab faktor x Median Likes")
    p.add_argument("--min-likes", type=int, default=0, help="nur Scout: statt Faktor alle Reels ab so vielen Likes")
    p.add_argument("--seiten", type=int, default=1, help="nur Scout: Medien-Seiten zu 50 je Konto (höchstens 4)")
    p.add_argument("--codes", default="", help="nur Scout: kommagetrennte Reel-Kurzcodes, ersetzt Faktor und Likes")
    args = p.parse_args(argv)
    env = os.environ if env is None else env
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    root = Path(root)
    scout = bool(args.handles.strip())
    if scout:
        handles = [h.strip().lstrip("@") for h in args.handles.split(",") if h.strip()]
        handles = list(dict.fromkeys(h for h in handles if re.fullmatch(r"[A-Za-z0-9._]{1,30}", h)))[:60]
    else:
        handles = [str(h).lstrip("@") for h in ((lade_config(root / "config.yaml").get("konkurrenz") or {}).get("handles") or [])]
    if not handles:
        log.info("Keine Handles in config.yaml (konkurrenz.handles)")
        return 0
    if client is None:
        if not env.get("IG_TOKEN") or not env.get("IG_USER_ID"):
            log.error("IG_TOKEN und IG_USER_ID müssen als Env gesetzt sein")
            return 2
        client = InstagramClient(env["IG_TOKEN"], env["IG_USER_ID"])
    datum = (jetzt or datetime.now(timezone.utc)).strftime("%Y-%m-%d")
    roh = []
    zeilen, fehler = sammle(client, handles, datum, roh, limit=50 if scout else 25,
                           seiten=min(max(args.seiten, 1), 4) if scout else 1)
    if not scout and not args.dry_run:   # Trend-Sounds der Audio API, nur lesend; wirft nie
        trend_audio.lauf(client, root, datum)
    name = "scout" if scout else "konkurrenz"
    ziel = root / "out" / f"{name}.dry.jsonl" if args.dry_run else root / "log" / f"{name}.jsonl"
    for z in zeilen:
        schreibe_log(ziel, z)
    log.info("Konkurrenz: %d von %d Handles ok", len(zeilen), len(handles))
    extra = hashtags_sammeln(client, args.hashtags, datum, root, args.dry_run) if scout and args.hashtags.strip() else []
    if scout and args.videos and (zeilen or extra):
        lade_videos(roh, args.videos, faktor=args.faktor, extra=extra, maximal=MAX_VIDEOS_SCOUT, nur_liste=args.nur_urls,
                    min_likes=args.min_likes,
                    codes=[c for c in re.split(r"[,\s]+", args.codes) if re.fullmatch(r"[A-Za-z0-9_-]{5,40}", c)])
    if zeilen and not args.dry_run and not scout and env.get("MUSTER_AN") == "ja":
        try:
            from . import muster
            muster.lauf(roh, datum, root, env)
        except Exception as e:  # nie fatal: das Konkurrenz-Log soll trotzdem committet werden
            print(f"::warning::Muster fehlgeschlagen: {type(e).__name__}")
    return 0 if zeilen else 1


if __name__ == "__main__":
    sys.exit(main())
