"""Barkington: eigene Tierfiguren (grosser Kopf, glaenzende Augen mit Lidern, Brauen, Mund) und ihre Animation."""
import math

import stadt_sets
from stadt_sets import STANGE_R, STANGE_Y, bogen, flaeche, halbkugel, kasten, kegel, kugel, lachkugel, leer, schlauch, schwanz, strang

# Fell, Akzent (Schnauze/Bauch), Ohrenfarbe, Ohrform, Schwanz, Groesse, Kleidung, Extras
STECKBRIEF = {
    "bruno": dict(fell="#A8642F", hell="#F7E2BC", ohr="#6E3B1C", ohren="schlapp", schwanz="wedel", gr=1.0, kleid=None, extra=("halstuch",), iris="#4A2410"),
    "emma": dict(fell="#8F87AD", hell="#EDE8F5", ohr="#8F87AD", ohren="spitz", schwanz="lang", gr=1.02, kleid="#F2B134", extra=("schnurr", "schleife"),
                 iris="#2F7A52", lid=38),
    "max": dict(fell="#E3AE62", hell="#FBEBC9", ohr="#B97F38", ohren="schlapp", schwanz="wedel", gr=1.26, kleid="#5FA86A", extra=("kappe", "zunge"),
                iris="#3A2A18", schiel=True),
    "mum": dict(fell="#C4814C", hell="#FBE7C6", ohr="#8F5530", ohren="lang", schwanz="wedel", gr=1.32, kleid="#3FA9A0", extra=("schuerze", "blume"),
                iris="#3D2314", wimpern=True),
    "mayor": dict(fell="#6F7688", hell="#E9E6E1", ohr="#4E5466", ohren="rund", schwanz="kurz", gr=1.4, kleid="#3B3A63", extra=("zylinder", "schaerpe", "bart"),
                  iris="#2A2430", dick=1.22),
    "teacher": dict(fell="#F1EBE2", hell="#FFFFFF", ohr="#F1EBE2", ohren="hase", schwanz="puschel", gr=1.25, kleid="#7A4E9E", extra=("brille", "kragen"),
                    iris="#5A2E55", wimpern=True),
    "shopkeeper": dict(fell="#F2A7A0", hell="#F8C4BD", ohr="#E58A86", ohren="schwein", schwanz="ringel", gr=1.3, kleid="#FFF6E5",
                       extra=("streifen", "haube"), iris="#3A1E20", dick=1.18),
    "pup_a": dict(fell="#FBF3E6", hell="#FFFFFF", ohr="#C77B3E", ohren="schlapp", schwanz="wedel", gr=0.72, kleid=None, extra=("fleck", "band_blau"),
                  iris="#2A1A14"),
    "pup_b": dict(fell="#4A3E46", hell="#E8B77A", ohr="#2E2630", ohren="spitz", schwanz="wedel", gr=0.72, kleid=None, extra=("band_gelb",), iris="#20161A"),
    "elder": dict(fell="#8A7D70", hell="#F3EDE2", ohr="#776B60", ohren="lang", schwanz="wedel", gr=1.08, kleid="#A39488",
                  extra=("tuch", "dutt", "nickelbrille"), iris="#4A3628", wimpern=True, kopf_z=0.99, kopf_y=-0.07, gang=0.65,
                  pfote="#F3EDE2", braue="#E8E3DA"),
    "giant": dict(fell="#7A8EA6", hell="#EEF3F7", ohr="#647890", ohren="rund", schwanz="kurz", gr=2.0, kleid="#8C9DC4",
                  extra=("buschbrauen", "kurzbart", "schlafmuetze"), iris="#34466A", dick=1.3, pfote="#EEF3F7"),
    "stranger": dict(gr=1.0),   # exakt wie bruno (die Geschichten brauchen den Doppelgaenger)
    # Stoffpuppe: eigene Bauweise (stadt_puppen.py)
    "doll": dict(fell="#E9D0A9", hell="#E9D0A9", ohr="#E9D0A9", ohren="keine", schwanz=None, gr=1.12, kleid=None, iris="#33241F", extra=()),
    # eigene Bauweise (stadt_roboter.py); von hier nur Groesse, Ohren und Schwanz
    "robot": dict(fell="#E9E6DE", hell="#E9E6DE", ohr="#F29A3A", ohren="keine", schwanz=None, gr=1.18, kleid=None, iris="#7FF2DC", extra=()),
}
# Lidwinkel (Grad; groesser = weiter zu), Brauen-Neigung, Brauen-Hoehe, Mund (+1 Laecheln, -1 traurig, 0 gerade), Grundoeffnung, Augengroesse, Ohren
MIMIK = {
    "neutral": (-42, 0.0, 0.0, 1.0, 0.0, 1.0, 0.0),
    "happy": (-55, -0.1, 0.08, 1.5, 1.0, 1.04, -0.14),
    "sad": (-22, -0.5, 0.09, -1.15, 0.0, 1.0, 0.5),
    "scared": (-78, -0.35, 0.09, -0.6, 0.45, 1.13, 0.35),
    "suspicious": (8, 0.3, -0.05, 0.0, 0.0, 0.96, 0.1),
}
# Tiefe der Brauen (Ruhe, je Hoehe nach oben, je Hoehe nach unten): dicht an der Stirn, sonst schweben sie bei gedrehtem Kopf vor dem Fell.
# Oben weicht die Stirn zurueck, unten muessen sie vor dem Lid bleiben (Kopf und Lid nachgerechnet, siehe tests/test_stadt_brauen.py).
BRAUE_DUENN, BRAUE_DICK = (-0.395, 1.0, 2.1), (-0.47, 1.5, 1.0)
BRAUE_GIER = 0.35   # aussen nach hinten gedreht wie die Rundung des Kopfes
if __import__("os").environ.get("BRAUE_ALT") == "1":   # nur Probe
    BRAUE_DUENN = BRAUE_DICK = (-0.5, 1.3, 0.0)
    BRAUE_GIER = 0.0
LIDKIPP = {"sad": 0.42, "scared": 0.16, "suspicious": -0.22}   # positiv: Aussenkante des Lids tiefer

PFOTE = (0.125, 0.125, 0.12)
LIDMASS = (0.19, 0.176, 0.222)
LID_SCHIEL = 1.06   # schielende Figur: Lider etwas groesser, sonst sticht die versetzte Iris als dunkler Splitter durch

# Schnauze je Form: (Mitte, Halbachsen, Hoehe der Mundlinie, Hoehe des offenen Mundes), alles im Kopf-System
SCHNAUZE = {"normal": ((0.0, -0.45, 0.29), (0.27, 0.21, 0.18), 0.2, 0.175), "schwein": ((0.0, -0.45, 0.13), (0.19, 0.17, 0.12), 0.11, 0.09)}
MUNDWERTE = tuple(sorted({m[3] for m in MIMIK.values()}))


def schnauze_y(form, x, z):
    """Vorderseite der Schnauze (y) an der Stelle (x, z)."""
    (_, cy, cz), (rx, ry, rz), _, _ = SCHNAUZE[form]
    return cy - ry * math.sqrt(max(0.0, 1.0 - (x / rx) ** 2 - ((z - cz) / rz) ** 2))


def mund_punkte(form, mund, n=8):
    """Punkte der Mundlinie, alle auf der Schnauze (mund > 0 laecheln, < 0 traurig)."""
    zc, out = SCHNAUZE[form][2], []
    for i in range(n + 1):
        x = -0.078 + 0.156 * i / n
        z = zc + 0.022 * mund * ((x / 0.078) ** 2 - 0.45)
        out.append((x, schnauze_y(form, x, z) - 0.005, z))
    return out


def lach_form(x, z):
    """Hoehe eines Punkts der Einheitskugel im lachenden Mund: oben fast gerade, Mundwinkel hochgezogen."""
    return (0.08 * z if z > 0 else z) + 0.4 * x * x


def mund_masse(ausdruck, o):
    """(offener Mund, lachender Mund, Mundlinie sichtbar) bei Oeffnung o (0-1). Beim Lachen nie Linie und offener Mund zugleich: das sieht wie Lippenstift aus."""
    weg = (0.001, 0.001, 0.001)
    if o <= 0.04:
        return weg, weg, True
    if ausdruck == "happy":
        return weg, (0.1 + 0.015 * o, 0.045, 0.025 + 0.07 * o), False
    return (0.085 + 0.025 * o, 0.04, 0.065 * o), weg, True


def verdeckt(punkt, winkel, kipp):
    """Liegt ein Punkt des Auges unter dem Lid? (Halbkugel, Lidwinkel in Grad, Kippung in Radiant)"""
    w = math.radians(winkel)
    achse = (math.cos(w) * math.sin(kipp), -math.sin(w), math.cos(w) * math.cos(kipp))
    return sum(p / m * a for p, m, a in zip(punkt, LIDMASS, achse)) > -0.08


def lidmass(p):
    """Halbachsen der Lider einer Figur; Iris und Glanzpunkte muessen darunter Platz haben."""
    return tuple(m * (LID_SCHIEL if p.get("schiel") else 1.0) for m in LIDMASS)


def _auge(kopf, sx, p):
    g = leer((sx * 0.255, -0.43, 0.6), kopf)
    kugel((0, 0, 0), (0.175, 0.12, 0.205), "#FFFFFF", g, rau=0.25)
    iris = leer((0, -0.075, -0.012), g)
    kugel((0, 0, 0), (0.132, 0.065, 0.158), p["iris"], iris, rau=0.2)
    kugel((0, -0.045, 0), (0.085, 0.028, 0.105), "#120C10", iris, rau=0.2)
    glanz = [kugel((-0.045, -0.062, 0.066), (0.038, 0.014, 0.042), "#FFFFFF", iris, seg=10),
             kugel((0.045, -0.062, -0.05), (0.018, 0.008, 0.02), "#FFFFFF", iris, seg=8)]
    if p.get("schiel") and sx > 0:
        iris.location = (0.03, -0.075, 0.025)
    pivot = leer((0, 0, 0), g, skala=lidmass(p))
    lid = halbkugel((0, 0, 0), (1, 1, 1), p["fell"], pivot)
    if p.get("wimpern"):
        for i in (0, 1):
            strang((sx * 0.13, -0.08, 0.1 + i * 0.05), (sx * 0.23, -0.08, 0.14 + i * 0.09), 0.012, "#2A1F1B", g)
    return g, lid, [(o, tuple(a + b for a, b in zip(iris.location, o.location))) for o in glanz]


def _ohren(kopf, p):
    out = []
    for sx in (-1, 1):
        art, f = p["ohren"], p["ohr"]
        if art in ("schlapp", "lang"):
            o = leer((sx * 0.46, 0.04, 0.88), kopf)
            l = 0.41 if art == "schlapp" else 0.5
            kugel((sx * 0.19, -0.08, -l * 0.8), (0.21, 0.12, l), f, o, rot=(0, -sx * 0.2, 0))
        elif art == "spitz":
            o = leer((sx * 0.36, 0.0, 0.92), kopf, rot=(0, sx * 0.34, 0))
            kegel((0, 0, 0.17), 0.22, 0.44, f, 0.015, o)
            kegel((0, -0.1, 0.13), 0.12, 0.28, "#F2A7B4", 0.008, o)
        elif art == "rund":
            o = leer((sx * 0.44, 0.02, 0.9), kopf)
            kugel((0, 0, 0.06), (0.18, 0.09, 0.18), f, o)
            kugel((0, -0.06, 0.06), (0.1, 0.05, 0.1), "#C9A8A8", o)
        elif art == "hase":
            o = leer((sx * 0.23, 0.04, 0.96), kopf, rot=(0, sx * 0.16, 0))
            kugel((0, 0, 0.43), (0.14, 0.085, 0.5), f, o)
            kugel((0, -0.065, 0.43), (0.075, 0.035, 0.38), "#F2A7B4", o)
        else:
            o = leer((sx * 0.38, -0.05, 0.93), kopf, rot=(0.5, sx * 0.55, 0))
            kegel((0, 0, 0.1), 0.2, 0.3, f, 0.02, o)
        out.append((o, tuple(o.rotation_euler), sx))
    return out


def schwanz_verlauf(art):
    """Langer Schwanz als ein Stueck: (Punkte ab dem Drehpunkt, Radius je Punkt, erster Punkt der Spitzenfarbe).
    Gleiche Bahn und Dicke wie die Kugeln ohne config.stadt.optik "nah"."""
    if art == "wedel":
        stellen = sorted([*range(20), 13.5])   # 13,5: saubere Farbgrenze zwischen den alten Kugeln 13 und 14

        def punkt(i):
            a = i * 0.27
            return 0.06 * a, 0.07 * a + 0.02, 0.012 * a * a + 0.05 * a

        def radius(i):
            return 0.125 - 0.0035 * i if i < 17 else 0.066 - 0.016 * (i - 16)
        return [punkt(i) for i in stellen], [radius(i) for i in stellen], stellen.index(13.5)
    punkte = [(0.45 * math.sin(i / 9 * 2.0), 0.12 + 0.25 * i / 9, 1.05 * i / 9) for i in range(10)]
    punkte[0] = (0.0, 0.11, 0.0)   # dicker Ansatz, ein Stueck im Rumpf: keine Luecke
    return punkte, [0.11, 0.1] + [0.095] * 8, len(punkte)


def _schwanz(wurzel, p):
    s = leer((0, 0.3, 0.55), wurzel)
    art, f = p["schwanz"], p["fell"]
    if art in ("wedel", "lang") and stadt_sets.OPTIK["rund"]:   # ein Mesh: Kugel an Kugel sah wie eine Schraube aus
        punkte, radien, ab = schwanz_verlauf(art)
        schwanz(punkte, radien, f, p["hell"] if art == "wedel" else f, ab, s)
    elif art == "wedel":
        for i in range(20):   # dicht an dicht, laeuft spitz aus
            a = i * 0.27
            r = 0.125 - 0.0035 * i if i < 17 else 0.066 - 0.016 * (i - 16)
            kugel((0.06 * a, 0.07 * a + 0.02, 0.012 * a * a + 0.05 * a), (r, r, r), p["hell"] if i > 13 else f, s, seg=14)
    elif art == "lang":
        for i in range(10):
            a = i / 9.0
            kugel((0.45 * math.sin(a * 2.0), 0.12 + 0.25 * a, 1.05 * a), (0.09, 0.09, 0.11), f, s, seg=12)
    elif art == "puschel":
        kugel((0, 0.14, 0.02), (0.2, 0.18, 0.2), "#FFFFFF", s)
    elif art == "ringel":
        bogen((0.0, 0.14, 0.12), 0.11, 0.035, -90, 250, f, s)
    else:
        kugel((0, 0.1, 0.03), (0.14, 0.18, 0.12), f, s)
    return s


def _fremder(w):
    """Silhouette mit exakt Brunos Koerpermassen (Beine, Rumpf, Kopf, Ohren, Schwanz), dazu Mantel und Hut. Kein Gesicht."""
    f, f2 = "#17141F", "#100E17"
    koerper = leer((0, 0, 0), w)
    beine = []
    for sx in (-1, 1):
        b = leer((sx * 0.19, 0, 0.42), koerper)
        kegel((0, 0, -0.17), 0.135, 0.36, f2, 0.12, b)
        kugel((0, -0.07, -0.32), (0.175, 0.23, 0.11), f2, b)
        beine.append(b)
    kugel((0, 0, 0.7), (0.4, 0.34, 0.45), f, koerper)
    kegel((0, 0, 0.72), 0.48, 0.9, f, 0.27, koerper)
    arme = []
    for sx in (-1, 1):
        a = leer((sx * 0.36, -0.02, 0.96), koerper)
        kugel((sx * 0.05, 0, -0.19), (0.115, 0.125, 0.27), f, a, rot=(0, -sx * 0.22, 0))
        kugel((sx * 0.11, -0.02, -0.43), (0.125, 0.125, 0.12), f, a)
        arme.append((a, sx))
    p = dict(STECKBRIEF["bruno"], fell=f, hell=f, ohr=f)
    schwanz = _schwanz(koerper, p)
    kopf = leer((0, 0, 1.06), koerper)
    kugel((0, 0, 0.52), (0.63, 0.54, 0.555), f, kopf, seg=40)
    for sx in (-1, 1):
        kugel((sx * 0.36, -0.17, 0.33), (0.26, 0.27, 0.22), f, kopf)
    ohren = _ohren(kopf, p)
    hut = [kegel((0, 0.02, 0.99), 0.7, 0.05, f2, eltern=kopf, seg=32), kegel((0, 0.02, 1.17), 0.4, 0.36, f2, 0.32, kopf)]
    return dict(koerper=koerper, kopf=kopf, kopf_z=1.06, beine=beine, arme=arme, ohren=ohren, schwanz=schwanz, augen=[], brauen=[], mund=None,
                hut=hut)


BRILLE_ALT = "#2F241E"   # dunkel gegen Fell und helle Schnauze
MUETZE = ((0.0, 0.0, 0.42), (0.04, 0.2, 0.31), (0.2, 0.36, 0.22), (0.44, 0.39, 0.15), (0.64, 0.27, 0.11), (0.73, 0.04, 0.075))   # (x, z, Halbmesser)
BOMMEL = (0.75, -0.09, 0.12)


def baue_figur(name, wurzel=None, farbe=None):
    """Liefert die Teile der Figur; `farbe` ueberschreibt das Fell (Statisten)."""
    if name == "doll":
        import stadt_puppen
        return stadt_puppen.baue(wurzel)
    if name == "robot":
        import stadt_roboter
        return stadt_roboter.baue(wurzel)
    p = dict(STECKBRIEF[name])
    if farbe:
        p["fell"] = p["ohr"] = farbe
        p["extra"] = ()
    w = leer((0, 0, 0), wurzel)
    if name == "stranger":
        t = _fremder(w)
        t.update(wurzel=w, gr=p["gr"], name=name, p=p)
        return t
    ex, f, hell, dick = p["extra"], p["fell"], p["hell"], p.get("dick", 1.0)
    kl = p["kleid"] or f
    koerper = leer((0, 0, 0), w)
    beine = []
    for sx in (-1, 1):
        b = leer((sx * 0.19 * dick, 0, 0.42), koerper)
        kegel((0, 0, -0.17), 0.135, 0.36, f, 0.12, b)
        kugel((0, -0.07, -0.32), (0.175, 0.23, 0.11), p.get("pfote", f), b)
        kugel((0, -0.235, -0.33), (0.11, 0.08, 0.075), hell, b, seg=14)
        beine.append(b)
    kugel((0, 0, 0.7), (0.4 * dick, 0.34 * dick, 0.45), kl, koerper)
    if not p["kleid"]:
        kugel((0, -0.215, 0.66), (0.27, 0.15, 0.32), hell, koerper)
    if "schuerze" in ex or "streifen" in ex:
        kugel((0, -0.23 * dick, 0.6), (0.29, 0.14, 0.33), "#FFF6E5" if "schuerze" in ex else "#5BA8D9", koerper)
        if "streifen" in ex:   # Tasche und Traeger der Ladenschuerze
            kasten((0, -0.385 * dick, 0.54), (0.26, 0.05, 0.16), "#FFF6E5", 0.03, koerper)
            for sx in (-1, 1):
                strang((sx * 0.14, -0.34 * dick, 0.82), (sx * 0.27, -0.24 * dick, 1.03), 0.035, "#5BA8D9", koerper)
    arme, pfoten = [], []
    for sx in (-1, 1):
        a = leer((sx * 0.36 * dick, -0.02, 0.96), koerper)
        kugel((sx * 0.05, 0, -0.19), (0.115, 0.125, 0.27), kl, a, rot=(0, -sx * 0.22, 0))
        pfoten.append(kugel((sx * 0.11, -0.02, -0.43), PFOTE, p.get("pfote", f), a))
        arme.append((a, sx))
    schwanz = _schwanz(koerper, p)
    kopf_z, kopf_y = p.get("kopf_z", 1.06), p.get("kopf_y", 0.0)   # gebeugt: Kopf tiefer und weiter vorn
    kopf = leer((0, kopf_y, kopf_z), koerper)
    breit = 0.66 if name in ("mayor", "giant") else 0.63
    kugel((0, 0, 0.52), (breit, 0.54, 0.555), f, kopf, seg=40)
    for sx in (-1, 1):
        kugel((sx * 0.36, -0.17, 0.33), (0.26, 0.27, 0.22), f, kopf)
    # Schnauze
    if p["ohren"] == "schwein":
        kegel((0, -0.55, 0.34), 0.19, 0.2, hell, 0.17, kopf, (math.pi / 2, 0, 0), 28)
        for sx in (-1, 1):
            kugel((sx * 0.065, -0.655, 0.35), (0.032, 0.015, 0.05), "#9A4A50", kopf, seg=10)
        form = "schwein"
        kugel(SCHNAUZE[form][0], SCHNAUZE[form][1], hell, kopf)
    else:
        form = "normal"
        kugel(SCHNAUZE[form][0], SCHNAUZE[form][1], hell, kopf)
        kugel((0, -0.652, 0.385), (0.095, 0.06, 0.066), "#E0707E" if name in ("emma", "teacher") else "#2B1B18", kopf, rau=0.3)
        kugel((-0.03, -0.71, 0.41), (0.02, 0.008, 0.014), "#FFFFFF", kopf, seg=8)
    augen = [_auge(kopf, sx, p) + (sx,) for sx in (-1, 1)]
    lidlinie = [schlauch(lidstrich(lidmass(p)), 0.013, "#2A1F1B", g, seg=8) for g, *_ in augen] if name in LIDLINIE else []
    for o in lidlinie:
        o.hide_render = True
    brauen, tiefe = [], BRAUE_DICK if "buschbrauen" in ex else BRAUE_DUENN
    for sx in (-1, 1):
        br = leer((sx * 0.26, tiefe[0], 0.87), kopf)
        if "buschbrauen" in ex:   # weiss und dick
            for dx, dz, r in ((-0.09, -0.01, 0.055), (0.0, 0.012, 0.075), (0.09, -0.01, 0.055)):
                kugel((dx, 0, dz), (r * 1.3, r * 0.9, r), "#FFFFFF", br, seg=14)
        else:
            farbe_br = p.get("braue") or (p["ohr"] if p["ohr"] != f else "#4A3A4E" if name != "teacher" else "#9A8478")
            kugel((0, 0, 0), (0.13 / math.cos(BRAUE_GIER), 0.045, 0.036), farbe_br, br)
        brauen.append((br, sx))
    lach = {}
    for wert in MUNDWERTE:
        ps = mund_punkte(form, wert)
        lach[wert] = [schlauch(ps, 0.015, "#4A2420", kopf)]
    zo = SCHNAUZE[form][3]
    offen = leer((0, schnauze_y(form, 0.0, zo) + 0.02, zo), kopf, rot=(0.6, 0, 0))   # an die Schnauze geneigt
    kugel((0, 0, 0), (1.0, 1.0, 1.0), "#5A1E28", offen, seg=16)
    kugel((0, -0.45, -0.4), (0.7, 0.62, 0.45), "#F2808C", offen, seg=12)
    lachen = leer((0, offen.location[1] - 0.012, zo + 0.035), kopf, rot=(0.6, 0, 0))
    lachkugel((0, 0, 0), (1.0, 1.0, 1.0), "#5A1E28", lach_form, lachen)
    kugel((0, -0.45, -0.4), (0.7, 0.62, 0.45), "#F2808C", lachen, seg=12)
    zunge = None
    if "zunge" in ex:
        zunge = kugel((0.07, schnauze_y(form, 0.07, 0.15) - 0.005, 0.13), (0.055, 0.032, 0.085), "#F2808C", kopf, rot=(0.5, 0, 0), seg=12)
    ohren = _ohren(kopf, p)
    # Kleidung und Zubehoer
    halstuch, linie = [], []
    if "halstuch" in ex:
        # fuer ohne_tuch im Spiegel und fuers Halsband: Hals mit duenner kahler Linie statt Halstuch
        linie = [kegel((0, -0.01, 1.07), 0.27, 0.2, f, 0.27, koerper, seg=32),
                 bogen((0, -0.01, 1.07), 0.276, 0.012, 0, 360, "#FFE6CC", koerper, (math.pi / 2, 0, 0))]
        halstuch = [bogen((0, -0.01, 1.07), 0.31, 0.075, 0, 360, "#E0303A", koerper, (math.pi / 2, 0, 0)),
                    flaeche([(-0.27, -0.33, 1.09), (0.27, -0.33, 1.09), (0.0, -0.45, 0.72)], [(0, 1, 2)], "#E0303A", koerper, dicke=0.03),
                    kugel((0.19, -0.33, 1.06), (0.085, 0.075, 0.075), "#C2222E", koerper, seg=12)]
    if "schleife" in ex:
        for sx in (-1, 1):
            kegel((0.33 + sx * 0.09, -0.14, 1.07), 0.09, 0.17, "#D9506A", 0.02, kopf, (0, -sx * math.pi / 2, 0), 12)
        kugel((0.33, -0.17, 1.07), (0.05, 0.05, 0.05), "#B5304A", kopf, seg=10)
    if "schnurr" in ex:
        for sx in (-1, 1):
            for dz in (-0.04, 0.03):
                strang((sx * 0.22, -0.6, 0.3 + dz), (sx * 0.66, -0.5, 0.3 + dz * 2.6), 0.007, "#FFFFFF", kopf)
    if "kappe" in ex:
        c = leer((0.08, 0, 1.0), kopf, rot=(0, 0.22, 0.35))
        halbkugel((0, 0, 0), (0.36, 0.34, 0.27), "#3C7FD0", c)
        kasten((0, -0.38, 0.02), (0.34, 0.26, 0.045), "#2F63A8", 0.02, c)
        kugel((0, 0, 0.27), (0.055, 0.055, 0.045), "#F2C14E", c, seg=10)
    if "blume" in ex:
        for a in range(5):
            kugel((0.38 + 0.085 * math.cos(a * 1.257), -0.13, 1.05 + 0.085 * math.sin(a * 1.257)), (0.065, 0.04, 0.065), "#F59AC0", kopf, seg=10)
        kugel((0.38, -0.17, 1.05), (0.045, 0.035, 0.045), "#F2D244", kopf, seg=10)
    if "zylinder" in ex:
        kegel((0, 0.03, 1.05), 0.42, 0.05, "#22202E", eltern=kopf, seg=32)
        kegel((0, 0.03, 1.3), 0.27, 0.48, "#22202E", 0.29, kopf, seg=32)
        kegel((0, 0.03, 1.14), 0.285, 0.1, "#D9363E", eltern=kopf, seg=32)
    if "bart" in ex:
        for sx in (-1, 1):
            kugel((sx * 0.17, -0.63, 0.26), (0.2, 0.07, 0.08), "#F4F1EC", kopf, rot=(0, sx * 0.35, 0))
    if "schaerpe" in ex:
        strang((-0.33, -0.36, 0.98), (0.3, -0.41, 0.42), 0.055, "#D9363E", koerper)
        kugel((0.02, -0.45, 0.68), (0.11, 0.05, 0.11), "#F2C14E", koerper, rau=0.3)
    if "brille" in ex:
        for sx in (-1, 1):
            bogen((sx * 0.255, -0.62, 0.6), 0.2, 0.018, 0, 360, "#2E2A3E", kopf)
        strang((-0.06, -0.62, 0.62), (0.06, -0.62, 0.62), 0.015, "#2E2A3E", kopf)
    if "kragen" in ex:
        for sx in (-1, 1):
            flaeche([(0, -0.34, 1.04), (sx * 0.27, -0.31, 1.08), (sx * 0.13, -0.38, 0.85)], [(0, 1, 2)], "#FFFFFF", koerper, dicke=0.03)
    if "haube" in ex:
        kegel((0, 0, 1.11), 0.3, 0.24, "#FFFFFF", 0.33, kopf)
        kegel((0, 0, 1.03), 0.31, 0.07, "#D9506A", eltern=kopf)
    if "fleck" in ex:
        kugel((-0.25, -0.34, 0.66), (0.27, 0.22, 0.29), "#C77B3E", kopf)
    for farbe_b, key in (("#3C7FD0", "band_blau"), ("#F2C14E", "band_gelb")):
        if key in ex:
            bogen((0, -0.01, 1.06), 0.3, 0.06, 0, 360, farbe_b, koerper, (math.pi / 2, 0, 0))
            kugel((0, -0.37, 1.0), (0.07, 0.05, 0.07), "#FFF2DC", koerper, seg=10)
    if "tuch" in ex:   # gestricktes Schultertuch: Umhang, Rippen, Zipfel vorn, Fransen
        tuch, rippe = "#6F668C", "#837AA0"
        kugel((0, 0.0, 0.95), (0.45, 0.39, 0.17), tuch, koerper)
        for z, r in ((0.93, 0.425), (1.01, 0.375)):
            bogen((0, 0.0, z), r, 0.022, 0, 360, rippe, koerper, (math.pi / 2, 0, 0))
        flaeche([(-0.32, -0.34, 0.95), (0.32, -0.34, 0.95), (0.0, -0.43, 0.62)], [(0, 1, 2)], tuch, koerper, dicke=0.03)
        for k in range(-3, 4):
            kugel((0.09 * k, -0.43 + 0.012 * k * k, 0.64 + 0.095 * abs(k)), (0.032, 0.03, 0.045), rippe, koerper, seg=8)
    if "dutt" in ex:
        kugel((0, 0.08, 1.1), (0.19, 0.17, 0.14), p.get("braue", p["ohr"]), kopf)
        bogen((0, 0.08, 1.05), 0.15, 0.025, 0, 360, "#9A97A0", kopf, (math.pi / 2, 0, 0))
    if "nickelbrille" in ex:
        for sx in (-1, 1):
            bogen((sx * 0.255, -0.62, 0.59), 0.19, 0.024, 0, 360, BRILLE_ALT, kopf)
        strang((-0.07, -0.62, 0.62), (0.07, -0.62, 0.62), 0.02, BRILLE_ALT, kopf)
    if "kurzbart" in ex:   # unter dem Mund, damit man ihn sprechen sieht
        kugel((0, -0.43, 0.02), (0.25, 0.15, 0.085), "#FFFFFF", kopf)
        for sx in (-1, 1):
            kugel((sx * 0.24, -0.42, 0.08), (0.14, 0.11, 0.09), "#FFFFFF", kopf, rot=(0, sx * -0.5, 0), seg=14)
    if "schlafmuetze" in ex:   # Streifen als Kegelstuecke entlang MUETZE: der Zipfel haengt seitlich herunter, Bommel am Ende
        m = leer((0, 0.02, 0.97), kopf, rot=(-0.25, 0.0, 0))   # vorn hoeher: Brauen bleiben frei
        for k, ((x0, z0, r0), (x1, z1, r1)) in enumerate(zip(MUETZE, MUETZE[1:])):
            farbe_m = "#FFFFFF" if k % 2 else "#4C6FB0"
            kegel(((x0 + x1) / 2, 0, (z0 + z1) / 2), r0, math.hypot(x1 - x0, z1 - z0), farbe_m, r1, m, (0, math.atan2(x1 - x0, z1 - z0), 0), seg=32)
            if k:   # Gelenk fuellen, sonst klafft der Knick
                kugel((x0, 0, z0), (r0 * 0.97,) * 3, farbe_m, m, seg=16)
        kugel((BOMMEL[0], 0, BOMMEL[1]), (BOMMEL[2],) * 3, "#FFFFFF", m, seg=14)
    return dict(wurzel=w, gr=p["gr"], name=name, p=p, koerper=koerper, kopf=kopf, kopf_z=kopf_z, kopf_y=kopf_y, beine=beine, arme=arme, ohren=ohren,
                schwanz=schwanz, augen=augen, lidlinie=lidlinie, brauen=brauen, braue_tiefe=tiefe, mund=(lach, offen), lachen=lachen, zunge=zunge, halstuch=halstuch, linie=linie,
                pfoten=pfoten)


def lidschlag(lt, dauer):
    """Gewollter Lidschlag einer Szene (Feld `blinzelt`): 0,4 s lang, bei zwei Dritteln, immer ganz in der Szene, 0 = offen, 1 = zu."""
    lang = min(0.4, 0.5 * dauer)
    x = (lt - (0.68 * dauer - lang / 2)) / lang
    return min(1.0, 1.6 * math.sin(math.pi * x)) if 0.0 < x < 1.0 else 0.0


def klecks(f):
    """Weisser Sahneklecks auf der Nase (Feld `sahne`): haengt am Kopf, anfangs verborgen. Der Fremde hat kein Gesicht."""
    if not f["augen"]:
        return []
    y, z = f.get("klecks_ort") or ((-0.665, 0.445) if f["p"]["ohren"] == "schwein" else (-0.69, 0.44))
    teile = [kugel((0.012, y, z), (0.062, 0.045, 0.04), "#FFFDF4", f["kopf"], rau=0.6, seg=16),
             kugel((0.022, y - 0.005, z + 0.04), (0.028, 0.024, 0.03), "#FFFDF4", f["kopf"], rau=0.6, seg=12)]
    for o in teile:
        o.hide_render = True
    return teile


def lidstrich(mass, n=16):
    """Punkte der dunklen Linie auf einem geschlossenen Auge: ein nach unten haengender Bogen knapp ueber der Lidflaeche (Halbachsen `mass`)."""
    out = []
    for i in range(n + 1):
        x = -0.8 + 1.6 * i / n
        z = -0.42 + 0.34 * (x / 0.8) ** 2
        out.append((x * mass[0], -1.01 * mass[1] * math.sqrt(1.0 - x * x - z * z), z * mass[2]))
    return out


def schlafstriche(f):
    """Lidstriche beider Augen (Feld `schlaeft`), anfangs verborgen: ohne sie wirkt ein geschlossenes Auge wie eine glatte Kuppel."""
    if f.get("block"):   # das flache Lid hat schon einen Strich
        return []
    teile = [schlauch(lidstrich(lidmass(f["p"])), 0.013, "#2A1F1B", g, seg=8) for g, *_ in f["augen"]]
    for o in teile:
        o.hide_render = True
    return teile


LIDLINIE = ("teacher",)   # hinter der Brille wirkt das geschlossene Auge sonst wie eine leere weisse Kugel
SCHLAF_NICK, SCHLAF_SEITE = 0.3, 0.2   # Kopf gesenkt und zur Seite (Radiant)
SCHLAF_TEMPO, SCHLAF_ATEM = 1.5, 0.03   # ein Atemzug gut 4 s; so weit hebt sich der Koerper
BLICK_HOCH_BLOCK = -0.62   # flaches Wuerfelgesicht: mit dem Winkel der runden Figuren kaum zu sehen
BLICK_HOCH, KOPF_MITTE = -0.42, 0.52   # Gegenstueck zu look_down; Hoehe der Kopfmitte ueber dem Halsgelenk


def bewege(f, t, ausdruck, aktion, spricht, pegel, nr=0, starr=False, blinzelt=True, ruhe=1.0, lidschlag=None, schlaf=False):
    """Ein Bild Animation: Blinzeln, Mimik, Mund nach Tonkurve, Kopf, Beine, Arme, Ohren und Schwanz.
    starr: Haltung eingefroren (feste Zeit), nur die Lider duerfen sich mit `blinzelt` noch bewegen.
    lidschlag: Anteil 0-1 eines gewollten Lidschlags dieser Szene; ersetzt den Takt.
    ruhe: Faktor auf die Ruhebewegung (Atmen, Gewicht, Arme, Kopf, Ohren); 1 = wie immer.
    schlaf: Augen und Mund zu, Kopf gesenkt, ruhig bis auf den Atem; gewinnt gegen alle Angaben ausser walk und turn_away."""
    if schlaf:
        aktion = aktion if aktion in ("walk", "turn_away") else "idle"
        ausdruck, spricht, starr, ruhe, lidschlag = "neutral", False, False, 0.0, 1.0
    t_lid = t
    if starr:
        t, ruhe = 0.7, 1.0
    lid, neigung, hoch, mund, offen, auge_gr, ohr_haengt = MIMIK.get(ausdruck, MIMIK["neutral"])
    ph = t * 1.3 + nr * 1.9
    laeuft = aktion == "walk"
    gang = f["p"].get("gang", 1.0)   # kleiner als 1: langsamere Schritte
    schritt = math.sin(t * 8.0 * gang + nr)
    f["koerper"].location.z = (0.07 * abs(schritt)) if laeuft else 0.0
    f["koerper"].location.x = f["koerper"].location.y = 0.0
    f["koerper"].rotation_euler = (0.0, 0.05 * schritt if laeuft else 0.012 * ruhe * math.sin(ph), 0.0)
    f["koerper"].scale = (1.0, 1.0, 1.0 + 0.014 * ruhe * math.sin(t * 2.1 + nr))
    atem = math.sin(t * SCHLAF_TEMPO + nr) if schlaf else 0.0
    if schlaf:
        f["koerper"].scale = (1.0 + 0.6 * SCHLAF_ATEM * atem,) * 2 + (1.0 + SCHLAF_ATEM * atem,)
    for i, b in enumerate(f["beine"]):
        b.scale = (1.0, 1.0, 1.0)
        b.rotation_euler = (-1.45 if f.get("sitzt") else (0.75 if i else -0.75) * schritt if laeuft else 0.0, 0, 0)
    for a, sx in f["arme"]:
        rx, ry = 0.05 * ruhe * math.sin(ph * 1.4 + sx), sx * -0.03 * ruhe * math.sin(ph)
        if laeuft:
            rx = 0.6 * schritt * sx
        if (aktion == "hold" or f.get("laterne")) and sx > 0:
            rx, ry = -1.35, 0.25
        elif (aktion == "talk" or spricht) and sx > 0:
            rx, ry = -0.55 - 0.3 * math.sin(t * 3.1), -0.35
        elif ausdruck == "happy":
            ry = -sx * (0.45 + 0.1 * math.sin(t * 5))
        elif ausdruck == "scared":
            rx, ry = -0.9 + 0.04 * math.sin(t * 22), sx * 0.3
        a.rotation_euler, a.scale = (rx, ry, 0), (1.0, 1.0, 1.0)
    bett = f.get("bett")
    if bett:   # die Beine waeren vor Decke und Matratze zu sehen: im Bett ganz weg
        for b in f["beine"]:
            b.rotation_euler, b.scale = (0.0, 0.0, 0.0), (0.001,) * 3
    gier = {"look_left": -0.75, "look_right": 0.75}.get(aktion, 0.0)
    nick = {"look_down": 0.42, "look_up": BLICK_HOCH_BLOCK if f.get("block") else BLICK_HOCH}.get(aktion, 0.0) + (0.1 if ausdruck == "sad" else 0.0)
    nick = min(nick, f.get("nick_max", 1.0))
    if f.get("spiegel"):
        gier, nick = 0.0, -0.1
    weich = min(1.0, max(0.0, 1.0 if starr else f.get("lt", 1.0) / 0.5))
    weich = weich * weich * (3 - 2 * weich)
    f["kopf"].rotation_euler = (nick * weich + 0.03 * ruhe * math.sin(ph * 0.9) + (0.05 * pegel * math.sin(t * 9) if spricht else 0.0),
                                0.06 * ruhe * math.sin(ph * 0.7) + (0.08 if ausdruck == "suspicious" else 0.0),
                                gier * weich + 0.06 * ruhe * math.sin(ph * 0.6 + 1))
    f["kopf"].location.z = f["kopf_z"] + 0.012 * ruhe * math.sin(ph * 2)
    f["kopf"].location.y = f.get("kopf_y", 0.0)
    if aktion == "look_up" and not f.get("spiegel"):   # um die Kopfmitte drehen: um den Hals taucht der Hinterkopf in Koerper und Halstuch
        kipp = nick * weich
        f["kopf"].location.y += KOPF_MITTE * math.sin(kipp)
        f["kopf"].location.z += KOPF_MITTE * (1.0 - math.cos(kipp))
    if schlaf:   # vom ersten Bild an gesenkt; in der Aufsicht (nick_max) weniger tief, sonst sind die Augen weg
        f["kopf"].rotation_euler = (min(SCHLAF_NICK, f.get("nick_max", 1.0)) + 0.015 * atem, SCHLAF_SEITE, 0.0)
    if bett:   # der Kopf richtet sich gegen die Kipplage auf, damit das Gesicht zur Kamera zeigt
        nick_x, seite, dreh = f["kopf"].rotation_euler
        f["kopf"].rotation_euler = (bett["nick"] + (0.015 * atem if schlaf else nick_x), seite, dreh)
    p = (t_lid + nr * 1.13 + 0.6) % 3.4
    blinz = math.sin((p - 3.2) / 0.18 * math.pi) if 3.2 <= p <= 3.38 and blinzelt else 0.0
    if lidschlag is not None:
        blinz = lidschlag
    for o in f.get("lidlinie", ()):   # nur bei (fast) geschlossenem Lid; schlafend zeigen die Lidstriche dasselbe
        o.hide_render = blinz < 0.85 or bool(schlaf and f.get("striche"))
    basis = f["p"].get("lid")
    for g, l, glanz, sx in f["augen"]:
        if basis is None:
            winkel = lid
        else:   # Emma: Lider halb zu, nur bei Angst offen
            winkel = -45.0 if ausdruck == "scared" else max(6.0, min(18.0, lid + basis))
        winkel += (88 - winkel) * blinz
        l.rotation_euler = (math.radians(winkel), sx * LIDKIPP.get(ausdruck, 0.0), 0)
        g.scale = (auge_gr, auge_gr, auge_gr)
        for o, punkt in glanz:
            o.hide_render = verdeckt(punkt, winkel, sx * LIDKIPP.get(ausdruck, 0.0))
    for br, sx in f["brauen"]:
        extra = 0.07 if ausdruck == "suspicious" and sx > 0 else 0.0
        br.location.z = 0.87 + hoch + extra + (0.015 * pegel if spricht else 0.0)
        y, steigt, faellt = f.get("braue_tiefe", BRAUE_DUENN)
        br.location.y = y + (steigt if hoch + extra > 0 else faellt) * (hoch + extra)
        br.rotation_euler = (0, -sx * neigung, sx * BRAUE_GIER)   # negativ = Brauen innen hoch
    if f["mund"]:
        lach, auf = f["mund"]
        o = offen * 0.7
        if spricht:
            o = min(1.0, max(0.0, pegel * 1.5)) * (0.75 + 0.25 * abs(math.sin(t * 13)))
        auf.scale, f["lachen"].scale, linie = mund_masse(ausdruck, o)
        for wert, teile in lach.items():
            for o_ in teile:
                o_.hide_render = wert != mund or not linie
    if f.get("zunge"):
        f["zunge"].hide_render = schlaf or ausdruck == "sad"
    kahl = bool(f.get("band") or f.get("spiegel") and f.get("ohne_tuch"))
    for o_ in f.get("halstuch") or []:
        o_.hide_render = kahl
    for o_ in f.get("linie") or []:
        o_.hide_render = not kahl
    for o_ in f.get("pfoten") or []:
        o_.scale = PFOTE
    for o, sitz, sx in f["ohren"]:
        schwung = 0.05 * ruhe * math.sin(ph * 1.7 - 0.8) + (0.22 * math.sin(t * 16.0 + nr - 1.2) if laeuft else 0.0)
        o.rotation_euler = (sitz[0] + (0.14 * math.sin(t * 8 + nr - 1.0) if laeuft else 0.0), sitz[1] - sx * schwung + sx * ohr_haengt, sitz[2])
    if f.get("ohren_hoch") and f["p"]["ohren"] in ("schlapp", "lang"):   # hinter dem Sofa: ein Haengeohr aufgestellt, sonst sieht man keins
        for o, sitz, sx in f["ohren"][:1]:
            o.rotation_euler = (sitz[0], sitz[1] - sx * 2.09, sitz[2])
    if f["schwanz"]:
        tempo, weite = {"happy": (11.0, 0.55), "sad": (1.5, 0.08), "scared": (18.0, 0.07), "suspicious": (2.5, 0.15)}.get(ausdruck, (4.0, 0.25))
        f["schwanz"].rotation_euler = (-0.7 if ausdruck in ("sad", "scared") else 0.0, 0, 0.0 if schlaf else weite * math.sin(t * tempo + nr))
        f["schwanz"].scale = (0.001,) * 3 if bett else (1.0, 1.0, 1.0)   # im Bett steckte er in Matratze oder Kopfteil
    if f.get("tat"):
        _handeln(f, f["tat"])
    if f.get("block"):   # Blockfiguren: flache Lider, Brauen und Mund (stadt_block.py)
        f["block"](f, ausdruck)


# ---------- Handlungen: alles folgt allein aus dem Fortschritt 0-1, nie aus dem Bild davor ----------
STOESSE, STOSS, BEUGE = 3, 0.3, 0.08   # Hustenstoesse; Ruck des Oberkoerpers und Grundbeugung in Radiant
BAND_Z, BAND_OBEN, BAND_WEIT = 1.0, 1.98, 2.35   # Halsband am Hals (die kahle Linie liegt bei 1,07), ueber dem Kopf, Weite beim Ueberziehen


def weich(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def husten(p):
    """(Stoss 0-1, Haltung 0-1): schnell nach vorn, langsamer zurueck."""
    if not 0.0 < p < 1.0:
        return 0.0, 0.0
    u = p * STOESSE % 1.0
    return weich(u / 0.3) if u < 0.3 else 1.0 - weich((u - 0.3) / 0.7), weich(p / 0.08) * (1.0 - weich((p - 0.9) / 0.1))


def fall(p):
    """Sinken: beschleunigt, landet bei 60 % und federt einmal nach."""
    p = min(1.0, max(0.0, p))
    return (p / 0.6) ** 1.7 if p < 0.6 else 1.0 + 0.07 * math.sin((p - 0.6) / 0.4 * math.pi)


def halsband_lage(p):
    """(Hoehe, Weite) des Halsbands: weit ueber den Kopf bis zum Hals, erst dort wird es eng."""
    return BAND_OBEN + (BAND_Z - BAND_OBEN) * weich(p / 0.75), BAND_WEIT + (1.0 - BAND_WEIT) * weich((p - 0.6) / 0.3)


def _dreh_x(p, w):
    return p[0], p[1] * math.cos(w) - p[2] * math.sin(w), p[1] * math.sin(w) + p[2] * math.cos(w)


def _greife(f, seite, ziel, anteil=1.0):
    """Pfote (seite -1/1) auf `ziel` im Koerpersystem; der Arm wird dafuer laenger, die Pfote bleibt rund. anteil: von der Ruhelage aus."""
    k = next(i for i, (_, sx) in enumerate(f["arme"]) if sx == seite)
    a, sx = f["arme"][k]
    if anteil <= 0:
        return
    rx, ry, _ = a.rotation_euler
    x, y, z = _dreh_x((sx * 0.11, -0.02, -0.43), rx)
    ruhe = (x * math.cos(ry) + z * math.sin(ry), y, -x * math.sin(ry) + z * math.cos(ry))
    d = [r + (g - o - r) * anteil for r, g, o in zip(ruhe, ziel, tuple(a.location))]
    lang = math.sqrt(sum(c * c for c in d))
    streck = max(0.35, math.sqrt(max(0.0, lang * lang - 0.0125)) / 0.43)
    r = math.hypot(0.02, 0.43 * streck)
    rx = math.atan2(-0.02, -0.43 * streck) + math.acos(max(-1.0, min(1.0, d[2] / r)))
    _, y1, _ = _dreh_x((sx * 0.11, -0.02, -0.43 * streck), rx)
    a.rotation_euler, a.scale = (rx, 0.0, math.atan2(d[1], d[0]) - math.atan2(y1, sx * 0.11)), (1.0, 1.0, streck)
    if f.get("pfoten"):
        f["pfoten"][k].scale = (PFOTE[0], PFOTE[1], PFOTE[2] / streck)


# ---------- Klatschen ----------
KLATSCH_S, KLATSCH_VERSATZ = 0.26, 0.12   # Sekunden je Schlag, groesster Versatz im Takt
HEBEN = 0.15                              # so lange vor t0 gehen die Pfoten schon hoch und auseinander
KLATSCH_WEIT, KLATSCH_Z, KLATSCH_PFOTE = 0.56, 0.98, 1.35   # offene Pfoten neben der Mitte, Hoehe knapp unter dem Kinn, Groesse


def klatsch_offen(dt, nr):
    """0 = Pfoten treffen sich, 1 = weit offen; jede Figur (nr) mit eigenem Einsatz und Takt."""
    u = (dt - KLATSCH_VERSATZ * (nr * 0.618 % 1.0)) / (KLATSCH_S + 0.01 * (nr % 3 - 1))
    return 1.0 if u <= 0 else max(0.0, (0.5 + 0.5 * math.cos(math.tau * u) - 0.15) / 0.85)


def _klatsche(f, dt, nr, anteil, haelt):
    offen, dick, r = klatsch_offen(dt, nr), f["p"].get("dick", 1.0), PFOTE[0] * KLATSCH_PFOTE
    f["koerper"].location.z += 0.05 * (1.0 - offen) * anteil
    for k, (_, sx) in enumerate(f["arme"]):
        if sx < 0 or not (haelt or f.get("laterne")):   # die rechte Pfote mit Laterne oder Requisit bleibt, wo sie ist
            _greife(f, sx, (sx * (r + KLATSCH_WEIT * offen), -0.34 * dick - 0.34 + 0.16 * offen, KLATSCH_Z + 0.06 * offen), anteil)
            if f.get("pfoten"):
                f["pfoten"][k].scale = tuple(c * (1.0 + (KLATSCH_PFOTE - 1.0) * anteil) for c in f["pfoten"][k].scale)


# ---------- Tragen: einer liegt auf einer Trage, zwei Helfer halten sie ueber dem Kopf ----------
FUSS = (((-0.07, -0.32), (0.175, 0.23, 0.11)), ((-0.235, -0.33), (0.11, 0.08, 0.075)))   # Fuss und Zehen am Bein ((y, z), Halbachsen), wie in baue_figur


def _drehung(rx, ry):
    cx, sx, cy, sy = math.cos(rx), math.sin(rx), math.cos(ry), math.sin(ry)
    return ((cy, sy * sx, sy * cx), (0.0, cx, -sx), (-sy, cy * sx, cy * cx))


def _mal(m, p):
    return tuple(sum(a * b for a, b in zip(z, p)) for z in m)


# Trage in Massen des Getragenen, x laengs (Kopf rechts), z = Mitte der Stangen
HELFER_X, GRIFF = 0.86, 0.8                # Helfer neben der Mitte; Pfoten neben der Mitte des Helfers (in seinen Massen)
TRAG_LUFT, RUCK = 0.12, 0.09               # Meter zwischen Kopf und Stangen; so weit staucht sich der rechte Helfer beim Wort
LIEGT_X, LIEGT_Z, LIEGT_ROLLT, LIEGT_KIPPT = -0.55, 0.53, 0.7, 0.24   # Bauchmitte auf der Trage; Drehung zur Kamera; Kopf hoeher als Fuesse


def _mm(a, b):
    return tuple(tuple(sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)) for i in range(3))


def _euler(m):
    return math.atan2(m[2][1], m[2][2]), -math.asin(max(-1.0, min(1.0, m[2][0]))), math.atan2(m[1][0], m[0][0])


def trag_ruck(dt):
    """Ruck beim Wort (0-1): der rechte Helfer sackt kurz ein und stemmt wieder hoch."""
    return weich(dt / 0.14) * (1.0 - weich((dt - 0.2) / 0.4))


def trage_lage(wer, helfer, t, ruck):
    """(Hoehe der Stangenmitte in Metern, Drehung) der Trage: schwankt im Schritt, kippt beim Ruck zum rechten Helfer."""
    g, gross = STECKBRIEF[wer]["gr"], max(STECKBRIEF[h]["gr"] for h in helfer)
    grund = 2.14 * gross + TRAG_LUFT + STANGE_R * g
    links = grund + 0.02 * math.sin(t * 7.0)
    rechts = grund + 0.02 * math.sin(t * 7.0 + 2.0) - 2.14 * gross * RUCK * ruck
    return (links + rechts) / 2, _drehung(0.0, math.atan((links - rechts) / (2 * HELFER_X * g)))


def auf_trage(lage, g, p):
    """Punkt der Trage (Masse des Getragenen) -> Meter im System der Gruppe."""
    x, y, z = _mal(lage[1], [g * c for c in p])
    return x, y, z + lage[0]


def liegen(lage, g):
    """Haltung des Koerpers auf der Trage: auf dem Ruecken, etwas zur Kamera gedreht."""
    c, s, cr, sr = math.cos(LIEGT_KIPPT), math.sin(LIEGT_KIPPT), math.cos(LIEGT_ROLLT), math.sin(LIEGT_ROLLT)
    laengs, vorn = (c, 0.0, s), (-s * cr, -sr, c * cr)
    y = tuple(-v for v in vorn)
    x = (y[1] * laengs[2] - y[2] * laengs[1], y[2] * laengs[0] - y[0] * laengs[2], y[0] * laengs[1] - y[1] * laengs[0])
    m = _mm(lage[1], tuple(zip(x, y, laengs)))
    mitte = auf_trage(lage, g, (LIEGT_X, 0.0, LIEGT_Z))
    return {"ort": tuple(a / g - b for a, b in zip(mitte, _mal(m, (0.0, 0.0, 0.7)))), "matrix": m, "dreh": _euler(m), "skala": (1.0, 1.0, 1.0)}


def helfer_haltung(name, seite, t, ruck):
    """Koerper und Beine eines Helfers: kleine Schritte; die Hoehe folgt aus dem tiefsten Fuss, der steht auf dem Boden."""
    k, stauch, tief = _drehung(0.0, 0.03 * math.sin(t * 7.0 + seite)), 1.0 - RUCK * ruck * (seite > 0), []
    schritt = 0.45 * math.sin(t * 7.0 + (seite > 0))
    for q in (-1, 1):
        r = _drehung(q * schritt, 0.0)

        def z(p):
            x, y, h = _mal(r, p)
            return _mal(k, (x, y, h * stauch))[2]
        huefte = _mal(k, (q * 0.19 * STECKBRIEF[name].get("dick", 1.0), 0.0, 0.42 * stauch))[2]
        tief += [huefte + z((0.0, fy, fz)) - math.sqrt(z((a, 0, 0)) ** 2 + z((0, b, 0)) ** 2 + z((0, 0, c)) ** 2) for (fy, fz), (a, b, c) in FUSS]
    return {"ort": (0.0, 0.0, -min(tief)), "matrix": k, "dreh": _euler(k), "skala": (1.0, 1.0, stauch), "schritt": schritt}


def _im_koerper(h, p):
    m, d = h["matrix"], [a - b for a, b in zip(p, h["ort"])]
    return tuple(sum(m[i][j] * d[i] for i in range(3)) / h["skala"][j] for j in range(3))


def _trage(f, tat, t):
    """tat: haltung, seite (0 = liegt), ruck; greift = Ziele der Pfoten im System der Figur (nur Helfer)."""
    h, kopf, ruck = tat["haltung"], f["kopf"], tat["ruck"]
    ko = f["koerper"]
    ko.location, ko.rotation_euler, ko.scale = h["ort"], h["dreh"], h["skala"]
    if tat["seite"]:
        for q, b in zip((-1, 1), f["beine"]):
            b.rotation_euler = (q * h["schritt"], 0.0, 0.0)
        for q, ziel in tat["greift"]:
            _greife(f, q, _im_koerper(h, ziel))
        kopf.rotation_euler, kopf.location.z = (0.04 * ruck, 0.0, 0.05 * math.sin(t * 3.5)), f["kopf_z"]
        if f["p"]["ohren"] not in ("schlapp", "lang"):   # Ohren angelegt, sonst stossen sie an die Trage
            for o, sitz, _ in f["ohren"]:
                o.rotation_euler = (sitz[0] - 1.7, sitz[1], sitz[2])
        return
    for q, b in zip((-1, 1), f["beine"]):   # schlaff
        b.rotation_euler = (0.12 + 0.05 * math.sin(t * 7.0 + q), 0.0, 0.0)
    for a, sx in f["arme"]:   # haengen seitlich ueber die Trage nach unten
        x, y, z = (o + c for o, c in zip(h["ort"], _mal(h["matrix"], tuple(a.location))))
        _greife(f, sx, _im_koerper(h, (x + 0.05 * math.sin(t * 7.0 - 0.8), y - sx * 0.27, z - 0.42)))
    kopf.rotation_euler = (0.06 + 0.1 * ruck, 0.0, 0.65 + 0.03 * math.sin(t * 7.0))
    kopf.location.z = f["kopf_z"]


def _handeln(f, tat):
    """Handlung ueber die Grundhaltung legen. tat: husten, sinken, anlegen (Fortschritt), nach (Sekunden danach), pfote (Ziel), blick,
    klatschen (Sekunden, Nummer, Anteil, haelt etwas), tragen (Haltung, Seite, Ruck, Ziele der Pfoten; Zeit)."""
    if tat.get("klatschen"):
        _klatsche(f, *tat["klatschen"])
    if tat.get("tragen"):
        _trage(f, *tat["tragen"])
    stoss, halt = husten(tat.get("husten", 0.0))
    s = fall(tat.get("sinken", 0.0))
    kipp = BEUGE * halt + STOSS * stoss * halt - 0.14 * s
    ko, kopf = f["koerper"], f["kopf"]
    nick = kopf.rotation_euler[0] + 0.1 * halt + 0.24 * stoss * halt + 0.16 * s + tat.get("blick", 0.0)
    if "husten" in tat or "sinken" in tat:
        ko.rotation_euler = (kipp, ko.rotation_euler[1] - 0.1 * s, 0.0)   # sackt zur Seite
        ko.location.y = 0.42 * math.sin(kipp)   # um die Huefte kippen, die Fuesse bleiben stehen
        ko.location.z += 0.42 * (1 - math.cos(kipp)) - 0.12 * math.sin(math.pi * min(1.0, s))
        ko.scale = (1.0 + 0.04 * s, 1.0 + 0.04 * s, 1.0 - 0.05 * stoss * halt - 0.07 * s)
        for b in f["beine"]:
            b.rotation_euler = (-1.45 * min(1.0, s) - kipp, 0, 0)
        for a, sx in f["arme"]:
            rx, ry, _ = a.rotation_euler
            a.rotation_euler = (rx - 0.5 * math.sin(math.pi * min(1.0, s)), ry - sx * 0.7 * math.sin(math.pi * min(1.0, s)), 0)
    if "anlegen" in tat:
        p, frei = tat["anlegen"], 1.0 - weich(tat.get("nach", 0.0) / 0.35)
        nick += 0.22 * math.sin(math.pi * min(1.0, p / 0.75)) - 0.16 * (1.0 - frei)   # Kopf taucht hinein, danach Kinn hoch: Hals frei
        z, weite = halsband_lage(p)
        for sx in (-1, 1):
            _greife(f, sx, (sx * 0.3 * weite, -0.24 * weite, z), frei)
    if halt > 0:
        x, y, z = _dreh_x((-0.04, -0.77, 0.27), nick)
        _greife(f, -1, (x, y + f.get("kopf_y", 0.0), z + f.get("kopf_z", 1.06)), halt)
    if tat.get("pfote"):
        _greife(f, 1, tat["pfote"])
    kopf.rotation_euler = (nick, kopf.rotation_euler[1] - 0.22 * s, kopf.rotation_euler[2])
    zu = max(halt, 0.55 * math.sin(math.pi * min(1.0, s)))   # beim Fallen kneift sie die Augen, danach sind sie offen
    if zu > 0:
        for _, lid, glanz, sx in f["augen"]:
            w, kipp_, _ = lid.rotation_euler
            w = math.degrees(w) + (88 - math.degrees(w)) * zu
            lid.rotation_euler = (math.radians(w), kipp_, 0)
            for o, punkt in glanz:
                o.hide_render = verdeckt(punkt, w, kipp_)
    if stoss * halt > 0.1 and f["mund"]:
        f["mund"][1].scale, f["lachen"].scale = (0.1, 0.04, 0.075 * stoss), (0.001, 0.001, 0.001)
