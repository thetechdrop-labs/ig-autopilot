"""Hintergrund-Loop `licht`: weiche Lichtpartikel und Bokeh-Scheiben, langsam treibend. Aufruf:
blender -b --factory-startup --python hg_licht.py -- --variante dunkel|hell --ausgabe DIR [--bilder 1,75,150]
Nahtlos: Positionen/Groessen sind sin/cos(k*phase) mit ganzzahligem k (siehe hg_code.phase)."""
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hg_code as hc   # noqa: E402

FARBEN = {
    "dunkel": {"bg": "#04050A", "farben": ["#27D3FF", "#27D3FF", "#8B5CFF", "#8B5CFF", "#FF5FD2", "#BFE9FF"], "alpha": (0.05, 0.20),
               "st": 1.6, "ruhe": 0.88},
    "hell": {"bg": "#F4F6FA", "farben": ["#0071E3", "#0071E3", "#6FB0FF", "#9CC4F5", "#C9D9F2", "#FFFFFF"], "alpha": (0.12, 0.34),
             "st": 1.0, "ruhe": 0.72},
}


def baue_licht(opt):
    var = opt["variante"]
    c = FARBEN[var]
    sc = hc.szene(opt, c["bg"], glow=(0.6, 7, 0.5) if var == "dunkel" else None)
    cam = hc.kamera(sc)
    rnd = random.Random(23)
    teile = []
    for i in range(34):   # grosse Bokeh-Scheiben
        farbe = rnd.choice(c["farben"])
        a = rnd.uniform(*c["alpha"])
        m = hc.mat_weich("b%d" % i, farbe, c["st"], a, var == "dunkel", kante=rnd.choice((1.6, 2.5, 4.0)))
        r = rnd.uniform(0.35, 1.7)
        y = rnd.uniform(-3, 7)
        d = y + 12
        o = hc.scheibe(sc, "b%d" % i, m, (0, y, 0), r)
        teile.append((o, rnd.uniform(-0.5, 0.5) * d * 0.9, rnd.uniform(-0.5, 0.5) * d * 1.6, y, r, rnd.uniform(0.5, 1.4),
                      rnd.choice((1, 1, 2)), rnd.uniform(0, 6.28), rnd.uniform(0, 6.28)))
    for i in range(55):   # kleine helle Funken
        farbe = rnd.choice(c["farben"])
        m = hc.mat_weich("s%d" % i, farbe, c["st"] * 2.2, rnd.uniform(0.5, 0.9), var == "dunkel", kante=3.0)
        r = rnd.uniform(0.04, 0.13)
        y = rnd.uniform(-4, 5)
        d = y + 12
        o = hc.scheibe(sc, "s%d" % i, m, (0, y, 0), r)
        teile.append((o, rnd.uniform(-0.5, 0.5) * d * 0.9, rnd.uniform(-0.5, 0.5) * d * 1.6, y, r, rnd.uniform(0.3, 0.9),
                      rnd.choice((1, 2, 3)), rnd.uniform(0, 6.28), rnd.uniform(0, 6.28)))
    hc.ruhe_scheibe(cam, c["bg"], c["ruhe"])

    def update(f):
        t = hc.phase(f)
        for o, x, z, y, r, amp, k, p1, p2 in teile:
            o.location = (x + amp * math.sin(k * t + p1), y, z + 1.4 * amp * math.cos(k * t + p2))
            s = 1 + 0.12 * math.sin(t + p1)
            o.scale = (r * s, r * s, r * s)

    hc.rendern(sc, opt, update)


if hc.bpy is not None and __name__ == "__main__":
    baue_licht(hc.args())
