"""Figur "robot" (runder Look): matter heller Rumpf mit warmem Akzent, Kopf als abgerundeter Bildschirm mit Leuchtgesicht, kurze Arme
mit Greifern, zwei Fuesse, Antenne mit Licht. Teile wie stadt_figuren.baue_figur; bewege ruft am Ende `stelle` (Gesicht oder, mit
f["schirm"], die Aufschrift aus stadt.py)."""
import math

import stadt_block as block
import stadt_figuren as figuren
import stadt_sets

HELL, AKZENT, DUNKEL, SCHIRM, LICHT = "#E9E6DE", "#F29A3A", "#55606E", "#16252F", "@roboter"
VORN = -0.40           # Vorderseite des Kopfes
SCHIRM_Y = VORN - 0.03
AUGE_X, AUGE_Z, MUND_Z = 0.2, 0.62, 0.34


def quader(pos, groesse, farbe, eltern=None, fase=0.03, rot=None):
    """Kasten mit runden Kanten aus stadt_figuren (wie die anderen runden Figuren)."""
    return figuren.kasten(pos, groesse, farbe, fase, eltern, rot)


def _strich(eltern, x, z, breit, winkel=0.0, dick=0.05):
    o = quader((x, 0, z), (breit, 0.012, dick), LICHT, eltern, 0.004, (0, -winkel, 0))
    o.hide_render = True
    return o


def _augen(kopf):
    augen, teile = [], []
    for sx in (-1, 1):
        g = figuren.leer((sx * AUGE_X, SCHIRM_Y, AUGE_Z), kopf)
        pivot = figuren.leer((0, 0, 0), g)   # bewege dreht hier wie am Lid; `stelle` liest den Winkel
        formen = dict(
            neutral=[quader((0, 0, 0), (0.14, 0.012, 0.18), LICHT, g, 0.05)],
            happy=[_strich(g, q * 0.045, 0.0, 0.11, -q * 0.7) for q in (-1, 1)],
            sad=[quader((0, 0, -0.03), (0.13, 0.012, 0.12), LICHT, g, 0.04), _strich(g, 0.0, 0.1, 0.17, -sx * 0.45, 0.04)],
            scared=[quader((0, 0, 0.01), (0.17, 0.012, 0.23), LICHT, g, 0.08)],
            suspicious=[quader((0, 0, -0.01), (0.17, 0.012, 0.065), LICHT, g, 0.02), _strich(g, 0.0, 0.085, 0.18, sx * 0.25, 0.035)],
            zu=[_strich(g, 0.0, 0.0, 0.16, 0.0, 0.035)])
        augen.append((g, pivot, [], sx))
        teile.append(formen)
    return augen, teile


def _mund(kopf):
    g = figuren.leer((0, SCHIRM_Y, MUND_Z), kopf)
    formen = dict(
        neutral=[_strich(g, 0.0, 0.0, 0.2)],
        happy=[_strich(g, 0.0, -0.035, 0.16), _strich(g, -0.11, 0.0, 0.11, -0.7), _strich(g, 0.11, 0.0, 0.11, 0.7)],
        sad=[_strich(g, 0.0, 0.015, 0.14), _strich(g, -0.1, -0.02, 0.11, 0.7), _strich(g, 0.1, -0.02, 0.11, -0.7)],
        scared=[_strich(g, -0.06, 0.0, 0.08, 0.5), _strich(g, 0.0, 0.0, 0.08, -0.5), _strich(g, 0.06, 0.0, 0.08, 0.5)],
        suspicious=[_strich(g, 0.03, 0.0, 0.2, 0.22)])
    offen = quader((0, SCHIRM_Y, MUND_Z), (2.0, 0.3, 2.4), LICHT, kopf, 0.3)   # bewege setzt die Skala (mund_masse)
    offen.scale = block.WEG
    return formen, offen


def baue(wurzel=None):
    stadt_sets.AKT["weich"] = 6   # weiche Rundungen nur fuer diese Figur (stadt_sets.kasten)
    try:
        return _baue(wurzel)
    finally:
        stadt_sets.AKT.pop("weich", None)


def _baue(wurzel):
    w = figuren.leer((0, 0, 0), wurzel)
    koerper = figuren.leer((0, 0, 0), w)
    beine, arme, pfoten = [], [], []
    for sx in (-1, 1):
        b = figuren.leer((sx * 0.2, 0, 0.42), koerper)
        quader((0, 0, -0.17), (0.17, 0.18, 0.3), DUNKEL, b, 0.06)
        quader((0, -0.06, -0.34), (0.32, 0.44, 0.17), AKZENT, b, 0.08)
        beine.append(b)
    quader((0, 0, 0.71), (0.72, 0.56, 0.66), HELL, koerper, 0.25)
    quader((0, -0.285, 0.74), (0.34, 0.035, 0.24), AKZENT, koerper, 0.09)
    quader((0, 0, 1.06), (0.3, 0.3, 0.14), DUNKEL, koerper, 0.05)
    for sx in (-1, 1):
        figuren.kugel((sx * 0.33, -0.02, 0.94), (0.12, 0.12, 0.12), DUNKEL, koerper)   # Schultergelenk: hier setzt der Arm an
        a = figuren.leer((sx * 0.36, -0.02, 0.94), koerper)
        quader((sx * 0.055, 0, -0.19), (0.14, 0.15, 0.44), DUNKEL, a, 0.06, (0, -sx * 0.26, 0))
        h = figuren.kugel((sx * 0.11, -0.02, -0.43), figuren.PFOTE, HELL, a)   # Einheitskugel: bewege setzt die Skala PFOTE
        for q in (-1, 1):   # zwei Greiferbacken
            figuren.kugel((q * 0.55, -0.1, -0.95), (0.32, 0.5, 0.55), AKZENT, h)
        arme.append((a, sx))
        pfoten.append(h)

    kopf = figuren.leer((0, 0, 1.06), koerper)
    quader((0, 0, 0.52), (1.14, 0.8, 0.94), HELL, kopf, 0.24)
    quader((0, VORN + 0.13, 0.52), (0.92, 0.3, 0.68), SCHIRM, kopf, 0.135)   # tief genug fuer runde Ecken
    for sx in (-1, 1):
        quader((sx * 0.59, 0, 0.52), (0.09, 0.3, 0.3), AKZENT, kopf, 0.1)
    quader((0, 0, 1.06), (0.05, 0.05, 0.2), DUNKEL, kopf, 0.01)
    figuren.kugel((0, 0, 1.21), (0.09, 0.09, 0.09), LICHT, kopf)

    augen, atl = _augen(kopf)
    formen, offen = _mund(kopf)
    lachen = figuren.leer((0, 0, 0), kopf)
    lachen.scale = block.WEG
    return dict(wurzel=w, gr=1.18, name="robot", p=dict(fell=HELL, ohren="keine", gr=1.18, gang=1.0), koerper=koerper, kopf=kopf,
                kopf_z=1.06, kopf_y=0.0, beine=beine, arme=arme, pfoten=pfoten, ohren=[], schwanz=None, augen=augen, brauen=[],
                mund=({}, offen), lachen=lachen, zunge=None, halstuch=[], linie=[], block=stelle, teile=dict(augen=atl, mund=formen),
                klecks_ort=(VORN - 0.11, 0.43))


def stelle(f, ausdruck):
    """Nach bewege: Augen und Mund passend zu Ausdruck, Lidschlag und Sprechen; mit f["schirm"] ist das Gesicht aus."""
    t, aus = f["teile"], bool(f.get("schirm"))
    form = ausdruck if ausdruck in t["mund"] else "neutral"
    for (_, pivot, _, _), formen in zip(f["augen"], t["augen"]):
        jetzt = "zu" if block.lid_anteil(math.degrees(pivot.rotation_euler[0])) > 0.85 else form
        for name, teile in formen.items():
            for o in teile:
                o.hide_render = aus or name != jetzt
    offen = f["mund"][1]
    if f["lachen"].scale[2] > 0.002:   # lachend sprechen: breit und flacher
        x, y, z = f["lachen"].scale
        offen.scale = (x, y, z * 0.8)
    auf = offen.scale[2] > 0.002
    offen.hide_render = aus or not auf
    for name, teile in t["mund"].items():
        for o in teile:
            o.hide_render = aus or auf or name != form
