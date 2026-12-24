"""Leistungsabhängige Rotation von Stil, Stimme und Hook-Art anhand der gesammelten Insights."""
import random
from datetime import date
import statistics
from collections import defaultdict

from . import pruefen

DEFAULTS = {"min_posts": 6, "ausnutzen": 0.7, "kennzahl": "views"}


MIN_ALTER_TAGE = 7  # jüngere Posts haben noch keine aussagekräftigen Werte


# Einzige Liste der Dimensionsfelder von Posts/Insights (insights.py importiert sie; ergaenze_aus_posts heilt alle)
DIM_FELDER = ("saeule", "format", "struktur", "hook_formel", "design", "stil", "stimme", "laenge", "tempo", "hook_art",
              "untertitel", "beat", "einstieg", "hooktext", "schluss")


# Viral-Umbau 11.12.: Reels laufen fest auf glow/fix, diese Dimensionen zählen für Reels nicht mehr in der Leistungswahl
# (Karussell-Design bleibt leistungsabhängig). saeule/hook_formel werden nur für Posts ab config `stichtag_viral` gewertet.
REEL_FEST = ("design", "tempo")
AB_STICHTAG = ("saeule", "hook_formel")


def stichtag_viral(config):
    """ISO-Datum `stichtag_viral` aus der Konfiguration oder None (ungültig = None = keine Einschränkung)."""
    v = (config or {}).get("stichtag_viral")
    v = v.isoformat() if hasattr(v, "isoformat") else v
    try:
        return date.fromisoformat(str(v)[:10]).isoformat() if v else None
    except ValueError:
        return None


def min_alter_tage(config, art):
    """Mindestalter in Tagen: Reels `optimierung.min_alter_tage_reel` (Default MIN_ALTER_TAGE), Karussell fest MIN_ALTER_TAGE."""
    if art == "reel":
        try:
            return max(0, int((config.get("optimierung") or {}).get("min_alter_tage_reel", MIN_ALTER_TAGE)))
        except (TypeError, ValueError):
            pass
    return MIN_ALTER_TAGE


def ergaenze_aus_posts(insights, posts):
    """Fehlende/None-Dimensionsfelder je media_id aus den Post-Log-Einträgen auffüllen (heilt Altdaten). Neue Liste."""
    je_media = {p["media_id"]: p for p in posts if isinstance(p, dict) and p.get("media_id")}
    out = []
    for e in insights:
        p = je_media.get(e.get("media_id")) if isinstance(e, dict) else None
        if p:
            e = {**e, **{d: p[d] for d in DIM_FELDER if e.get(d) is None and p.get(d) is not None}}
        out.append(e)
    return out


def _zahl(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def kennzahl_wert(e, kennzahl):
    """Zahl der Kennzahl aus `metriken`, sonst aus den abgeleiteten `kennzahlen` (z. B. watch_anteil); sonst None."""
    for q in ("metriken", "kennzahlen"):
        w = (e.get(q) or {}).get(kennzahl)
        if _zahl(w):
            return w
    return None


def kennzahl_fuer(o, art):
    """Kennzahl für die Art: Reels nutzen `kennzahl_reel` (Rückfall `kennzahl`)."""
    return (o.get("kennzahl_reel") if art == "reel" else None) or o["kennzahl"]


REIF_TAGE = 2  # Serienposts werden ab 20 h gemessen; ausgewertet wird wie bisher erst ab 2 Kalendertagen


def _reif(e):
    try:
        return (date.fromisoformat(e["datum"]) - date.fromisoformat(e["post_datum"])).days >= REIF_TAGE
    except (KeyError, ValueError, TypeError):
        return True   # Alter unbekannt: zählt wie bisher


def _ohne_zahlen(e):
    m = e.get("metriken")
    return not (isinstance(m, dict) and any(_zahl(v) for v in m.values()))


def letzter_stand(eintraege):
    """{media_id: letzte reife Media-Messung}; die Datei ist chronologisch. Frühmessungen zählen nicht, eine Messung
    ohne jede Zahl verdrängt keine mit Zahlen."""
    out = {}
    for e in eintraege:
        if not isinstance(e, dict) or e.get("typ", "media") != "media" or not e.get("media_id") or not _reif(e):
            continue
        alt = out.get(e["media_id"])
        if alt is None or not _ohne_zahlen(e) or _ohne_zahlen(alt):
            out[e["media_id"]] = e
    return out


def letzte_je_media(eintraege, kennzahl="views", datum=None, min_alter=MIN_ALTER_TAGE):
    """Neuester Insights-Eintrag je media_id (`letzter_stand`). Zeilen ohne Zahl für die Kennzahl zählen nicht; mit `datum` nur
    Posts, die dann mindestens MIN_ALTER_TAGE alt sind (post_datum aus dem Post-Log)."""
    heute = date.fromisoformat(datum) if datum else None
    brauchbar = []
    for e in eintraege:
        if kennzahl_wert(e, kennzahl) is None:
            continue
        if heute is not None:
            try:
                if (heute - date.fromisoformat(e["post_datum"])).days < min_alter:
                    continue
            except (KeyError, ValueError, TypeError):
                continue
        brauchbar.append(e)
    return list(letzter_stand(brauchbar).values())


def von_art(eintraege, art):
    """Nur Einträge der Art (Reels nur Reels, Karussell nur Karussell); ältere Einträge ohne `art` sind Reels."""
    return [e for e in eintraege if (e.get("art") or "reel") == art]


def waehle(dimension, varianten, n, eintraege, config, datum, slot, art=None):
    """Variante für `dimension` ("stil"|"stimme"|"hook_art"|"design"|"laenge"|"tempo"), mit `art` nur Insights dieser Art.

    Vorher (zu wenig Daten): zyklisch varianten[n % Länge]. Sobald jede Variante min_posts Posts mit Insights
    hat: mit Wahrscheinlichkeit `ausnutzen` die mit dem höchsten Median der Kennzahl, sonst zyklisch
    (so bleibt keine Variante dauerhaft ungetestet). Zufall aus Datum+Slot+Dimension: deterministisch."""
    zyklisch = varianten[n % len(varianten)]  # bisheriger Zyklus (inkl. Wiederholungen wie [A, B, A])
    if art == "reel" and dimension in REEL_FEST:
        return zyklisch   # feste Reel-Werte (glow/fix): nie leistungsabhängig umschalten
    varianten = list(dict.fromkeys(varianten))
    o = {**DEFAULTS, **(config.get("optimierung") or {})}
    werte = defaultdict(list)
    kz = kennzahl_fuer(o, art)
    stichtag = stichtag_viral(config) if dimension in AB_STICHTAG else None
    for e in letzte_je_media(von_art(eintraege, art) if art else eintraege, kz, datum, min_alter_tage(config, art)):
        if stichtag and str(e.get("post_datum") or "")[:10] < stichtag:
            continue   # Posts vor dem Viral-Umbau sagen über die neuen saeule/hook_formel-Werte nichts
        wert = e.get(dimension) or ("standard" if dimension == "design" else None)   # Einträge vor der Design-Dimension
        if wert in varianten:
            werte[wert].append(kennzahl_wert(e, kz))
    if any(len(werte[v]) < o["min_posts"] for v in varianten):
        return zyklisch
    if random.Random(f"{datum}|{slot}|{dimension}").random() < o["ausnutzen"]:
        return max(varianten, key=lambda v: (statistics.median(werte[v]), -varianten.index(v)))
    return zyklisch


def lade_insights(pfad):
    """Nur brauchbare Zeilen (dict mit dict-metriken); kaputte werden still übersprungen, nie eine Exception."""
    try:
        zeilen = pruefen.lese_log(pfad)
    except Exception:
        return []
    out = []
    for e in zeilen:
        m = e.get("metriken") if isinstance(e, dict) else None
        if isinstance(m, dict):
            out.append({**e, "metriken": {k: v for k, v in m.items() if _zahl(v)}})
    return out
