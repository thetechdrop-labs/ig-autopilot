"""Barkington: Blockfiguren (Szenenfeld stil "block"). Eigene Form: breiter Wuerfelkopf, kurzer verjuengter Rumpf, abgesetzte
Haende, klobige Schuhe, Gesicht aus flachen Platten. Liefert dasselbe Teile-Dict wie stadt_figuren.baue_figur; bewege ruft am Ende
`stelle` (flache Lider, Brauen, Mund). Alle Teile sind `quader` mit Fase."""
import math

import stadt_figuren as figuren
import stadt_sets

MENSCHEN = ("kid", "mother", "neighbour", "teen", "brother_a", "brother_b", "granddad", "shopkeeper", "town_mayor", "woman",
            "small_kid", "tutor", "man")
FIGUREN = (*MENSCHEN, "bruno", "emma", "max")
# nur Menschen: (Groesse, halbe Kopfbreite mit Haaren, hoechster Punkt) bei Groesse 1, wie GROESSE/HALB/OBEN in stadt.py.
# "shopkeeper" gibt es auch rund: die Kamera rechnet dort mit den Massen aus stadt.py, die Blockfassung passt hinein.
MASSE = {"kid": (1.0, 0.9, 2.36), "mother": (1.3, 0.76, 2.4), "neighbour": (1.36, 0.74, 2.15),
         "teen": (1.22, 0.8, 2.45), "brother_a": (1.12, 0.84, 2.42), "brother_b": (1.08, 0.84, 2.34), "granddad": (1.28, 0.76, 2.25),
         "shopkeeper": (1.3, 0.74, 2.45), "town_mayor": (1.35, 0.76, 2.65),
         "woman": (1.32, 0.76, 2.4), "small_kid": (0.75, 0.9, 2.45), "tutor": (1.3, 0.74, 2.5),
         "man": (1.36, 0.76, 2.4)}

KOPF = (1.14, 0.96, 0.98)   # Breite, Tiefe, Hoehe des Kopfwuerfels
KOPF_MITTE_Z = 0.52        # wie bei den runden Figuren: die Kamera rechnet damit
VORN = -KOPF[1] / 2        # Gesichtsflaeche
AUGE_B, AUGE_H = 0.29, 0.30
LID_B = AUGE_B + 0.006                # das Lid deckt nur die Augenflaeche
LID_Y, STRICH_Y = -0.024, -0.028      # alle Augenschichten liegen flach auf dem Gesicht
KOPF_GIER = 0.35                      # weiter dreht sich kein Blockkopf: mit dem Rumpf (stadt.BLOCK_GIER) bleiben beide Augen zu sehen
BRAUE_Y = VORN - 0.05
WEG = (0.001, 0.001, 0.001)

# Haut bzw. Fell, Iris, Groesse, Kopfmassstab, Kleidung, Hose, Schuhe; schwer = Lider liegen so weit auf den Augen
MENSCH = {
    "kid": dict(haut="#F2C29C", haar="#7A4526", iris="#3B7FB0", kopf=1.0, kleid="#E4572E", saum="#B23C1E", hose="#3E4C7A",
                schuh="#2F9C95", braue="#5A321C", schulter=0.35),
    "mother": dict(haut="#EDB894", haar="#5B2A20", iris="#4E7A3A", kopf=0.9, kleid="#2F8F88", saum="#226B66", hose="#5A4A6A",
                   schuh="#8A3B3B", braue="#3E1C14", schulter=0.36),
    "neighbour": dict(haut="#D6C0AA", haar="#B9B7B4", iris="#7C8A8E", kopf=0.9, kleid="#4A5138", saum="#30351F", hose="#2E2B30",
                      schuh="#1E1B1D", braue="#8E8C89", schulter=0.39, schwer=0.3, kopf_y=-0.06, gang=0.65),
    "teen": dict(haut="#EBB58E", haar="#D9A441", iris="#3E6E5A", kopf=0.9, kleid="#3D6FB6", saum="#2A4F86", hose="#26242B",
                 schuh="#D8352F", braue="#8A6320", schulter=0.36, grinsen=True),
    "brother_a": dict(haut="#F0BD96", haar="#C24E1E", iris="#4E7A3A", kopf=0.96, kleid="#3E9B57", saum="#FFF6E5", hose="#8A7A5A",
                      schuh="#E8E2D4", braue="#8E3812", schulter=0.35),
    "brother_b": dict(haut="#F0BD96", haar="#C24E1E", iris="#4E7A3A", kopf=0.96, kleid="#F2B134", saum="#3E5FA8", hose="#4A4F63",
                      schuh="#5A3A2A", braue="#8E3812", schulter=0.35),
    "granddad": dict(haut="#E9B794", haar="#F4F1EC", iris="#4A6FA0", kopf=0.9, kleid="#A4553A", saum="#7E3E29", hose="#6B5E4C",
                     schuh="#6E4428", braue="#F4F1EC", schulter=0.38, kopf_y=-0.03, gang=0.7),
    "shopkeeper": dict(haut="#B57A50", haar="#1F1714", iris="#3D2314", kopf=0.9, kleid="#F6EEDD", saum="#D8CCB2", hose="#3A3F55",
                       schuh="#2A2226", braue="#1F1714", schulter=0.37),
    "town_mayor": dict(haut="#E6AF8A", haar="#8C8A86", iris="#3A2A40", kopf=0.9, kleid="#232A45", saum="#151A2E", hose="#1D2238",
                       schuh="#14121A", braue="#5E5C58", schulter=0.4),
    # Augen wie beim Kind
    "woman": dict(haut="#F2C6A4", haar="#E8C468", iris="#3B7FB0", kopf=0.9, kleid="#F1E9D8", saum="#CBBE9F", hose="#8C93A8",
                  schuh="#4A5578", braue="#9A7A30", schulter=0.36),
    "small_kid": dict(haut="#F4C7A2", haar="#8B5A2B", iris="#5A7A3A", kopf=1.0, kleid="#F2C230", saum="#2F6FB0", hose="#2F6FB0",
                      schuh="#C8402F", braue="#6A421E", schulter=0.33),
    "tutor": dict(haut="#E2AE86", haar="#3B2418", iris="#5A3A22", kopf=0.9, kleid="#7B5EA7", saum="#5A4382", hose="#2F3350",
                  schuh="#C96F4A", braue="#2E1C12", schulter=0.35),
    "man": dict(haut="#D9A07A", haar="#1E1714", iris="#3D2314", kopf=0.9, kleid="#2E6F8E", saum="#1F5270", hose="#5A4E44",
                schuh="#6E4428", braue="#17110F", schulter=0.38),
}
GRAU = {"neighbour": ("#F4F1EC", "#E4E1DC")}   # (Haar, Brauen) bei bewegung haar grau; diese Figur ist schon grau, sie wird weiss
GRAU_SONST = ("#CBC8C3", "#A5A29E")
BRAUEN = {"kid": (0.3, 0.075), "mother": (0.3, 0.055), "neighbour": (0.35, 0.11), "granddad": (0.33, 0.085), "town_mayor": (0.33, 0.085), "small_kid": (0.27, 0.065)}


def dunkler(farbe, f=0.72):
    return "#" + "".join(f"{int(int(farbe[i:i + 2], 16) * f):02X}" for i in (1, 3, 5))


def quader(pos, groesse, farbe, eltern=None, fase=0.03, rot=None, oben=(1.0, 1.0), unten=(1.0, 1.0), rau=0.8, versatz=0.0):
    """Quader mit Fase; oben/unten = Faktor (x, y) auf Deck- bzw. Bodenflaeche (Verjuengung), versatz schiebt die Bodenflaeche
    (Anteil der Breite): unten=(0, 1) mit versatz 0.5 ist ein rechtwinkliger Keil."""
    g = tuple(round(v, 3) for v in groesse)

    def fuellen(bm):
        import bmesh
        bmesh.ops.create_cube(bm, size=1.0)
        for v in bm.verts:
            kx, ky = oben if v.co.z > 0 else unten
            schub = versatz if v.co.z < 0 else 0.0
            v.co.x, v.co.y, v.co.z = (v.co.x * kx + schub) * g[0], v.co.y * g[1] * ky, v.co.z * g[2]
        if 0.0 in unten:   # zusammengefallene Kanten
            bmesh.ops.remove_doubles(bm, verts=list(bm.verts), dist=1e-6)
        if fase:
            bmesh.ops.bevel(bm, geom=list(bm.edges), offset=min(fase, min(g) * 0.3), segments=3 if fase > 0.08 else 2, profile=0.5,
                            affect="EDGES", clamp_overlap=True)   # spitze Ohren und Zipfel: die Fase darf sich nicht kreuzen
    me = stadt_sets._mesh(("block", g, oben, unten, versatz, fase, farbe, rau), fuellen, farbe, glatt=False, rau=rau)
    return stadt_sets._obj(me, pos, rot, None, eltern)


# ---------- Gesicht ----------
def _auge(kopf, sx, iris, wimpern, haut, schiel):
    g = stadt_sets.leer((sx * 0.265, VORN, 0.6), kopf)
    quader((0, -0.004, 0), (AUGE_B, 0.012, AUGE_H), "#FFFFFF", g, 0.0, rau=0.3)
    dx, dz = (0.04, 0.03) if schiel and sx > 0 else (-sx * 0.012, -0.015)
    i = stadt_sets.leer((dx, -0.012, dz), g)
    quader((0, 0, 0), (0.17, 0.004, 0.21), iris, i, 0.0, rau=0.25)
    quader((0, -0.004, 0), (0.095, 0.003, 0.125), "#120C10", i, 0.0, rau=0.25)
    glanz = []
    for (x, z), kante in (((-0.04, 0.05), 0.055), ((0.035, -0.055), 0.028)):
        glanz.append((quader((x, -0.007, z), (kante, 0.002, kante), "#FFFFFF", i, 0.0, rau=0.2), (dx + x, dz + z)))
    # Lid: Rechteck bis zur hoeheren Ecke, darunter ein Keil zur tieferen Seite; Hautfarbe und Rauheit wie der Kopf
    lid = quader((0, LID_Y, 0), (LID_B, 0.004, 1.0), haut, g, 0.0)
    keile = [quader((0, LID_Y, 0), (LID_B, 0.004, 1.0), haut, g, 0.0, unten=(0.0, 1.0), versatz=q * 0.5) for q in (-1, 1)]
    strich = quader((0, STRICH_Y, AUGE_H / 2), (1.0, 0.004, 0.028), "#2A1C18", g, 0.0)
    for o in (lid, *keile, strich):
        o.hide_render = True
    wimper = quader((sx * 0.175, STRICH_Y, 0.17), (0.085, 0.004, 0.026), "#2A1C18", g, 0.0, (0, -sx * 0.6, 0)) if wimpern else None
    pivot = stadt_sets.leer((0, 0, 0), g)   # bewege und _handeln drehen hier wie beim runden Lid; `stelle` liest den Winkel
    return (g, pivot, [], sx), dict(iris=i, lid=lid, keile=keile, strich=strich, wimper=wimper, glanz=glanz)


BLOCK_MUND = {1.0: 0.18, 1.5: 1.9}   # Mundwert -> Winkelhoehe am Block: neutral fast gerade, happy klar


def _mund(kopf, y, z):
    """Mund als klare Form: je Mundwert drei Balken (Mitte und zwei Winkel), dazu offener und lachender Mund."""
    gruppe = stadt_sets.leer((0, y, z), kopf)
    linien, farbe = {}, "#4A2018"
    for wert in figuren.MUNDWERTE:
        teile = [quader((0, 0, 0), (0.15, 0.026, 0.042), farbe, gruppe, 0.008)]
        h = BLOCK_MUND.get(wert, wert)
        for sx in (-1, 1):
            teile.append(quader((sx * 0.108, 0, 0.032 * h), (math.hypot(0.09, 0.064 * h), 0.026, 0.042), farbe, gruppe, 0.008,
                                (0, -sx * math.atan2(0.064 * h, 0.09), 0)))
        linien[wert] = teile
    offen = quader((0, y, z), (2.5, 2.0, 3.4), "#4C141E", kopf, 0.22)
    quader((0, -1.0, 1.15), (1.9, 0.12, 0.8), "#FFFFFF", offen, 0.04)
    quader((0, -1.0, -1.15), (1.5, 0.12, 0.85), "#E86A7A", offen, 0.04)
    lachen = quader((0, y, z + 0.02), (2.8, 2.0, 2.2), "#4C141E", kopf, 0.2, unten=(0.55, 1.0))
    quader((0, -1.0, 0.68), (2.4, 0.12, 0.6), "#FFFFFF", lachen, 0.04)
    quader((0, -1.0, -0.65), (1.2, 0.12, 0.65), "#E86A7A", lachen, 0.04)
    offen.scale, lachen.scale = WEG, WEG
    return (linien, offen), lachen, gruppe


def lid_anteil(winkel):
    """Lidwinkel der runden Figuren (Grad) -> Anteil des flachen Auges, den das Lid bedeckt."""
    return min(1.0, max(0.0, (winkel + 62.0) / 150.0))


def lid_kanten(c, kipp):
    """Hoehe der Lidunterkante an der linken und rechten Augenseite (Auge-System); nie ausserhalb der Augenflaeche."""
    oben = AUGE_H / 2 + 0.002
    schraeg = math.tan(kipp) * min(1.0, 3.0 * (1.0 - c))   # ganz zu ist gerade
    mitte = oben - c * 2 * oben
    return tuple(max(-oben, min(oben, mitte - q * LID_B / 2 * schraeg)) for q in (-1, 1))


def _lid(a, sx, c, kipp):
    oben = AUGE_H / 2 + 0.002
    zu = c > 0.03
    links, rechts = lid_kanten(c, kipp) if zu else (oben, oben)
    hoch, tief = max(links, rechts), min(links, rechts)
    a["lid"].hide_render = not zu or oben - hoch < 0.002
    a["lid"].location, a["lid"].scale = (0, LID_Y, (oben + hoch) / 2), (1.0, 1.0, max(0.001, oben - hoch))
    for q, keil in zip((-1, 1), a["keile"]):
        keil.hide_render = not zu or hoch - tief < 0.002 or (rechts < links) != (q > 0)
        keil.location, keil.scale = (0, LID_Y, (hoch + tief) / 2), (1.0, 1.0, max(0.001, hoch - tief))
    a["strich"].hide_render = not zu
    a["strich"].location, a["strich"].scale = (0, STRICH_Y, (links + rechts) / 2), (math.hypot(LID_B, links - rechts), 1.0, 1.0)
    a["strich"].rotation_euler = (0, math.atan2(links - rechts, LID_B), 0)
    if a["wimper"]:   # an der aeusseren Ecke der Lidkante
        ecke = rechts if sx > 0 else links
        a["wimper"].location = (sx * (LID_B / 2 + 0.03), STRICH_Y, ecke + 0.02)
    for o, (x, z) in a["glanz"]:
        o.hide_render = zu and z > (links + rechts) / 2 - x / LID_B * (links - rechts)


def stelle(f, ausdruck):
    """Nach bewege: flache Lider aus dem Lidwinkel, Brauen ueber dem Auge, Kopf nur zur Dreiviertelansicht, nie Mundlinie und
    offener Mund zugleich."""
    t = f["teile"]
    for (_, pivot, _, sx), a in zip(f["augen"], t["augen"]):
        c = lid_anteil(math.degrees(pivot.rotation_euler[0]))
        if ausdruck != "scared":
            c = max(c, t["schwer"])
        _lid(a, sx, c, pivot.rotation_euler[1])
        a["iris"].scale = (0.74,) * 3 if ausdruck == "scared" else (1.0, 1.0, 1.0)
    breit, dick = t["braue"]
    auge = f["augen"][0][0].scale[2]
    for br, sx in f["brauen"]:
        kipp = br.rotation_euler[1] * 1.25
        frei = 0.6 + AUGE_H / 2 * auge + abs(math.sin(kipp)) * breit / 2 + abs(math.cos(kipp)) * dick / 2 + 0.008
        br.location.y = BRAUE_Y
        br.location.z = max(br.location.z - 0.015 + (0.045 if t["grinsen"] and ausdruck == "happy" and sx > 0 else 0.0), frei)
        br.rotation_euler = (0, kipp, 0)
    dreh = f["kopf"].rotation_euler
    f["kopf"].rotation_euler = (dreh[0], dreh[1], max(-KOPF_GIER, min(KOPF_GIER, dreh[2])))
    linien, offen = f["mund"]
    auf, lacht = offen.scale[2] > 0.002, f["lachen"].scale[2] > 0.002
    if auf or lacht:
        for teile in linien.values():
            for o in teile:
                o.hide_render = True
    if auf and ausdruck == "scared":   # hohes "O" statt breitem Spalt
        x, y, z = offen.scale
        offen.scale = (x * 0.7, y, z * 1.6)
    frech = t["grinsen"] and ausdruck == "happy"
    t["mundgruppe"].rotation_euler = (0, -0.18 if ausdruck == "suspicious" else -0.2 if frech else 0.0, 0)
    f["lachen"].rotation_euler = (0, -0.14 if frech else 0.0, 0)
    if f.get("zunge") and (auf or lacht or ausdruck in ("scared", "suspicious")):
        f["zunge"].hide_render = True


# ---------- Koerper ----------
def _glieder(koerper, breit, aermel, hand, hose, schuh, spitze, oben=None, schuhe=None):
    beine, arme, haende = [], [], []
    for sx in (-1, 1):
        b = stadt_sets.leer((sx * 0.19, 0, 0.42), koerper)
        quader((0, 0, -0.17), (0.23, 0.25, 0.32), hose, b, 0.035)
        paar = (quader((0, -0.07, -0.34), (0.31, 0.44, 0.16), schuh, b, 0.05), quader((0, -0.27, -0.36), (0.3, 0.07, 0.1), spitze, b, 0.02))
        if schuhe is not None:
            schuhe.append(paar)
        beine.append(b)
    for sx in (-1, 1):
        a = stadt_sets.leer((sx * breit, -0.02, 0.96), oben or koerper)
        quader((sx * 0.055, 0, -0.16), (0.2, 0.23, 0.38), aermel, a, 0.04, (0, -sx * 0.2, 0), oben=(0.85, 0.85))
        quader((sx * 0.093, -0.01, -0.325), (0.22, 0.25, 0.07), dunkler(aermel), a, 0.015, (0, -sx * 0.2, 0))   # Buendchen
        h = quader((sx * 0.11, -0.02, -0.43), (2.0, 2.0, 2.0), hand, a, 0.3)   # Einheitsmass: bewege setzt die Skala PFOTE
        h.scale = figuren.PFOTE
        arme.append((a, sx))
        haende.append(h)
    return beine, arme, haende


def socke(fig):
    """Heller Strumpf am bildrechten Fuss, etwas kleiner als der Schuh und zunaechst versteckt."""
    out = quader((0, -0.06, -0.36), (0.26, 0.36, 0.12), "#F4EFE6", fig["beine"][1], 0.04)
    out.hide_render = True
    return out


def ein_schuh(fig, ohne):
    """Je Bild: ohne = am bildrechten Fuss Strumpf statt Schuh."""
    for o in fig["teile"]["schuhe"][1]:
        o.hide_render = ohne
    fig["socke"].hide_render = not ohne


def _brauen(kopf, farbe, breit=0.3, dick=0.075):
    out = []
    for sx in (-1, 1):
        br = stadt_sets.leer((sx * 0.265, BRAUE_Y, 0.87), kopf)
        quader((0, 0, 0), (breit, 0.09, dick), farbe, br, 0.02)
        out.append((br, sx))
    return out


def _fertig(w, name, p, koerper, kopf, kopf_z, kopf_y, beine, arme, haende, augen, teile, brauen, mundwerk, **mehr):
    mund, lachen, teile["mundgruppe"] = mundwerk
    out = dict(wurzel=w, gr=p["gr"], name=name, p=p, koerper=koerper, kopf=kopf, kopf_z=kopf_z, kopf_y=kopf_y, beine=beine, arme=arme,
               ohren=[], schwanz=None, augen=augen, brauen=brauen, mund=mund, lachen=lachen, zunge=None, halstuch=[], linie=[],
               pfoten=haende, block=stelle, teile=teile)
    out.update(mehr)
    return out


def _augen(kopf, iris, haut, wimpern=False, schiel=False):
    paare = [_auge(kopf, sx, iris, wimpern, haut, schiel) for sx in (-1, 1)]
    return [a for a, _ in paare], [t for _, t in paare]


# ---------- Menschen ----------
def _haare(name, kopf, f):
    d = dunkler(f, 0.82)
    if name == "kid":
        quader((0, 0.03, 1.035), (1.27, 1.03, 0.19), f, kopf, 0.06)
        for x, z, b, h, farbe in ((-0.46, 0.95, 0.3, 0.2, f), (-0.17, 1.0, 0.32, 0.14, d), (0.14, 0.97, 0.34, 0.19, f), (0.45, 1.02, 0.3, 0.13, d)):
            quader((x, VORN - 0.005, z), (b, 0.13, h), farbe, kopf, 0.035)
        quader((0, 0.45, 0.7), (1.24, 0.2, 0.72), f, kopf, 0.07)
        for sx in (-1, 1):
            quader((sx * 0.61, 0.1, 0.82), (0.13, 0.66, 0.38), d, kopf, 0.04)
        quader((0.2, -0.1, 1.13), (0.42, 0.4, 0.13), f, kopf, 0.04, (0, 0.22, 0.3))
        quader((-0.24, 0.12, 1.13), (0.36, 0.34, 0.11), d, kopf, 0.035, (0, -0.18, -0.2))
    elif name == "mother":
        quader((0, 0.03, 1.045), (1.29, 1.04, 0.18), f, kopf, 0.06)
        quader((-0.25, VORN - 0.01, 1.0), (0.76, 0.13, 0.17), f, kopf, 0.04, (0, 0.13, 0))
        quader((0.42, VORN - 0.005, 1.03), (0.36, 0.12, 0.12), d, kopf, 0.035, (0, -0.2, 0))
        for sx in (-1, 1):
            quader((sx * 0.63, 0.08, 0.56), (0.15, 0.72, 0.9), f, kopf, 0.055, unten=(1.0, 0.8))
            quader((sx * 0.64, -0.14, 0.12), (0.17, 0.3, 0.2), d, kopf, 0.05)
        quader((0, 0.47, 0.57), (1.3, 0.2, 1.0), d, kopf, 0.07)
        quader((0, 0.34, 1.2), (0.48, 0.42, 0.3), f, kopf, 0.09)
        quader((0, 0.34, 1.07), (0.34, 0.45, 0.07), "#F2B134", kopf, 0.015)
    elif name == "woman":   # Mittelscheitel, langes glattes Haar mit geradem Abschluss bis unter die Schultern
        for sx in (-1, 1):
            quader((sx * 0.33, 0.02, 1.05), (0.62, 1.06, 0.17), f, kopf, 0.05, (0, sx * 0.09, 0))
            quader((sx * 0.63, 0.1, 0.42), (0.14, 0.7, 1.22), f, kopf, 0.035)
        quader((0, 0.48, 0.38), (1.36, 0.19, 1.34), d, kopf, 0.05)
    elif name == "small_kid":   # runder Schopf mit schraegem Pony und einem abstehenden Wirbel
        quader((0, 0.02, 1.04), (1.26, 1.04, 0.2), f, kopf, 0.09)
        quader((-0.22, VORN - 0.005, 0.98), (0.7, 0.12, 0.13), f, kopf, 0.035, (0, 0.16, 0))
        quader((0.36, VORN - 0.005, 1.02), (0.42, 0.11, 0.1), d, kopf, 0.03, (0, -0.1, 0))
        quader((0, 0.46, 0.7), (1.24, 0.19, 0.64), f, kopf, 0.08)
        for sx in (-1, 1):
            quader((sx * 0.6, 0.08, 0.84), (0.13, 0.72, 0.34), d, kopf, 0.05)
        quader((0.12, 0.05, 1.21), (0.14, 0.16, 0.22), f, kopf, 0.035, (0, 0.5, 0), oben=(0.4, 0.4))
    elif name == "tutor":   # Seitenscheitel, zwei schmale Straehnen und ein hoher Haarknoten mit Band
        quader((-0.28, 0.03, 1.045), (0.72, 1.04, 0.17), f, kopf, 0.06, (0, -0.07, 0))
        quader((0.38, 0.03, 1.04), (0.52, 1.02, 0.15), d, kopf, 0.05, (0, 0.1, 0))
        for sx in (-1, 1):
            quader((sx * 0.6, 0.12, 0.72), (0.13, 0.66, 0.6), f, kopf, 0.045)
            quader((sx * 0.56, VORN + 0.02, 0.62), (0.07, 0.09, 0.5), f, kopf, 0.025)
        quader((0, 0.46, 0.68), (1.22, 0.19, 0.72), d, kopf, 0.07)
        quader((0, 0.16, 1.27), (0.5, 0.46, 0.38), f, kopf, 0.14)
        quader((0, 0.16, 1.13), (0.36, 0.34, 0.07), "#F2808C", kopf, 0.015)
    elif name == "man":   # dichtes kurzes Haar mit Seitenscheitel und Koteletten
        quader((0, 0.03, 1.04), (1.26, 1.04, 0.19), f, kopf, 0.06)
        quader((0.18, -0.2, 1.15), (0.8, 0.62, 0.15), f, kopf, 0.05, (0, 0.09, 0))
        quader((-0.42, -0.05, 1.13), (0.28, 0.86, 0.11), d, kopf, 0.03, (0, -0.12, 0))
        quader((0, 0.46, 0.7), (1.23, 0.19, 0.68), d, kopf, 0.06)
        for sx in (-1, 1):
            quader((sx * 0.6, 0.06, 0.82), (0.12, 0.7, 0.4), f, kopf, 0.035)
    elif name == "teen":   # hohe Tolle, kurze Seiten
        quader((0, 0.05, 1.035), (1.22, 0.98, 0.14), d, kopf, 0.04)
        quader((-0.08, -0.22, 1.12), (0.86, 0.58, 0.18), f, kopf, 0.06, (0, -0.14, 0))
        quader((0.14, -0.36, 1.2), (0.6, 0.34, 0.15), f, kopf, 0.05, (-0.2, -0.24, 0))
        quader((0, 0.45, 0.74), (1.18, 0.18, 0.62), d, kopf, 0.05)
        for sx in (-1, 1):
            quader((sx * 0.57, 0.14, 0.86), (0.09, 0.58, 0.28), d, kopf, 0.025)
    elif name == "brother_a":   # kurze Stachelfrisur
        quader((0, 0.03, 1.03), (1.24, 1.02, 0.14), f, kopf, 0.04)
        for k, (x, y) in enumerate(((-0.42, -0.3), (-0.14, -0.34), (0.15, -0.3), (0.42, -0.33), (-0.28, 0.08), (0.05, 0.12), (0.34, 0.06))):
            quader((x, y, 1.16), (0.2, 0.22, 0.2 + 0.03 * (k % 2)), d if k % 2 else f, kopf, 0.025, (0, (x * 0.5), 0), oben=(0.45, 0.45))
        quader((0, 0.45, 0.72), (1.2, 0.18, 0.62), f, kopf, 0.05)
        for sx in (-1, 1):
            quader((sx * 0.58, 0.1, 0.86), (0.11, 0.6, 0.3), f, kopf, 0.03)
    elif name == "brother_b":   # Topfschnitt: glatter Deckel mit geradem Pony
        quader((0, 0.0, 1.06), (1.3, 1.1, 0.22), f, kopf, 0.1)
        quader((0, VORN - 0.02, 0.985), (1.2, 0.11, 0.12), f, kopf, 0.03)
        quader((0, 0.47, 0.73), (1.28, 0.18, 0.62), d, kopf, 0.07)
        for sx in (-1, 1):
            quader((sx * 0.61, 0.02, 0.8), (0.13, 0.86, 0.42), f, kopf, 0.05)
    elif name == "granddad":   # weisser Haarkranz, Schiebermuetze
        for sx in (-1, 1):
            quader((sx * 0.59, 0.1, 0.72), (0.12, 0.6, 0.4), f, kopf, 0.05)
        quader((0, 0.47, 0.68), (1.22, 0.16, 0.48), f, kopf, 0.06)
        quader((0, 0.04, 1.07), (1.2, 1.0, 0.18), "#7A6248", kopf, 0.08, oben=(0.86, 0.86))
        quader((0, VORN - 0.07, 1.04), (0.86, 0.26, 0.07), "#65503A", kopf, 0.025)
    elif name == "shopkeeper":   # krauses dunkles Haar in kleinen Bloecken, Bleistift hinterm Ohr
        quader((0, 0.03, 1.035), (1.22, 1.0, 0.14), f, kopf, 0.05)
        for k in range(12):
            x, y = -0.42 + 0.28 * (k % 4), -0.34 + 0.32 * (k // 4)
            quader((x, y, 1.12 + 0.025 * ((k + k // 4) % 2)), (0.25, 0.27, 0.16), f, kopf, 0.06)
        quader((0, 0.46, 0.78), (1.18, 0.18, 0.54), f, kopf, 0.06)
        for sx in (-1, 1):
            quader((sx * 0.57, 0.12, 0.86), (0.1, 0.6, 0.32), f, kopf, 0.04)
        quader((0.66, -0.08, 0.64), (0.05, 0.46, 0.05), "#F2C14E", kopf, 0.008, (-0.35, 0, 0))
    elif name == "town_mayor":   # Zylinder mit rotem Band, graue Koteletten
        for sx in (-1, 1):
            quader((sx * 0.585, -0.02, 0.62), (0.1, 0.46, 0.5), f, kopf, 0.035, unten=(1.0, 0.6))
        quader((0, 0.47, 0.72), (1.2, 0.14, 0.5), f, kopf, 0.05)
        quader((0, 0.0, 1.045), (1.28, 1.08, 0.09), "#17151F", kopf, 0.03)
        quader((0, 0.02, 1.34), (0.8, 0.7, 0.52), "#17151F", kopf, 0.07, oben=(1.06, 1.06))
        quader((0, 0.02, 1.15), (0.84, 0.74, 0.11), "#C2303A", kopf, 0.015)
    else:   # neighbour: kahler Scheitel, abstehende graue Bueschel, zwei einzelne Straehnen
        for sx in (-1, 1):
            quader((sx * 0.62, 0.12, 0.72), (0.14, 0.52, 0.34), f, kopf, 0.035)
            quader((sx * 0.66, 0.24, 0.9), (0.13, 0.26, 0.18), d, kopf, 0.03, (0, sx * 0.55, 0))
        quader((0, 0.47, 0.66), (1.22, 0.14, 0.4), f, kopf, 0.04)
        for x, neig in ((-0.14, 0.5), (0.1, -0.35)):
            quader((x, -0.05, 1.04), (0.3, 0.05, 0.035), f, kopf, 0.01, (0, neig * 0.35, neig))


def _kleidung(name, koerper, m):
    k, s = m["kleid"], m["saum"]
    if name == "kid":   # Kapuzenpulli
        quader((0, 0, 0.71), (0.74, 0.52, 0.66), k, koerper, 0.07, oben=(0.78, 0.82))
        quader((0, 0, 0.41), (0.77, 0.55, 0.11), s, koerper, 0.025)
        quader((0, -0.255, 0.58), (0.4, 0.06, 0.18), s, koerper, 0.02, oben=(0.72, 1.0))
        quader((0, 0.27, 0.95), (0.62, 0.24, 0.3), s, koerper, 0.07)
        for sx in (-1, 1):
            quader((sx * 0.09, -0.245, 0.87), (0.035, 0.035, 0.24), "#FFF2DC", koerper, 0.008)
    elif name == "mother":   # Strickjacke ueber einem Kleid mit ausgestelltem Saum
        quader((0, 0, 0.82), (0.68, 0.48, 0.56), k, koerper, 0.06, oben=(0.86, 0.86))
        quader((0, 0, 0.45), (0.92, 0.66, 0.34), "#F2B134", koerper, 0.05, oben=(0.72, 0.72))
        quader((0, 0, 0.29), (0.93, 0.67, 0.055), "#C9861F", koerper, 0.015)
        quader((0, 0, 0.58), (0.72, 0.52, 0.09), s, koerper, 0.02)
        quader((0, -0.235, 0.87), (0.2, 0.03, 0.42), "#FFF2DC", koerper, 0.01, unten=(0.35, 1.0))
        for sx in (-1, 1):
            quader((sx * 0.13, -0.24, 0.97), (0.09, 0.05, 0.27), s, koerper, 0.012, (0, sx * 0.42, 0))
    elif name == "woman":   # heller Mantel bis zu den Waden, breiter Guertel
        quader((0, 0, 0.78), (0.7, 0.5, 0.6), k, koerper, 0.05, oben=(0.86, 0.86))
        quader((0, 0, 0.37), (0.86, 0.62, 0.36), k, koerper, 0.04, oben=(0.8, 0.8))
        quader((0, 0, 0.19), (0.88, 0.64, 0.05), s, koerper, 0.012)
        quader((0, 0, 0.59), (0.73, 0.54, 0.09), "#8A6A48", koerper, 0.015)
        quader((0, -0.285, 0.59), (0.14, 0.04, 0.12), "#D9B36A", koerper, 0.008)
        for sx in (-1, 1):
            quader((sx * 0.14, -0.25, 0.96), (0.13, 0.06, 0.32), s, koerper, 0.012, (0, sx * 0.4, 0))
    elif name == "small_kid":   # gelbes Shirt unter einer blauen Latzhose
        quader((0, 0, 0.74), (0.66, 0.48, 0.58), k, koerper, 0.08, oben=(0.82, 0.84))
        quader((0, 0, 0.53), (0.7, 0.52, 0.28), s, koerper, 0.04)
        quader((0, -0.25, 0.75), (0.4, 0.05, 0.26), s, koerper, 0.012)
        for sx in (-1, 1):
            quader((sx * 0.19, -0.235, 0.95), (0.09, 0.05, 0.24), s, koerper, 0.008)
            quader((sx * 0.14, -0.285, 0.84), (0.07, 0.03, 0.07), "#FFF2DC", koerper, 0.015)
    elif name == "tutor":   # violette Strickjacke, weisse Bluse, dunkler Glockenrock
        quader((0, 0, 0.82), (0.66, 0.46, 0.56), k, koerper, 0.06, oben=(0.84, 0.86))
        quader((0, 0, 0.43), (0.84, 0.6, 0.34), "#2F3350", koerper, 0.04, oben=(0.74, 0.76))
        quader((0, 0, 0.57), (0.69, 0.5, 0.08), s, koerper, 0.015)
        quader((0, -0.235, 0.92), (0.22, 0.03, 0.32), "#FFF6E5", koerper, 0.008, unten=(0.2, 1.0))
        for sx in (-1, 1):
            quader((sx * 0.1, -0.25, 1.04), (0.17, 0.05, 0.09), "#FFF6E5", koerper, 0.01, (0, sx * 0.5, 0))
        for z in (0.65, 0.74):
            quader((0.0, -0.245, z), (0.06, 0.03, 0.06), "#F2D9A0", koerper, 0.015)
    elif name == "man":   # Pullover mit hellem Hemdkragen
        quader((0, 0, 0.73), (0.74, 0.52, 0.68), k, koerper, 0.06, oben=(0.9, 0.86))
        quader((0, 0, 0.42), (0.77, 0.55, 0.11), s, koerper, 0.02)
        for sx in (-1, 1):
            quader((sx * 0.1, -0.25, 1.02), (0.17, 0.05, 0.09), "#FFF6E5", koerper, 0.01, (0, sx * 0.5, 0))
    elif name == "teen":   # offene Jeansjacke ueber weissem Shirt
        quader((0, 0, 0.73), (0.72, 0.5, 0.68), k, koerper, 0.06, oben=(0.9, 0.86))
        quader((0, -0.245, 0.74), (0.28, 0.04, 0.62), "#FFF6E5", koerper, 0.008, oben=(1.25, 1.0))
        quader((0, 0, 0.42), (0.75, 0.53, 0.09), s, koerper, 0.02)
        for sx in (-1, 1):
            quader((sx * 0.19, -0.265, 0.98), (0.14, 0.05, 0.22), s, koerper, 0.012, (0, sx * 0.55, 0))
            quader((sx * 0.25, -0.265, 0.74), (0.14, 0.035, 0.11), s, koerper, 0.008)
    elif name == "brother_a":   # T-Shirt mit zwei Streifen
        quader((0, 0, 0.71), (0.7, 0.5, 0.66), k, koerper, 0.07, oben=(0.82, 0.84))
        for z, breit in ((0.66, 0.69), (0.82, 0.65)):
            quader((0, 0, z), (breit, 0.51, 0.07), s, koerper, 0.01)
    elif name == "brother_b":   # Pullover mit Hemdkragen
        quader((0, 0, 0.71), (0.74, 0.52, 0.66), k, koerper, 0.09, oben=(0.8, 0.82))
        quader((0, 0, 0.42), (0.76, 0.54, 0.1), s, koerper, 0.025)
        for sx in (-1, 1):
            quader((sx * 0.13, -0.23, 1.01), (0.2, 0.08, 0.1), s, koerper, 0.015, (0, sx * 0.45, 0))
    elif name == "granddad":   # weite Strickjacke
        quader((0, 0, 0.73), (0.82, 0.56, 0.7), k, koerper, 0.1, oben=(0.8, 0.84))
        quader((0, 0, 0.41), (0.85, 0.58, 0.1), s, koerper, 0.03)
        quader((0, -0.265, 0.9), (0.24, 0.04, 0.34), "#F6EEDD", koerper, 0.01, unten=(0.15, 1.0))
        for z in (0.5, 0.63):
            quader((0.0, -0.29, z), (0.08, 0.04, 0.08), "#F2D9A0", koerper, 0.02)
        for sx in (-1, 1):
            quader((sx * 0.22, -0.28, 0.57), (0.2, 0.04, 0.14), s, koerper, 0.012)
    elif name == "shopkeeper":   # helles Hemd, gruene Schuerze mit Latz, Traegern und Tasche
        quader((0, 0, 0.72), (0.74, 0.5, 0.66), k, koerper, 0.07, oben=(0.82, 0.84))
        quader((0, -0.265, 0.82), (0.4, 0.05, 0.32), "#3E8E5A", koerper, 0.01)
        quader((0, -0.275, 0.49), (0.66, 0.06, 0.42), "#3E8E5A", koerper, 0.012, oben=(0.85, 1.0))
        quader((0, -0.305, 0.66), (0.62, 0.035, 0.07), "#2C6B42", koerper, 0.008)
        quader((0, -0.31, 0.5), (0.34, 0.035, 0.16), "#2C6B42", koerper, 0.008)
        for sx in (-1, 1):
            quader((sx * 0.2, -0.235, 1.03), (0.07, 0.05, 0.2), "#3E8E5A", koerper, 0.008, (0, -sx * 0.2, 0))
    elif name == "town_mayor":   # Anzug mit roter Krawatte und Amtskette
        quader((0, 0, 0.72), (0.84, 0.56, 0.72), k, koerper, 0.05, oben=(0.86, 0.84))
        quader((0, -0.275, 0.88), (0.24, 0.03, 0.4), "#FFFFFF", koerper, 0.006, unten=(0.3, 1.0))
        quader((0, -0.295, 0.87), (0.09, 0.02, 0.36), "#C2303A", koerper, 0.005, unten=(0.6, 1.0))
        for sx in (-1, 1):
            quader((sx * 0.17, -0.27, 0.94), (0.11, 0.04, 0.34), s, koerper, 0.01, (0, sx * 0.3, 0))
            for x, z in ((0.3, 1.0), (0.25, 0.88), (0.19, 0.76), (0.11, 0.66)):
                quader((sx * x, -0.31, z), (0.09, 0.05, 0.09), "#F2C14E", koerper, 0.02, rau=0.3)
        quader((0, -0.325, 0.57), (0.19, 0.06, 0.19), "#F2C14E", koerper, 0.05, rau=0.3)
    else:   # langer Mantel mit Kragen und Knoepfen
        quader((0, 0, 0.72), (0.82, 0.56, 0.76), k, koerper, 0.05, oben=(0.8, 0.82))
        quader((0, 0, 0.34), (0.9, 0.62, 0.22), k, koerper, 0.03, oben=(0.9, 0.9))
        quader((0, 0, 0.24), (0.93, 0.65, 0.06), s, koerper, 0.012)
        quader((0, -0.29, 0.62), (0.03, 0.03, 0.8), s, koerper, 0.006)
        quader((0, -0.25, 0.97), (0.14, 0.05, 0.22), "#8E2F2F", koerper, 0.012, unten=(0.5, 1.0))
        for sx in (-1, 1):
            quader((sx * 0.17, -0.24, 0.96), (0.14, 0.07, 0.34), s, koerper, 0.015, (0, sx * 0.34, 0))
            quader((sx * 0.29, -0.2, 1.12), (0.14, 0.2, 0.2), s, koerper, 0.025, (0, sx * 0.3, 0))   # hochgestellter Kragen
        for z in (0.45, 0.62, 0.79):
            quader((0.09, -0.3, z), (0.065, 0.04, 0.065), "#C9B37A", koerper, 0.015)


def _gesammelt(bauen):
    """Alle Quader, die bauen() anlegt, in ihrer Reihenfolge."""
    global quader
    echt, out = quader, []

    def merke(*a, **k):
        out.append(echt(*a, **k))
        return out[-1]
    quader = merke
    try:
        bauen()
    finally:
        quader = echt
    return out


def _stock(w):
    """Gehstock neben der Figur (bewegung alt), bis dahin unsichtbar."""
    gruppe = stadt_sets.leer((0, 0, 0), w)
    teile = [quader((0, 0, 0.37), (0.09, 0.09, 0.74), "#7A4A2A", gruppe, 0.025), quader((0, 0, 0.77), (0.27, 0.12, 0.11), "#5A321C", gruppe, 0.04)]
    for o in teile:
        o.hide_render = True
    return gruppe, teile


def _mensch(name, w, grau=False, rumpf=False, anders=None):
    m = {**MENSCH[name], **(anders or {})}
    haut, sk = m["haut"], m["kopf"]
    p = dict(fell=haut, ohren="keine", gr=MASSE[name][0], gang=m.get("gang", 1.0))
    koerper = stadt_sets.leer((0, 0, 0), w)
    hell = name in ("kid", "teen", "brother_a", "brother_b", "small_kid")   # Turnschuhe mit heller Kappe
    oben = stadt_sets.leer((0, 0, 0), koerper) if rumpf else None   # alles ueber den Beinen: kippt bei bewegung alt
    schuhe = []
    beine, arme, haende = _glieder(koerper, m["schulter"], m["kleid"], haut, m["hose"], m["schuh"], "#FFF6E5" if hell else dunkler(m["schuh"]),
                                   oben, schuhe=schuhe)
    _kleidung(name, oben or koerper, m)
    quader((0, 0, 1.08), (0.3, 0.28, 0.16), dunkler(haut, 0.9), oben or koerper, 0.02)
    kopf_z, kopf_y = 1.06 + KOPF_MITTE_Z * (1.0 - sk), m.get("kopf_y", 0.0)   # kleinerer Kopf, gleiche Kopfmitte: die Kamera rechnet damit
    kopf = stadt_sets.leer((0, kopf_y, kopf_z), oben or koerper)
    kopf.scale = (sk, sk, sk)
    quader((0, 0, KOPF_MITTE_Z), KOPF, haut, kopf, 0.13)
    for sx in (-1, 1):
        quader((sx * 0.59, 0.03, 0.5), (0.1, 0.18, 0.22), dunkler(haut, 0.93), kopf, 0.03)   # Ohren
        if name not in ("neighbour", "town_mayor"):
            quader((sx * 0.39, VORN - 0.004, 0.32), (0.17, 0.016, 0.085), "#EE9188", kopf, 0.006)
    alt = name == "neighbour"
    nase_b, nase_h = (0.18, 0.23) if alt else (0.13, 0.13)
    quader((0, VORN - 0.05, 0.42 if alt else 0.39), (nase_b, 0.13 if alt else 0.1, nase_h), dunkler(haut, 0.9), kopf, 0.025,
           oben=(0.7, 0.6) if alt else (0.85, 0.85))
    augen, atl = _augen(kopf, m["iris"], haut, wimpern=name in ("mother", "woman"))
    breit, dick = BRAUEN.get(name, (0.3, 0.07))
    brauen = []
    brauen_teile = _gesammelt(lambda: brauen.extend(_brauen(kopf, m["braue"], breit, dick)))
    mundwerk = _mund(kopf, VORN - 0.006, 0.17 if alt else 0.19)
    if alt:   # eckige Brille und Falten
        for sx in (-1, 1):
            for dx, dz, b, h in ((0, 0.18, 0.39, 0.03), (0, -0.18, 0.39, 0.03), (-0.19, 0, 0.03, 0.38), (0.19, 0, 0.03, 0.38)):
                quader((sx * 0.265 + dx, VORN - 0.082, 0.6 + dz), (b, 0.02, h), "#2B2622", kopf, 0.005)
            quader((sx * 0.23, VORN - 0.004, 0.24), (0.025, 0.012, 0.17), dunkler(haut, 0.74), kopf, 0.004, (0, -sx * 0.5, 0))
        quader((0, VORN - 0.082, 0.62), (0.15, 0.02, 0.03), "#2B2622", kopf, 0.005)
    if name in ("granddad", "town_mayor"):   # Schnauzbart ueber dem Mund
        for sx in (-1, 1):
            quader((sx * 0.13, VORN - 0.05, 0.29), (0.27, 0.07, 0.085), m["haar"], kopf, 0.025, (0, sx * (0.3 if name == "granddad" else -0.12), 0))
    if name == "brother_b":   # Sommersprossen
        for sx in (-1, 1):
            for x, z in ((0.34, 0.36), (0.42, 0.31), (0.3, 0.29)):
                quader((sx * x, VORN - 0.012, z), (0.032, 0.008, 0.032), "#B4673C", kopf, 0.003)
    if name == "granddad":   # Lachfalten
        for sx in (-1, 1):
            quader((sx * 0.47, VORN - 0.004, 0.56), (0.1, 0.01, 0.022), dunkler(haut, 0.76), kopf, 0.003, (0, sx * 0.3, 0))
    eigen = _gesammelt(lambda: _haare(name, kopf, m["haar"]))
    teile = dict(augen=atl, schwer=m.get("schwer", 0.0), braue=(breit, dick), grinsen=m.get("grinsen", False))
    if grau:   # zweite Fassung von Haaren und Brauen, Teil fuer Teil deckungsgleich
        haar, braue = GRAU.get(name, GRAU_SONST)
        weiss = _gesammelt(lambda: _haare(name, kopf, haar))
        for br, _ in brauen:
            eigen.append(next(o for o in brauen_teile if o.parent == br))
            weiss.append(quader((0, 0, 0), (breit, 0.09, dick), braue, br, 0.02))
        for o in weiss:
            o.hide_render = True
        teile["grau"] = list(zip(eigen, weiss))
    if oben:
        teile.update(oben=oben, stock=_stock(w))
    teile["schuhe"] = schuhe
    return _fertig(w, name, p, koerper, kopf, kopf_z, kopf_y, beine, arme, haende, augen, teile, brauen, mundwerk,
                   klecks_ort=(VORN - 0.11, 0.43))


# ---------- Hunde ----------
def _hund(name, w, farbe=None):
    """Aus dem Steckbrief der runden Figur: Fellfarbe, Ohren, Schwanz und Zubehoer; `farbe` faerbt Statisten um."""
    p = dict(figuren.STECKBRIEF[name])
    if farbe:
        p.update(fell=farbe, ohr=farbe, extra=())
        p.pop("lid", None)
    f, hell, ex = p["fell"], p["hell"], p["extra"]
    kl, pfote = p["kleid"], p.get("pfote", p["fell"])
    koerper = stadt_sets.leer((0, 0, 0), w)
    beine, arme, haende = _glieder(koerper, 0.35, kl or f, pfote, f, dunkler(pfote, 0.86), hell)
    quader((0, 0, 0.71), (0.74, 0.52, 0.66), kl or f, koerper, 0.07, oben=(0.76, 0.82))
    if kl:
        quader((0, 0, 0.4), (0.8, 0.57, 0.11), dunkler(kl), koerper, 0.025)
    else:
        quader((0, -0.25, 0.66), (0.42, 0.06, 0.46), hell, koerper, 0.025, oben=(0.7, 1.0))
    quader((0, 0, 1.07), (0.34, 0.3, 0.14), f, koerper, 0.03)

    schwanz = stadt_sets.leer((0, 0.27, 0.55), koerper)
    if p["schwanz"] == "lang":
        bahn = ((0.04, 0.06, 0.0), (0.2, 0.12, 0.08), (0.36, 0.16, 0.22), (0.45, 0.19, 0.42), (0.43, 0.21, 0.62), (0.38, 0.22, 0.8))
    else:
        bahn = ((0.02, 0.06, 0.0), (0.16, 0.13, 0.07), (0.3, 0.18, 0.18), (0.41, 0.21, 0.33))
    for i, ort in enumerate(bahn):
        kante = 0.19 - 0.012 * i
        quader(ort, (kante, kante, kante), hell if i == len(bahn) - 1 else f, schwanz, 0.035)

    kopf = stadt_sets.leer((0, 0, 1.06), koerper)
    quader((0, 0, KOPF_MITTE_Z), KOPF, f, kopf, 0.14)
    quader((0, VORN - 0.09, 0.235), (0.58, 0.22, 0.34), hell, kopf, 0.055, oben=(0.86, 0.9))
    quader((0, VORN - 0.21, 0.375), (0.21, 0.1, 0.12), "#E0707E" if name == "emma" else "#2B1B18", kopf, 0.028, unten=(0.6, 1.0))
    quader((-0.045, VORN - 0.264, 0.405), (0.045, 0.012, 0.025), "#FFFFFF", kopf, 0.004)
    augen, atl = _augen(kopf, p["iris"], f, schiel=bool(p.get("schiel")))
    brauen = _brauen(kopf, p["ohr"] if p["ohr"] != f else "#4A3A4E")
    mundwerk = _mund(kopf, VORN - 0.205, 0.19)

    ohren = []
    for sx in (-1, 1):
        if p["ohren"] == "spitz":
            o = stadt_sets.leer((sx * 0.37, 0.0, 0.94), kopf, rot=(0, sx * 0.22, 0))
            quader((0, 0, 0.15), (0.38, 0.18, 0.36), p["ohr"], o, 0.03, oben=(0.14, 0.6))
            quader((0, -0.095, 0.11), (0.2, 0.03, 0.23), "#F2A7B4", o, 0.006, oben=(0.14, 1.0))
        else:
            o = stadt_sets.leer((sx * 0.535, 0.02, 0.92), kopf)
            quader((sx * 0.075, -0.04, -0.23), (0.22, 0.36, 0.56), p["ohr"], o, 0.07, (0, -sx * 0.1, 0), oben=(0.75, 0.75))
        ohren.append((o, tuple(o.rotation_euler), sx))

    zunge, halstuch, linie = None, [], []
    if "zunge" in ex:
        zunge = quader((0.07, VORN - 0.215, 0.11), (0.12, 0.05, 0.15), "#F2808C", kopf, 0.025)
    if "halstuch" in ex:
        rot = "#E0303A"
        linie = [quader((0, 0, 1.05), (0.4, 0.36, 0.035), "#FFE6CC", koerper, 0.008)]
        halstuch = [quader((0, 0, 1.035), (0.64, 0.54, 0.13), rot, koerper, 0.035),
                    quader((0, -0.3, 0.84), (0.56, 0.05, 0.34), rot, koerper, 0.01, unten=(0.06, 1.0)),
                    quader((0.24, -0.29, 1.02), (0.14, 0.12, 0.13), "#B5222E", koerper, 0.03)]
    if "schleife" in ex:
        for sx in (-1, 1):
            quader((0.36 + sx * 0.11, VORN - 0.02, 1.02), (0.18, 0.09, 0.19), "#D9506A", kopf, 0.025,
                   (0, sx * 0.15, 0), oben=(1.0 if sx > 0 else 0.7, 1.0))
        quader((0.36, VORN - 0.055, 1.02), (0.09, 0.08, 0.1), "#B5304A", kopf, 0.02)
    if "schnurr" in ex:
        for sx in (-1, 1):
            for z, neig in ((0.23, -0.1), (0.3, 0.12)):
                quader((sx * 0.46, VORN - 0.16, z), (0.36, 0.014, 0.014), "#FFFFFF", kopf, 0.0, (0, -sx * neig, 0))
    if "kappe" in ex:
        quader((0.03, 0.05, 1.085), (0.82, 0.74, 0.19), "#3C7FD0", kopf, 0.07, (0, 0.07, 0), oben=(0.82, 0.82))
        quader((0.03, VORN - 0.09, 1.055), (0.66, 0.28, 0.055), "#2F63A8", kopf, 0.015, (0, 0.07, 0))
        quader((0.04, 0.05, 1.2), (0.13, 0.13, 0.06), "#F2C14E", kopf, 0.02)
    teile = dict(augen=atl, schwer=0.0, braue=(0.3, 0.075), grinsen=False)
    return _fertig(w, name, p, koerper, kopf, 1.06, 0.0, beine, arme, haende, augen, teile, brauen, mundwerk,
                   ohren=ohren, schwanz=schwanz, zunge=zunge, halstuch=halstuch, linie=linie, klecks_ort=(VORN - 0.25, 0.45))


def baue_figur(name, wurzel=None, farbe=None, grau=False, rumpf=False, anders=None):
    """Teile der Blockfigur wie stadt_figuren.baue_figur; `farbe` ueberschreibt das Fell (Statisten, nur Hunde). grau, rumpf: Zusatzteile
    fuer bewegung haar und alt (nur Menschen). anders: Farben statt der in MENSCH (Klassenkinder)."""
    if name not in FIGUREN:
        raise ValueError(f"stil block: keine Blockfigur fuer {name!r}")
    w = stadt_sets.leer((0, 0, 0), wurzel)
    return _mensch(name, w, grau, rumpf, anders) if name in MENSCHEN else _hund(name, w, farbe)


TOMATE = ("#FF5230", "#FFE27A", "#3F9F3A")   # Fleisch, Kerne, Blatt: hell, damit es nie wie Blut wirkt
FLECK_ORT = (0.36, VORN - 0.04, 0.27)         # Wange, Kopfsystem: ganz unter dem Auge, rechts im Bild
FLECK = ((0.0, 0.0, 0.3, 0.24, 0), (0.15, 0.06, 0.12, 0.12, 0), (-0.13, 0.05, 0.1, 0.1, 0), (0.11, -0.15, 0.11, 0.12, 0),
         (-0.06, -0.16, 0.08, 0.16, 0), (0.18, -0.07, 0.07, 0.07, 0),
         (-0.08, 0.03, 0.05, 0.075, 1), (0.02, -0.06, 0.05, 0.075, 1), (0.1, 0.0, 0.05, 0.075, 1), (-0.06, -0.15, 0.04, 0.06, 1),
         (0.07, 0.12, 0.19, 0.06, 2), (0.09, 0.09, 0.06, 0.13, 2))   # x, z, Breite, Hoehe, Farbe


def fleck(f):
    """Tomate auf der Wange (bewegung wurf), das Auge bleibt frei: haengt am Kopf, anfangs verborgen."""
    x, y, z = FLECK_ORT
    teile = [quader((x + dx, y - (0.02 if farbe else 0.0), z + dz), (b, 0.05, h), TOMATE[farbe], f["kopf"], 0.015 if farbe else 0.03)
             for dx, dz, b, h, farbe in FLECK]
    for o in teile:
        o.hide_render = True
    return teile
