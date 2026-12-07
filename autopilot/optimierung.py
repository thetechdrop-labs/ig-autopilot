"""Leistungsabhängige Rotation von Stil, Stimme und Hook-Art anhand der gesammelten Insights."""
import random
import statistics
from collections import defaultdict

from . import pruefen

DEFAULTS = {"min_posts": 6, "ausnutzen": 0.7, "kennzahl": "views"}


def letzte_je_media(eintraege, kennzahl="views"):
    """Neuester Insights-Eintrag je media_id (Zeilen mit Kennzahl None zählen nicht)."""
    neu = {}
    for e in eintraege:
        if e.get("typ", "media") != "media" or not e.get("media_id"):
            continue
        if (e.get("metriken") or {}).get(kennzahl) is None:
            continue
        neu[e["media_id"]] = e  # Datei ist chronologisch: später überschreibt
    return list(neu.values())


def waehle(dimension, varianten, n, eintraege, config, datum, slot):
    """Variante für `dimension` ("stil"|"stimme"|"hook_art").

    Vorher (zu wenig Daten): zyklisch varianten[n % Länge]. Sobald jede Variante min_posts Posts mit Insights
    hat: mit Wahrscheinlichkeit `ausnutzen` die mit dem höchsten Median der Kennzahl, sonst zyklisch
    (so bleibt keine Variante dauerhaft ungetestet). Zufall aus Datum+Slot+Dimension: deterministisch."""
    zyklisch = varianten[n % len(varianten)]  # bisheriger Zyklus (inkl. Wiederholungen wie [A, B, A])
    varianten = list(dict.fromkeys(varianten))
    o = {**DEFAULTS, **(config.get("optimierung") or {})}
    werte = defaultdict(list)
    for e in letzte_je_media(eintraege, o["kennzahl"]):
        if e.get(dimension) in varianten:
            werte[e[dimension]].append(e["metriken"][o["kennzahl"]])
    if any(len(werte[v]) < o["min_posts"] for v in varianten):
        return zyklisch
    if random.Random(f"{datum}|{slot}|{dimension}").random() < o["ausnutzen"]:
        return max(varianten, key=lambda v: (statistics.median(werte[v]), -varianten.index(v)))
    return zyklisch


def lade_insights(pfad):
    return pruefen.lese_log(pfad)
