"""Insights sammeln: Media-Insights eigener Posts (letzte 21 Tage) und Konto-Insights.
Serienposts (`folge_id`) ab 20 h bei jedem Lauf; alle anderen ab 2 Tagen und wie das Konto einmal je UTC-Tag."""
import logging
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import optimierung, pruefen

log = logging.getLogger(__name__)
MAX_ALTER_TAGE = 21
SERIE_AB_H = 20
SERIE_FELDER = ("serie", "linie", "folge_id", "teil", "slot", "musik")
# Dimensionsfelder des Posts, die in die Insights-Zeilen gehören (eine Liste in optimierung.DIM_FELDER)
DIM_FELDER = ("art", "trial") + optimierung.DIM_FELDER + ("hintergrund",)


def alter_stunden(p, jetzt):
    """Stunden seit dem Post aus `datum` und `zeit` ("HH:MM", UTC); None, wenn eins fehlt oder unbrauchbar ist."""
    try:
        post = datetime.strptime(f"{p['datum']} {p['zeit']}", "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
    except (KeyError, ValueError, TypeError):
        return None
    try:   # `datum` ist der Slot-Tag: lief der Post erst nach Mitternacht, gehört `zeit` zum Folgetag
        slot = datetime.strptime(f"{p['datum']} {p['slot']}", "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
        post += timedelta(days=slot - post > timedelta(hours=12))
    except (KeyError, ValueError, TypeError):
        pass
    return (jetzt - post).total_seconds() / 3600


def faellige_posts(posts, heute, jetzt=None):
    """Posts mit media_id, höchstens 21 Tage alt und fällig: Serienposts mit `jetzt` und lesbarer `zeit` ab 20 h,
    sonst ab 2 Tagen (Datumsdifferenz = sicher > 24 h)."""
    heute = date.fromisoformat(heute)
    out, gesehen = [], set()
    for p in posts:
        if not p.get("media_id") or p["media_id"] in gesehen:
            continue
        try:
            alter = (heute - date.fromisoformat(p["datum"])).days
        except (KeyError, ValueError, TypeError):
            continue
        stunden = alter_stunden(p, jetzt) if jetzt and p.get("folge_id") else None
        faellig = alter >= 2 if stunden is None else stunden >= SERIE_AB_H
        if faellig and alter <= MAX_ALTER_TAGE:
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


def _hat_werte(werte):
    return isinstance(werte, dict) and any(v is not None for v in werte.values())


def heute_gemessen(insights_pfad, heute):
    """(media_ids, konto): was am UTC-Tag `heute` schon erfolgreich in insights.jsonl steht (mindestens ein Wert,
    Konto ohne `fehler`)."""
    media, konto = set(), False
    for e in pruefen.lese_log(insights_pfad):
        if not isinstance(e, dict) or e.get("datum") != heute:
            continue
        if e.get("typ") == "media" and e.get("media_id") and _hat_werte(e.get("metriken")):
            media.add(e["media_id"])
        elif e.get("typ") == "konto" and "fehler" not in e:
            konto = konto or _hat_werte({k: v for k, v in e.items() if k not in ("typ", "datum")})
    return media, konto


def sammle(client, posts_pfad, heute=None, insights_pfad=None, jetzt=None):
    """Liste neuer Einträge für insights.jsonl. Fehler einzelner Abrufe werden abgefangen; Token landet nie darin.
    Den Permalink holt der Client nur, wenn insights.jsonl (Standard: neben posts.jsonl) noch keinen für die media_id kennt."""
    jetzt = jetzt or datetime.now(timezone.utc)
    heute = heute or jetzt.strftime("%Y-%m-%d")
    eintraege = []
    insights_pfad = insights_pfad or Path(posts_pfad).parent / "insights.jsonl"
    links = bekannte_permalinks(insights_pfad)
    gemessen, konto_gemessen = heute_gemessen(insights_pfad, heute)
    for p in faellige_posts(pruefen.lese_log(posts_pfad), heute, jetzt):
        serie = bool(p.get("folge_id"))
        if not serie and p["media_id"] in gemessen:
            continue
        try:
            m = client.media_insights(p["media_id"], reel=p.get("art") == "reel")
        except Exception as e:
            log.warning("Insights für %s fehlgeschlagen: %s", p["media_id"], type(e).__name__)
            continue
        if serie and p.get("art") == "reel":
            try:
                m = {**m, "reels_skip_rate": client.media_skip_rate(p["media_id"])}
            except Exception as e:
                log.warning("Skip-Rate für %s fehlgeschlagen: %s", p["media_id"], type(e).__name__)
        link = links.get(p["media_id"])
        if not link:
            try:
                link = client.media_permalink(p["media_id"])
            except Exception as e:
                log.warning("Permalink für %s fehlgeschlagen: %s", p["media_id"], type(e).__name__)
                link = None
        stunden = alter_stunden(p, jetzt)
        eintraege.append({"typ": "media", "permalink": link, "datum": heute, "media_id": p["media_id"], "post_datum": p["datum"],
                          "metriken": m, "kennzahlen": kennzahlen(m, p.get("dauer")), "dauer": p.get("dauer"),
                          "format": p.get("format") or "unbekannt", "stil": p.get("stil"), "stimme": p.get("stimme"),
                          "hook_art": p.get("hook_art"), "thema": p.get("thema"),
                          "art": p.get("art"), "design": p.get("design"),
                          "qualitaet": p.get("qualitaet"), "struktur": p.get("struktur") or p.get("format"),
                          "hook_formel": p.get("hook_formel"), "trial": bool(p.get("trial")),
                          **{d: p.get(d) for d in DIM_FELDER if d not in ("trial", "format", "struktur", "art")},
                          **{f: p.get(f) for f in SERIE_FELDER},
                          "gemessen_um": jetzt.astimezone(timezone.utc).isoformat(timespec="minutes"),
                          "alter_h": None if stunden is None else round(stunden, 1),
                          })
    if not konto_gemessen:
        try:
            konto = client.account_insights()
        except Exception as e:
            log.warning("Konto-Insights fehlgeschlagen: %s", type(e).__name__)
            konto = {"fehler": type(e).__name__}
        konto.pop("username", None)  # Log ist öffentlich: kein Kontoname, nur Zahlen
        eintraege.append({"typ": "konto", "datum": heute, **konto})
    return eintraege
