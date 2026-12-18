"""Lernen: Outlier-Erkennung je Format und Trial-Merker. Ausgabe fuer die Strategie: log/outlier.jsonl.

Je Zeile: {"datum","media_id","post_datum","format","metrik","wert","median","faktor","klasse"("outlier"|"stark"),
           "n","thema","hook_art","hook_formel"}. Format wird immer genannt; Vergleich nur innerhalb des gleichen Formats.
Nur Insights mit datum < heute (keine halbreifen Zahlen). Trial-Merker: log/trial_merker.json.
"""
import json
import random
import statistics
from datetime import date, timedelta
from pathlib import Path

OUTLIER = 3.0
STARK = 5.0
MIN_N = 10        # Posts je Format fuer eine belastbare Median-Basis
FENSTER = 20      # Median der letzten ~20 Posts
OPTIMIERT = ("sends_reach", "saves_reach")
FAKTOR_NEU = 2.5  # Schwelle fuer views und watch_anteil (Median der eigenen Reels je Format)
NEUE_METRIKEN = ("views", "watch_anteil")
TRIAL_PAUSE_TAGE = 7


def _lese(pfad):
    out = []
    try:
        with open(pfad, encoding="utf-8") as f:
            for z in f:
                try:
                    out.append(json.loads(z))
                except ValueError:
                    pass
    except OSError:
        pass
    return out


def _kz(e):
    k = e.get("kennzahlen")
    if k is None:
        from .insights import kennzahlen
        k = kennzahlen(e.get("metriken"))
    return k


def _wert(e, metrik):
    """Messwert einer Metrik oder None (fehlend, null, keine Zahl)."""
    if metrik == "views":
        w = (e.get("metriken") or {}).get("views")
    else:
        w = (_kz(e) or {}).get(metrik)
    return w if isinstance(w, (int, float)) and not isinstance(w, bool) else None


def finde_outlier(eintraege, heute, min_n=MIN_N, fenster=FENSTER, posts=None, faktor_neu=FAKTOR_NEU):
    """Outlier je Format. Ein Post je media_id (letzter Eintrag), nur datum < heute.
    sends_reach/saves_reach ab Faktor 3, views/watch_anteil ab `faktor_neu` (Standard 2,5); Feld `grund` nennt die Schwelle."""
    hf = {p["media_id"]: p.get("hook_formel") for p in (posts or []) if p.get("media_id")}
    je_post = {}
    for e in eintraege:
        if e.get("typ") == "media" and e.get("media_id") and str(e.get("datum", "")) < heute:
            je_post[e["media_id"]] = e
    gruppen = {}
    for e in je_post.values():
        gruppen.setdefault(e.get("format") or "unbekannt", []).append(e)
    out = []
    for fmt, liste in sorted(gruppen.items()):
        liste.sort(key=lambda e: (e.get("post_datum") or "", e["media_id"]))
        for metrik in OPTIMIERT + NEUE_METRIKEN:
            schwelle = faktor_neu if metrik in NEUE_METRIKEN else OUTLIER
            werte = [(e, _wert(e, metrik)) for e in liste]
            werte = [(e, w) for e, w in werte if w is not None]
            if len(werte) < min_n:
                continue
            letzte = werte[-fenster:]
            med = statistics.median(w for _, w in letzte)
            if med <= 0:
                continue
            for e, w in werte:
                faktor = w / med
                if faktor >= schwelle:
                    out.append({"datum": heute, "media_id": e["media_id"], "post_datum": e.get("post_datum"),
                                "format": fmt, "metrik": metrik, "wert": w, "median": round(med, 6),
                                "faktor": round(faktor, 2), "klasse": "stark" if faktor >= STARK else "outlier",
                                "n": len(werte), "grund": f"{metrik} >= {schwelle}x Median", "thema": e.get("thema"), "hook_art": e.get("hook_art"),
                                "hook_formel": e.get("hook_formel") or hf.get(e["media_id"])})
    return out


def schreibe_outlier(root, heute, **kw):
    """Liest log/insights.jsonl, schreibt log/outlier.jsonl neu (Stand je Lauf). Gibt die Liste zurueck."""
    root = Path(root)
    res = finde_outlier(_lese(root / "log" / "insights.jsonl"), heute, posts=_lese(root / "log" / "posts.jsonl"), **kw)
    pfad = root / "log" / "outlier.jsonl"
    pfad.parent.mkdir(parents=True, exist_ok=True)
    with open(pfad, "w", encoding="utf-8") as f:
        for r in res:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    schreibe_gewinner(root, heute, res)
    return res


# --- Outlier-Remix: Gewinner der letzten 7 Tage (log/gewinner.jsonl) ---
GEWINNER_TAGE = 7
REMIX_ANTEIL = 0.2
REMIX_HINWEIS = "Remix of one of our own winning posts: new hook, new angle, never reuse wording."


def schreibe_gewinner(root, heute, outlier):
    """Outlier (klasse outlier|stark) von Posts der letzten 7 Tage -> log/gewinner.jsonl (neu geschrieben, ein Eintrag
    je media_id, höchster Faktor). Rückgabe: Liste."""
    grenze = (date.fromisoformat(heute) - timedelta(days=GEWINNER_TAGE)).isoformat()
    je = {}
    for o in outlier or []:
        if o.get("klasse") not in ("outlier", "stark") or not o.get("media_id") or not o.get("thema") or not o.get("format"):
            continue
        if str(o.get("post_datum") or "") < grenze:
            continue
        if o["media_id"] not in je or o.get("faktor", 0) > je[o["media_id"]].get("faktor", 0):
            je[o["media_id"]] = o
    felder = ("media_id", "post_datum", "format", "thema", "hook_art", "hook_formel", "klasse", "faktor", "metrik")
    res = [{"datum": heute, **{k: o.get(k) for k in felder}} for o in je.values()]
    pfad = Path(root) / "log" / "gewinner.jsonl"
    pfad.parent.mkdir(parents=True, exist_ok=True)
    with open(pfad, "w", encoding="utf-8") as f:
        for r in res:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return res


def waehle_remix(root, datum, art, config, posts, zufall=None):
    """Ein Gewinner (dict) für einen Remix oder None. Regeln: Datei fehlt/leer -> None; höchstens 1 Remix pro Tag
    (Feld `remix` im Posts-Log); jeder Gewinner nur einmal; Format passt zur Art (R*=reel, C*=karussell); Wahrscheinlichkeit
    config.remix.anteil (Standard 0.2)."""
    rm = config.get("remix") if isinstance(config, dict) and isinstance(config.get("remix"), dict) else {}
    anteil = rm.get("anteil", REMIX_ANTEIL)
    if isinstance(anteil, bool) or not isinstance(anteil, (int, float)) or anteil <= 0:
        return None
    gew = _lese(Path(root) / "log" / "gewinner.jsonl")
    if not gew:
        return None
    if any(p.get("remix") and p.get("datum") == datum and not p.get("fehler") for p in posts):
        return None
    schon = {p.get("remix") for p in posts if p.get("remix")}
    pre = "R" if art == "reel" else "C"
    frei = [g for g in gew if g.get("media_id") not in schon and g.get("thema") and str(g.get("format", "")).startswith(pre)]
    if not frei:
        return None
    if (zufall if zufall is not None else random.random)() >= anteil:
        return None
    return max(frei, key=lambda g: g.get("faktor") or 0)


# --- Trial Reels: Rueckfall-Merker ---
def _merker_pfad(root):
    return Path(root) / "log" / "trial_merker.json"


def trial_gesperrt(root, heute):
    """True, wenn ein Trial-Fehler jünger als 7 Tage ist (wöchentlicher Neuversuch danach)."""
    try:
        m = json.loads(_merker_pfad(root).read_text(encoding="utf-8"))
        return date.fromisoformat(heute) < date.fromisoformat(m["datum"]) + timedelta(days=TRIAL_PAUSE_TAGE)
    except (OSError, ValueError, KeyError, TypeError):
        return False


def trial_merken(root, heute, fehler):
    pfad = _merker_pfad(root)
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_text(json.dumps({"datum": heute, "fehler": str(fehler)[:300]}, ensure_ascii=False), encoding="utf-8")


def trial_heute_schon(posts, heute):
    """Nur echte Posts (media_id) sperren den Tag; ein nur-container-Lauf zählt nicht."""
    return any(p.get("trial") and p.get("datum") == heute and p.get("media_id") for p in posts)
