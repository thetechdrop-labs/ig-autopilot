"""Andockpunkt für Bild-Beats (Bildzustand je Satz/Wort). Schlank: Easing, Status-Pille, Weiche zu `zustand` und `mockup`.

Die Module `autopilot.zustand` (Szenenfeld `zustand`) und `autopilot.mockup` (Szenenfeld `ui`) entstehen in eigenen Paketen und
werden erst beim Zeichnen geladen. Fehlt ein Modul oder wirft es, setzt `zeichne` `s["beat_fehler"]` und gibt False zurück:
der Renderer zeigt dann die bisherige Szene. Nach außen kommt nie eine Exception."""
import importlib
import logging

from PIL import Image, ImageDraw

log = logging.getLogger(__name__)


def ease_out(x):
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3


def ease_back(x):
    from .reel import ease_back as eb   # lazy: reel importiert beat nicht beim Laden
    return eb(x)


def tween(von, bis, x):
    """Lineare Mischung von `von` nach `bis` bei x in [0, 1] (x wird begrenzt); Zahlen oder gleich lange Tupel/Listen."""
    x = max(0.0, min(1.0, x))
    if isinstance(von, (tuple, list)):
        return type(von)(a + (b - a) * x for a, b in zip(von, bis)) if isinstance(von, tuple) else [a + (b - a) * x for a, b in zip(von, bis)]
    return von + (bis - von) * x


def chip_ebene(text, design=None, groesse=40):
    """Status-Pille (RGBA, nur so groß wie nötig): Großbuchstaben, Farben aus reel.design_voll(design); hell: Akzent auf
    Akzent-Tönung, glow: weiß auf dunkel mit Akzent-Rand."""
    from . import reel
    d = reel.design_voll(design)
    acc = reel.rgb(d["akzent"])
    glow = d["look"] == "glow"
    t = reel.sauber(str(text or "")).upper()
    f = reel.font("Inter", groesse, 800)
    while f.getlength(t) > reel.W - 180 - 2 * groesse and groesse > 20:
        groesse -= 4
        f = reel.font("Inter", groesse, 800)
    px, py = int(groesse * 0.8), int(groesse * 0.45)
    w, h = int(f.getlength(t)) + 2 * px, int(groesse * 1.2) + 2 * py
    e = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    dr = ImageDraw.Draw(e)
    if glow:
        dr.rounded_rectangle([0, 0, w - 1, h - 1], h // 2, fill=(14, 14, 16, 235), outline=acc + (255,), width=3)
        farbe = (255, 255, 255)
    else:
        dr.rounded_rectangle([0, 0, w - 1, h - 1], h // 2, fill=acc + (38,), outline=acc + (160,), width=2)
        farbe = acc
    dr.text((w / 2, h / 2), t, font=f, fill=farbe, anchor="mm")
    return e


def hat_beat(s):
    """Szene trägt ein Bild-Beat-Feld (`zustand` oder `ui`) und ist nicht schon als fehlgeschlagen markiert."""
    return bool(s.get("zustand") or s.get("ui")) and not s.get("beat_fehler")


def zeichne(img, s, lt, t, renderer):
    """Zeichnet den Bild-Beat der Szene auf `img` (in place) über das passende Modul. True bei Erfolg; sonst False, mit
    `s["beat_fehler"] = True` (einmal log.warning). Nie eine Exception."""
    modul = "zustand" if s.get("zustand") else "mockup" if s.get("ui") else None
    if modul is None:
        return False
    try:
        m = importlib.import_module(f"autopilot.{modul}")
    except ImportError:
        if not s.get("beat_fehler"):
            log.info("Bild-Beat %s: Modul fehlt, bisherige Szene", modul)
        s["beat_fehler"] = True
        return False
    try:
        if m.zeichne(img, s, lt, t, renderer):
            return True
    except Exception as e:
        if not s.get("beat_fehler"):
            log.warning("Bild-Beat %s nicht möglich (%s: %s): bisherige Szene", modul, type(e).__name__, str(e)[:120])
    s["beat_fehler"] = True   # auch bei False: sonst baut der Renderer die Basis je Frame neu
    return False
