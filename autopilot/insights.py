"""Insights sammeln: Media-Insights eigener Posts (letzte 21 Tage, älter als 24 h) und Konto-Insights."""
import logging
from datetime import date, datetime, timedelta, timezone

from . import pruefen

log = logging.getLogger(__name__)
MAX_ALTER_TAGE = 21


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


def sammle(client, posts_pfad, heute=None):
    """Liste neuer Einträge für insights.jsonl. Fehler einzelner Abrufe werden abgefangen; Token landet nie darin."""
    heute = heute or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    eintraege = []
    for p in faellige_posts(pruefen.lese_log(posts_pfad), heute):
        try:
            m = client.media_insights(p["media_id"])
        except Exception as e:
            log.warning("Insights für %s fehlgeschlagen: %s", p["media_id"], type(e).__name__)
            continue
        eintraege.append({"typ": "media", "datum": heute, "media_id": p["media_id"], "post_datum": p["datum"],
                          "metriken": m, "stil": p.get("stil"), "stimme": p.get("stimme"),
                          "hook_art": p.get("hook_art"), "thema": p.get("thema")})
    try:
        konto = client.account_insights()
    except Exception as e:
        log.warning("Konto-Insights fehlgeschlagen: %s", type(e).__name__)
        konto = {"fehler": type(e).__name__}
    konto.pop("username", None)  # Log ist öffentlich: kein Kontoname, nur Zahlen
    eintraege.append({"typ": "konto", "datum": heute, **konto})
    return eintraege
