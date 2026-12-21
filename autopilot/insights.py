"""Insights sammeln: Media-Insights eigener Posts (letzte 21 Tage, älter als 24 h) und Konto-Insights."""
import logging
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import optimierung, pruefen

log = logging.getLogger(__name__)
MAX_ALTER_TAGE = 21
# Dimensionsfelder des Posts, die in die Insights-Zeilen gehören (eine Liste in optimierung.DIM_FELDER)
DIM_FELDER = ("art", "trial") + optimierung.DIM_FELDER + ("hintergrund",)


def faellige_posts(posts, heute):
    """Posts mit media_id, deren Datum 2..21 Tage zurückliegt (Log kennt nur das Datum: 2 Tage = sicher > 24 h)."""
    heute = date.fromisoformat(heute)
    out, gesehen = [], set()
    for p in posts:
        if not p.get("media_id") or p["media_id"] in gesehen:
            continue
        try:
            alter = (heute - date.fromisoformat(p["datum"])).days
        except (KeyError, ValueError, TypeError):
            continue
        if 2 <= alter <= MAX_ALTER_TAGE:
            gesehen.add(p["media_id"])
            out.append(p)
    return out


def _rate(zaehler, reach):
    try:
        if zaehler is None or not reach or float(reach) <= 0:
            return None
        return round(float(zaehler) / float(reach), 6)
    except (TypeError, ValueError):
        return None


def kennzahlen(m, dauer=None):
    """Raten auf Reach je Post: sends (API-Feld shares), likes, saves; watch_time (ms) nur falls geliefert, sonst None;
    watch_anteil = watch_time / (dauer * 1000), None ohne Watch-Time oder Dauer."""
    m = m or {}
    reach = m.get("reach")
    watch = m.get("ig_reels_avg_watch_time")
    try:
        anteil = round(float(watch) / (float(dauer) * 1000), 4) if watch is not None and dauer else None
    except (TypeError, ValueError):
        anteil = None
    return {"sends_reach": _rate(m.get("shares"), reach), "likes_reach": _rate(m.get("likes"), reach),
            "saves_reach": _rate(m.get("saved"), reach), "watch_time": watch, "watch_anteil": anteil}


def gruppiere_format(eintraege):
    """Media-Einträge je Format (Feld `format`, fehlt es: `unbekannt`)."""
    out = {}
    for e in eintraege:
        if e.get("typ") == "media":
            out.setdefault(e.get("format") or "unbekannt", []).append(e)
    return out


def bekannte_permalinks(insights_pfad):
    """{media_id: permalink} aus bisherigen Einträgen in insights.jsonl (nur nicht leere Permalinks)."""
    out = {}
    for e in pruefen.lese_log(insights_pfad):
        if isinstance(e, dict) and e.get("typ") == "media" and e.get("media_id") and e.get("permalink"):
            out[e["media_id"]] = e["permalink"]
    return out


def sammle(client, posts_pfad, heute=None, insights_pfad=None):
    """Liste neuer Einträge für insights.jsonl. Fehler einzelner Abrufe werden abgefangen; Token landet nie darin.
    Den Permalink holt der Client nur, wenn insights.jsonl (Standard: neben posts.jsonl) noch keinen für die media_id kennt."""
    heute = heute or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    eintraege = []
    links = bekannte_permalinks(insights_pfad or Path(posts_pfad).parent / "insights.jsonl")
    for p in faellige_posts(pruefen.lese_log(posts_pfad), heute):
        try:
            m = client.media_insights(p["media_id"], reel=p.get("art") == "reel")
        except Exception as e:
            log.warning("Insights für %s fehlgeschlagen: %s", p["media_id"], type(e).__name__)
            continue
        link = links.get(p["media_id"])
        if not link:
            try:
                link = client.media_permalink(p["media_id"])
            except Exception as e:
                log.warning("Permalink für %s fehlgeschlagen: %s", p["media_id"], type(e).__name__)
                link = None
        eintraege.append({"typ": "media", "permalink": link, "datum": heute, "media_id": p["media_id"], "post_datum": p["datum"],
                          "metriken": m, "kennzahlen": kennzahlen(m, p.get("dauer")), "dauer": p.get("dauer"),
                          "format": p.get("format") or "unbekannt", "stil": p.get("stil"), "stimme": p.get("stimme"),
                          "hook_art": p.get("hook_art"), "thema": p.get("thema"),
                          "art": p.get("art"), "design": p.get("design"),
                          "qualitaet": p.get("qualitaet"), "struktur": p.get("struktur") or p.get("format"),
                          "hook_formel": p.get("hook_formel"), "trial": bool(p.get("trial")),
                          **{d: p.get(d) for d in DIM_FELDER if d not in ("trial", "format", "struktur", "art")},
                          })
    try:
        konto = client.account_insights()
    except Exception as e:
        log.warning("Konto-Insights fehlgeschlagen: %s", type(e).__name__)
        konto = {"fehler": type(e).__name__}
    konto.pop("username", None)  # Log ist öffentlich: kein Kontoname, nur Zahlen
    eintraege.append({"typ": "konto", "datum": heute, **konto})
    return eintraege
