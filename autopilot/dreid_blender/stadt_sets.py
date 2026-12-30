"""Barkington: geteilte Grundformen (Meshes werden instanziert, spart Speicher), Sets und Requisiten.
Figuren und Kamera blicken: Kamera bei -y, Set baut nach +y."""
import itertools
import math
import os
import random

import figur
from mg import bpy, lin

if bpy is not None:
    import bmesh
    from mathutils import Matrix, Vector

AKT = {"col": None, "wurzel": None, "lichter": None}
_MESH, _ZMAT, _ZMAT_UMRISS = {}, {}, {}
# config.stadt.optik, von stadt.main je Lauf gesetzt: rund = feinere Grundformen (Nr. 3), glas = Laternenglas laesst ihr Licht durch (Nr. 2)
OPTIK = {"rund": False, "glas": False}
RUND_MIN = 20   # auch kleine Kugeln (Nieten, Gluehbirne): das Kantenlicht zeigt sonst jede Ecke
VORN = -40.0    # so weit nach vorn reichen Boeden und Wege: die weiteste Kamera steht davor, die Bildunterkante trifft immer Boden

# Materialien, die von der Tageszeit abhaengen: (Farbe, Glut) je tag/abend/nacht
ZEITFARBEN = {
    "@fenster": (("#8FB8D8", 0.0), ("#FFCB7D", 1.3), ("#FFBF55", 2.2)),
    "@laterne": (("#FFF1BE", 0.15), ("#FFCC70", 2.5), ("#FFB84D", 4.0)),
    "@flamme": (("#FFF1BE", 0.15), ("#FFCC70", 2.5), ("#FFB84D", 4.0)),   # Handlaterne und Kerzen: wie "@laterne", gehen nie mit aus (nur laterne_aus)
    "@leuchten": (("#FFCC70", 2.0), ("#FFCC70", 2.5), ("#FFB84D", 3.5)),   # viele Laternen, offene Kiste: auch am Tag an
    "@licht0": (("#FF8A5B", 0.25), ("#FF8A5B", 2.0), ("#FF8A5B", 3.5)),
    "@licht1": (("#FFD84A", 0.25), ("#FFD84A", 2.0), ("#FFD84A", 3.5)),
    "@licht2": (("#FF7FB0", 0.25), ("#FF7FB0", 2.0), ("#FF7FB0", 3.5)),
    "@licht3": (("#5FD0E8", 0.25), ("#5FD0E8", 2.0), ("#5FD0E8", 3.5)),
    "@tuerlicht": (("#FFC266", 1.5), ("#FFBC5E", 1.6), ("#FFB452", 1.7)),
    "@lichtpunkt": (("#FFD066", 3.0), ("#FFC85C", 3.5), ("#FFC052", 4.0)),
    "@zifferblatt": (("#FFF6E0", 0.1), ("#FFE3A8", 0.8), ("#FFEBBD", 1.1)),   # Turmuhr: nachts hell
    "@himmel": (("#A9DBF7", 0.7), ("#F6A678", 0.8), ("#27346E", 0.7)),
    "@klingel": (("#E4F4FF", 5.0), ("#E4F4FF", 5.0), ("#E4F4FF", 5.0)),   # klingelndes Telefon: hellste Stelle im Bild
    "@roboter": (("#7FF2DC", 1.6), ("#7FF2DC", 1.6), ("#7FF2DC", 1.6)),   # Leuchtgesicht und Antenne der Figur robot
    "@glas0": (("#FFB38A", 0.9), ("#FFB38A", 1.2), ("#FFB38A", 1.4)),   # Regalglaeser: leuchten als Material, keine Lampen
    "@glas1": (("#9FE3C2", 0.9), ("#9FE3C2", 1.2), ("#9FE3C2", 1.4)),
    "@glas2": (("#A8CBFF", 0.9), ("#A8CBFF", 1.2), ("#A8CBFF", 1.4)),
    "@glas3": (("#D9B8F5", 0.9), ("#D9B8F5", 1.2), ("#D9B8F5", 1.4)),
    "@glas4": (("#FFE08A", 0.9), ("#FFE08A", 1.2), ("#FFE08A", 1.4)),
    "@glashell": (("#FFF3C4", 6.0), ("#FFF3C4", 7.0), ("#FFF3C4", 8.0)),
    "@glasflug": (("#FFB52E", 1.4), ("#FFB52E", 1.4), ("#FFB52E", 1.4)),   # aus dem Glas steigender Inhalt, warmes Gold
    "@glaskern": (("#FFB52E", 1.2), ("#FFB52E", 1.2), ("#FFB52E", 1.2)),   # Kern im Einmachglas
    "@wolke": (("#FFFFFF", 0.45), ("#FFC9AE", 0.4), ("#313D6B", 0.35)),
}
ZEIT_NR = {"tag": 0, "abend": 1, "nacht": 2}
# lichter_aus: diese Materialien gehen aus (Scheiben, Laternenglas, Lichterketten) und haben dann diese Farbe
AUSSCHALTBAR = ("@fenster", "@laterne", "@licht0", "@licht1", "@licht2", "@licht3")
DUNKEL = "#39404F"
# wetter "fenster": die Scheiben ("@fenster") milchig weiss statt blau bzw. warm, (Farbe, Glut) je tag/abend/nacht
MILCHGLAS = (("#EEF2F3", 0.25), ("#EDE6EC", 0.6), ("#E3EAF8", 0.9))


UMRISS = "#09070C"   # Silhouette (AKT["ton"]): eine Farbe fuer alles, nur leuchtend, ohne Glanz und Licht


def _umriss_mat():
    if "umriss" not in _ZMAT_UMRISS:
        m = bpy.data.materials.new("umriss")
        m.use_nodes = True
        p = m.node_tree.nodes.get("Principled BSDF")
        for name, wert in (("Base Color", (0.0, 0.0, 0.0, 1.0)), ("Specular IOR Level", 0.0), ("Roughness", 1.0),
                           ("Emission Color", lin(UMRISS)), ("Emission Strength", 1.0)):
            p.inputs[name].default_value = wert
        m.diffuse_color = lin(UMRISS)
        _ZMAT_UMRISS["umriss"] = m
    return _ZMAT_UMRISS["umriss"]


def mat(farbe, rau=0.85):
    if AKT.get("ton"):
        return _umriss_mat()
    if not farbe.startswith("@"):
        return figur.matte(farbe, rau)
    if farbe not in _ZMAT:
        m = bpy.data.materials.new("z" + farbe[1:])
        m.use_nodes = True
        _ZMAT[farbe] = m
        _stelle_mat(farbe, 0)
    return _ZMAT[farbe]


def _stelle_mat(name, nr, milch=False, an=1.0):
    hexf, glut = (MILCHGLAS if milch and name == "@fenster" else ZEITFARBEN[name])[nr]
    farbe = lin(hexf)
    if an < 1.0:
        farbe, glut = tuple(an * a + (1.0 - an) * b for a, b in zip(farbe, lin(DUNKEL))), glut * an
    m = _ZMAT[name]
    p = m.node_tree.nodes.get("Principled BSDF")
    p.inputs["Base Color"].default_value = farbe
    p.inputs["Emission Color"].default_value = farbe
    p.inputs["Emission Strength"].default_value = glut
    p.inputs["Roughness"].default_value = 0.6
    m.diffuse_color = farbe


def stelle_zeit(zeit):
    for name in _ZMAT:
        _stelle_mat(name, ZEIT_NR[zeit])


def milchfenster(zeit):
    """Nach stelle_zeit: nur die Scheiben ueberschreiben (wetter "fenster")."""
    if "@fenster" in _ZMAT:
        _stelle_mat("@fenster", ZEIT_NR[zeit], True)


def stelle_flamme(zeit, an):
    """Nach stelle_zeit: Glas der Handlaterne auf den Anteil `an` (Feld laterne_aus; 0 = aus, dunkel, aber sichtbar)."""
    if "@flamme" in _ZMAT:
        _stelle_mat("@flamme", ZEIT_NR[zeit], an=an)


def lichter_dimmen(zeit, an, milch=False):
    """Nach stelle_zeit und milchfenster: AUSSCHALTBAR auf den Anteil `an` (1 = wie gestellt, 0 = aus)."""
    for name in AUSSCHALTBAR:
        if name in _ZMAT:
            _stelle_mat(name, ZEIT_NR[zeit], milch, an)


def stelle_glasflug(rest):
    """Glut des aufsteigenden Glasinhalts auf den Anteil rest (verblasst)."""
    if "@glasflug" in _ZMAT:
        _ZMAT["@glasflug"].node_tree.nodes.get("Principled BSDF").inputs["Emission Strength"].default_value = 1.4 * rest


def stelle_dunkel(zeit, p):
    """Nach stelle_zeit: Himmel und Scheiben um den Anteil p zur Nacht, die Lampen (@laterne) fast aus."""
    nr = ZEIT_NR[zeit]
    for name in ("@himmel", "@fenster", "@laterne"):
        if name in _ZMAT:
            hexf, glut = ZEITFARBEN[name][nr]
            ziel, zg = ("#2E3148", 0.0) if name == "@laterne" else (ZEITFARBEN["@himmel"][2][0], 0.5)
            farbe = tuple(a + (b - a) * p for a, b in zip(lin(hexf), lin(ziel)))
            m = _ZMAT[name]
            n = m.node_tree.nodes.get("Principled BSDF")
            n.inputs["Base Color"].default_value = farbe
            n.inputs["Emission Color"].default_value = farbe
            n.inputs["Emission Strength"].default_value = glut + (zg - glut) * p
            m.diffuse_color = farbe


# ---------- Grundformen (Mesh-Cache) ----------
def _obj(me, pos, rot=None, skala=None, eltern=None, name="o"):
    o = bpy.data.objects.new(name, me)
    AKT["col"].objects.link(o)
    o.location = pos
    if rot:
        o.rotation_euler = rot
    if skala:
        o.scale = skala
    o.parent = eltern if eltern is not None else AKT["wurzel"]
    return o


def _mesh(key, fuellen, farbe, glatt=True, rau=0.85, scharf=None):
    if AKT.get("ton"):   # eigene Meshes, die normalen Figuren behalten ihre Farben
        key = ("umriss", key)
    if key not in _MESH:
        bm = bmesh.new()
        fuellen(bm)
        me = bpy.data.meshes.new("m")
        bm.to_mesh(me)
        bm.free()
        if glatt:
            me.shade_smooth()
        if scharf:
            me.set_sharp_from_angle(angle=math.radians(scharf))
        me.materials.append(mat(farbe, rau))
        _MESH[key] = me
    return _MESH[key]


def leer(pos, eltern=None, rot=None, skala=None):
    return _obj(None, pos, rot, skala, eltern, "leer")


def kugel(pos, achsen, farbe, eltern=None, rot=None, seg=24, rau=0.85):
    if OPTIK["rund"]:
        seg = 40 if seg == 24 else max(seg, RUND_MIN)
    me = _mesh(("k", farbe, seg, rau), lambda bm: bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=seg // 2, radius=1.0), farbe, rau=rau)
    return _obj(me, pos, rot, achsen, eltern)


def halbkugel(pos, achsen, farbe, eltern=None, rot=None):
    def f(bm):
        bmesh.ops.create_uvsphere(bm, u_segments=24, v_segments=12, radius=1.0)
        bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.co.z < -0.01], context="VERTS")
    return _obj(_mesh(("h", farbe), f, farbe), pos, rot, achsen, eltern)


def lachkugel(pos, achsen, farbe, form, eltern=None):
    """Kugel, deren Hoehe form(x, z) umformt; eigenes Mesh, damit gleichfarbige Kugeln rund bleiben."""
    def f(bm):
        bmesh.ops.create_uvsphere(bm, u_segments=24, v_segments=12, radius=1.0)
        for v in bm.verts:
            v.co.z = form(v.co.x, v.co.z)
    return _obj(_mesh(("lach", farbe), f, farbe), pos, None, achsen, eltern)


def kasten(pos, groesse, farbe, bevel=0.05, eltern=None, rot=None):
    """AKT["weich"]: so viele Segmente der Fase, glatt schattiert (sonst zwei flache)."""
    weich = AKT.get("weich", 0)
    g = tuple(round(x, 3) for x in groesse)

    def f(bm):
        bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Diagonal((g[0], g[1], g[2], 1.0)))
        if bevel:
            bmesh.ops.bevel(bm, geom=list(bm.edges), offset=min(bevel, min(g) * 0.45), segments=weich or 2, profile=0.5, affect="EDGES")
    return _obj(_mesh(("q", g, bevel, farbe, *([weich] if weich else [])), f, farbe, glatt=bool(weich), scharf=50 if weich else None), pos, rot, None, eltern)


def kegel(pos, r, h, farbe, r2=None, eltern=None, rot=None, seg=20):
    q = round((r if r2 is None else r2) / r, 3)
    if OPTIK["rund"] and seg == 20:
        seg = 32
    glatt = OPTIK["rund"] and seg >= 12   # runder Mantel, Deckelkante bleibt scharf
    me = _mesh(("c", q, seg, farbe), lambda bm: bmesh.ops.create_cone(bm, cap_ends=True, segments=seg, radius1=1.0, radius2=q, depth=1.0),
               farbe, glatt=glatt, scharf=35 if glatt else None)
    return _obj(me, pos, rot, (r, r, h), eltern)


def strang(a, b, r, farbe, eltern=None):
    a, b = Vector(a), Vector(b)
    d = b - a
    return kegel((a + b) / 2, r, d.length, farbe, eltern=eltern, rot=d.to_track_quat("Z", "Y").to_euler(), seg=16 if OPTIK["rund"] else 8)


def schlauch(punkte, r, farbe, eltern=None, seg=6):
    """Ein Mesh entlang der Punkte (Verlauf etwa in x-Richtung), an den Enden geschlossen."""
    def f(bm):
        ringe = [[bm.verts.new((x, y + r * math.cos(j * math.tau / seg), z + r * math.sin(j * math.tau / seg))) for j in range(seg)]
                 for x, y, z in punkte]
        for a, b in zip(ringe, ringe[1:]):
            for j in range(seg):
                bm.faces.new((a[j], a[(j + 1) % seg], b[(j + 1) % seg], b[j]))
        bm.faces.new(ringe[0])
        bm.faces.new(ringe[-1])
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    k = ("s", tuple(tuple(round(c, 4) for c in p) for p in punkte), r, farbe)
    return _obj(_mesh(k, f, farbe), (0, 0, 0), None, None, eltern)


def schwanz_ringe(punkte, radien, seg):
    """Ringe eines durchgehenden Schlauchs mit Radius je Punkt, an beiden Enden halbrund geschlossen: (Ringe, [Pol, Pol]).
    Ringe = [(Abschnitt, [Ecken])], Abschnitt = Index des Punkts, hinter dem der Ring liegt."""
    def norm(v):
        lang = math.sqrt(sum(c * c for c in v))
        return tuple(c / lang for c in v)
    n = len(punkte)
    achsen = [norm(tuple(b - a for a, b in zip(punkte[max(i - 1, 0)], punkte[min(i + 1, n - 1)]))) for i in range(n)]
    quer, rahmen = (1.0, 0.0, 0.0) if abs(achsen[0][0]) < 0.9 else (0.0, 1.0, 0.0), []
    for t in achsen:   # Querrichtung mitfuehren, damit sich der Schlauch nicht verdreht
        d = sum(a * b for a, b in zip(quer, t))
        quer = norm(tuple(a - d * b for a, b in zip(quer, t)))
        rahmen.append((quer, (t[1] * quer[2] - t[2] * quer[1], t[2] * quer[0] - t[0] * quer[2], t[0] * quer[1] - t[1] * quer[0])))

    def ring(i, vor, r):
        (u, v), mitte = rahmen[i], tuple(p + vor * t for p, t in zip(punkte[i], achsen[i]))
        return [tuple(m + r * (math.cos(j * math.tau / seg) * a + math.sin(j * math.tau / seg) * b) for m, a, b in zip(mitte, u, v))
                for j in range(seg)]
    kappe = [math.radians(w) for w in (30, 60)]
    ringe = [(0, ring(0, -radien[0] * math.sin(w), radien[0] * math.cos(w))) for w in reversed(kappe)]
    ringe += [(i, ring(i, 0.0, radien[i])) for i in range(n)]
    ringe += [(n - 1, ring(n - 1, radien[-1] * math.sin(w), radien[-1] * math.cos(w))) for w in kappe]
    pole = [tuple(p + s * radien[i] * t for p, t in zip(punkte[i], achsen[i])) for i, s in ((0, -1), (n - 1, 1))]
    return ringe, pole


def schwanz(punkte, radien, farbe, spitze=None, ab=0, eltern=None, seg=16):
    """Glatter Schwanz aus einem Stueck (kein Stapel Kugeln); ab Punkt `ab` in der Farbe `spitze`, mit sauberer Grenze."""
    spitze = spitze or farbe

    def f(bm):
        ringe, pole = schwanz_ringe(punkte, radien, seg)
        ecken = [(i, [bm.verts.new(p) for p in r]) for i, r in ringe]
        anfang, ende = (bm.verts.new(p) for p in pole)
        def flaeche_neu(vs, i):
            bm.faces.new(vs).material_index = int(spitze != farbe and i >= ab)
        for (i, a), (_, b) in zip(ecken, ecken[1:]):
            for j in range(seg):
                flaeche_neu((a[j], a[(j + 1) % seg], b[(j + 1) % seg], b[j]), i)
        for j in range(seg):
            flaeche_neu((anfang, ecken[0][1][(j + 1) % seg], ecken[0][1][j]), 0)
            flaeche_neu((ende, ecken[-1][1][j], ecken[-1][1][(j + 1) % seg]), len(punkte) - 1)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    k = ("sw", tuple(tuple(round(c, 4) for c in p) for p in punkte), tuple(round(r, 4) for r in radien), farbe, spitze, ab, seg)
    neu = (("umriss", k) if AKT.get("ton") else k) not in _MESH
    me = _mesh(k, f, farbe)
    if neu and spitze != farbe:
        me.materials.append(mat(spitze))
    return _obj(me, (0, 0, 0), None, None, eltern)


def flaeche(punkte, flaechen, farbe, eltern=None, pos=(0, 0, 0), key=None, dicke=0.0):
    def f(bm):
        vs = [bm.verts.new(p) for p in punkte]
        for fl in flaechen:
            bm.faces.new([vs[i] for i in fl])
        if dicke:
            r = bmesh.ops.extrude_face_region(bm, geom=list(bm.faces))
            bmesh.ops.translate(bm, verts=[v for v in r["geom"] if isinstance(v, bmesh.types.BMVert)], vec=(0, 0, dicke))
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    k = ("f", key or (tuple(map(tuple, punkte)), tuple(map(tuple, flaechen))), farbe)
    return _obj(_mesh(k, f, farbe, glatt=False), pos, None, None, eltern)


def bogen(pos, r, dicke, von, bis, farbe, eltern=None, rot=None):
    """Torusbogen in der x/z-Ebene, Winkel in Grad (0 = +x, 90 = +z)."""
    def f(bm):
        n, m = (48, 16) if OPTIK["rund"] else (20, 8)
        ringe = []
        for i in range(n + 1):
            a = math.radians(von + (bis - von) * i / n)
            ringe.append([bm.verts.new(((r + dicke * math.cos(j * math.tau / m)) * math.cos(a), dicke * math.sin(j * math.tau / m),
                                        (r + dicke * math.cos(j * math.tau / m)) * math.sin(a))) for j in range(m)])
        for i in range(n):
            for j in range(m):
                bm.faces.new((ringe[i][j], ringe[i + 1][j], ringe[i + 1][(j + 1) % m], ringe[i][(j + 1) % m]))
        if bis - von < 359:
            for i in (0, n):
                bm.faces.new(ringe[i])
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return _obj(_mesh(("b", r, dicke, von, bis, farbe), f, farbe), pos, rot, None, eltern)


def punktlicht(pos, energie, farbe="#FFB45E", innen=False, radius=0.25, schatten=True):
    d = bpy.data.lights.new("p", "POINT")
    d.use_shadow = schatten
    d.color = lin(farbe)[:3]
    d.energy = 0.0
    d.shadow_soft_size = radius
    o = _obj(d, pos, name="licht")
    AKT["lichter"].append((d, float(energie), innen))
    return o


# ---------- Bausteine der Stadt ----------
def fenster(x, y, z, b=0.55, h=0.7, rahmen="#FFF6E5", laden=None, eltern=None):
    kasten((x, y, z), (b + 0.14, 0.1, h + 0.14), rahmen, 0.03, eltern)
    kasten((x, y - 0.04, z), (b, 0.08, h), "@fenster", 0.0, eltern)
    kasten((x, y - 0.09, z), (0.05, 0.04, h), rahmen, 0.0, eltern)
    kasten((x, y - 0.09, z), (b, 0.04, 0.05), rahmen, 0.0, eltern)
    kasten((x, y - 0.1, z - h / 2 - 0.09), (b + 0.24, 0.18, 0.08), rahmen, 0.02, eltern)
    if laden:
        for s in (-1, 1):
            kasten((x + s * (b / 2 + 0.2), y - 0.02, z), (0.22, 0.08, h + 0.05), laden, 0.03, eltern)


def haus(x, y, b, h, wand, dach, gier=0.0, fachwerk=True, dachh=1.5, tuer="#8A5A36", z=0.0):
    """Giebelhaus, Giebel zeigt zur Kamera."""
    w = leer((x, y, z), rot=(0, 0, gier))
    t = 2.2
    kasten((0, t / 2, h / 2), (b, t, h), wand, 0.08, w)
    kasten((0, t / 2, 0.18), (b + 0.1, t + 0.1, 0.36), "#B9AFA4", 0.06, w)
    hb = b / 2
    flaeche([(-hb, 0.0, h), (hb, 0.0, h), (0, 0.0, h + dachh)], [(0, 1, 2)], wand, w)
    lang = math.hypot(hb + 0.28, dachh * (hb + 0.28) / hb)
    wink = math.atan2(dachh, hb)
    for s in (-1, 1):
        cx = s * (hb + 0.28) / 2
        cz = h + dachh - (dachh * (hb + 0.28) / hb) / 2 + 0.07
        kasten((cx, t / 2 - 0.1, cz), (lang, t + 0.55, 0.2), dach, 0.07, w, (0, s * wink, 0))
    kasten((hb * 0.5, t * 0.6, h + dachh * 0.75), (0.34, 0.34, 0.8), "#A9604A", 0.05, w)
    balken = "#6A4330"
    if fachwerk:
        for bx_ in (-hb + 0.07, hb - 0.07):
            kasten((bx_, -0.03, h / 2), (0.14, 0.08, h), balken, 0.02, w)
        for bz in (h * 0.52, h - 0.04):
            kasten((0, -0.03, bz), (b, 0.08, 0.13), balken, 0.02, w)
        for s in (-1, 1):
            strang((s * (hb - 0.1), -0.04, h * 0.55), (s * hb * 0.4, -0.04, h - 0.08), 0.055, balken, w)
        kasten((0, -0.03, h + dachh * 0.45), (0.11, 0.07, dachh * 0.9), balken, 0.02, w)
    else:
        kasten((0, -0.04, h * 0.52), (b + 0.05, 0.1, 0.14), "#FFF6E5", 0.03, w)
    laden = None if fachwerk else dach
    for s in (-1, 1):
        fenster(s * b * 0.25, -0.02, h * 0.75, min(0.55, b * 0.2), 0.62, laden=laden, eltern=w)
    fenster(0, -0.04, h + dachh * 0.32, 0.36, 0.4, eltern=w)
    kasten((-b * 0.2, -0.03, 0.68), (0.78, 0.1, 1.36), "#FFF6E5", 0.1, w)
    kasten((-b * 0.2, -0.07, 0.64), (0.62, 0.1, 1.24), tuer, 0.08, w)
    kugel((-b * 0.2 + 0.18, -0.15, 0.66), (0.05, 0.05, 0.05), "#F2C14E", w, seg=10)
    fenster(b * 0.24, -0.02, 0.85, min(0.6, b * 0.22), 0.6, eltern=w)
    for i in range(5):
        kugel((b * 0.24 - 0.28 + i * 0.14, -0.16, 0.46 + (i % 2) * 0.03), (0.08, 0.08, 0.08), ("#E5604D", "#F59AC0", "#F2D244")[i % 3], w, seg=10)
    return w


def baum(x, y, s=1.0, art=0, z=0.0):
    kegel((x, y, z + 0.6 * s), 0.16 * s, 1.2 * s, "#8A5A36", 0.11 * s)
    if art == 0:
        for dx, dz, r, f in ((0, 1.7, 0.75, "#62B356"), (-0.45, 1.4, 0.5, "#74C264"), (0.45, 1.45, 0.52, "#4FA04C"), (0.05, 2.25, 0.48, "#7FCB6C")):
            kugel((x + dx * s, y, z + dz * s), (r * s, r * s, r * s * 0.95), f, seg=16)
    else:
        for i, r in enumerate((0.8, 0.64, 0.47)):
            kegel((x, y, z + (1.25 + i * 0.55) * s), r * s, 0.9 * s, ("#3F8F5A", "#4C9F66", "#5CAE72")[i], 0.03 * s, seg=12)


def laterne(x, y, licht=True):
    kegel((x, y, 0.08), 0.18, 0.16, "#39404F", 0.12)
    kegel((x, y, 1.35), 0.055, 2.55, "#39404F")
    kugel((x, y, 2.76), (0.17, 0.17, 0.2), "@laterne", seg=12)
    kegel((x, y, 3.0), 0.26, 0.16, "#39404F", 0.04)
    if licht:
        punktlicht((x, y - 0.35, 2.7), 90)


def kette(a, b, haengt=0.45, wimpel=False, n=13):
    a, b = Vector(a), Vector(b)
    ps = [a.lerp(b, i / n) - Vector((0, 0, haengt * 4 * (i / n) * (1 - i / n))) for i in range(n + 1)]
    for i in range(n):
        strang(ps[i], ps[i + 1], 0.012, "#4A4F5E")
    for i in range(1, n):
        if wimpel:
            f = ("#E5604D", "#F2C14E", "#5BA8D9", "#8FCB7A", "#B38BD9")[i % 5]
            flaeche([(-0.13, 0, 0), (0.13, 0, 0), (0, 0, -0.32)], [(0, 1, 2)], f, pos=ps[i])
        else:
            kugel(ps[i] - Vector((0, 0, 0.11)), (0.085, 0.085, 0.11), f"@licht{i % 4}", seg=10)


def wolken(seed=2):
    r = random.Random(seed)
    for x, y, z in ((-14, 45, 11), (6, 50, 14), (17, 42, 9), (-4, 55, 18), (-22, 50, 17), (26, 55, 16)):
        for i in range(5):
            s = r.uniform(1.0, 2.0) * (1.25 if i == 2 else 1.0)
            kugel((x + (i - 2) * 1.45, y + r.uniform(-0.3, 0.3), z + r.uniform(0, 0.5)), (s * 1.15, s, s * 0.72), "@wolke", seg=16)


def huegel(tief=34.0, z=0.0):
    for x, y, rx, rz, f in ((-16, 4, 15, 5.2, "#7BBE6A"), (13, 7, 17, 6.0, "#6AAE66"), (-1, 14, 20, 7.0, "#8CC7A0"), (25, 2, 13, 4.5, "#8FCB72"),
                            (-30, 6, 14, 5.0, "#6AAE66")):
        kugel((x, tief + y, z - 0.5), (rx, 8, rz), f, seg=32)
    r = random.Random(11)
    for _ in range(16):
        x = r.uniform(-16, 16)
        baum(x, tief - 5 + r.uniform(-1, 2), r.uniform(0.8, 1.3), r.randrange(2), z=z + 0.2)


def pflaster(farbe="#E9D3AE", fuge="#C4A98A", bereich=(-11, 11, -10, 13), zelle=0.85, seed=5, anschluss=None):
    """anschluss: {Spalte: Ecke} legt die hintere Eckenreihe fest. Zurueck: die vordere Eckenreihe, fuer ein Pflaster davor."""
    x0, x1, y0, y1 = bereich
    kasten(((x0 + x1) / 2, (y0 + y1) / 2, -0.1), (x1 - x0, y1 - y0, 0.18), fuge, 0.0)
    r = random.Random(seed)
    nx, ny = int((x1 - x0) / zelle), int((y1 - y0) / zelle)
    ecke = [[(x0 + i * zelle + r.uniform(-0.25, 0.25) * zelle, y0 + j * zelle + r.uniform(-0.25, 0.25) * zelle) for j in range(ny + 1)] for i in range(nx + 1)]
    for i, e in (anschluss or {}).items():
        ecke[i][ny] = e
    pts, fl = [], []
    for i in range(nx):
        for j in range(ny):
            q = [ecke[i][j], ecke[i + 1][j], ecke[i + 1][j + 1], ecke[i][j + 1]]
            cx, cy = sum(p[0] for p in q) / 4, sum(p[1] for p in q) / 4
            n = len(pts)
            pts += [(cx + (px - cx) * 0.92, cy + (py - cy) * 0.92, 0.0) for px, py in q]
            fl.append((n, n + 1, n + 2, n + 3))
    flaeche(pts, fl, farbe, key=("pflaster", bereich, zelle, seed), dicke=0.012)
    return [spalte[0] for spalte in ecke]


def pflaster_vorn(farbe="#E9D3AE", fuge="#C4A98A", bereich=(-11, 11, -10, 13), zelle=0.85, seed=5, seite=0):
    """pflaster() samt Fortsetzung in ganzen Zellen bis VORN (dort je Seite um `seite` Zellen breiter); die Platten im Bereich bleiben."""
    reihe = pflaster(farbe, fuge, bereich, zelle, seed) or []
    x0, x1, y0, _ = bereich
    pflaster(farbe, fuge, (x0 - seite * zelle, x1 + seite * zelle, y0 - math.ceil((y0 - VORN) / zelle) * zelle - 0.001, y0), zelle, seed + 100,
             anschluss={i + seite: e for i, e in enumerate(reihe)})


def wiese(farbe="#86C55F", seed=4, blumen=70):
    kasten((0, (VORN + 42) / 2, -0.12), (60, 42 - VORN, 0.2), farbe, 0.0)
    r = random.Random(seed)
    for i in range(blumen):
        x, y = r.uniform(-7, 7), r.uniform(-4, 9)
        if i % 3 == 0:
            kugel((x, y, 0.07), (0.06, 0.06, 0.05), ("#FFFFFF", "#F2D244", "#F59AC0")[r.randrange(3)], seg=8)
        else:
            kegel((x, y, 0.09), 0.05, 0.22, "#6FB34E", 0.0, seg=5, rot=(r.uniform(-0.3, 0.3), r.uniform(-0.3, 0.3), 0))


def busch(x, y, s=1.0, f="#5DA852"):
    for dx, r in ((-0.35, 0.34), (0.0, 0.46), (0.38, 0.32)):
        kugel((x + dx * s, y, r * s * 0.7), (r * s, r * s, r * s * 0.85), f, seg=14)


def zaun(x0, x1, y, farbe="#FFF2DC"):
    for i in range(int((x1 - x0) / 0.32) + 1):
        kasten((x0 + i * 0.32, y, 0.36), (0.14, 0.08, 0.72), farbe, 0.04)
    for z in (0.25, 0.55):
        kasten(((x0 + x1) / 2, y + 0.06, z), (x1 - x0, 0.05, 0.09), farbe, 0.01)


def marktstand(x, y, gier=0.0):
    w = leer((x, y, 0), rot=(0, 0, gier))
    kasten((0, 0, 0.5), (2.3, 0.85, 1.0), "#D9A7C7", 0.08, w)
    kasten((0, 0, 1.04), (2.45, 1.0, 0.1), "#B9885C", 0.03, w)
    kasten((0, -0.45, 0.6), (1.7, 0.06, 0.34), "#FFF2DC", 0.03, w)
    for sx in (-1.1, 1.1):
        kegel((sx, 0.3, 1.45), 0.06, 2.9, "#8A5A36", eltern=w)
    for i in range(8):
        f = "#D9506A" if i % 2 else "#FFF2DC"
        kasten((-1.12 + i * 0.32, -0.1, 2.83), (0.32, 1.25, 0.09), f, 0.03, w, (0.34, 0, 0))
        kugel((-1.12 + i * 0.32, -0.7, 2.6), (0.16, 0.05, 0.13), f, w, seg=12)
    r = random.Random(3)
    for i in range(16):
        kugel((-0.95 + (i % 8) * 0.27, -0.15 + (i // 8) * 0.28, 1.2), (0.12, 0.12, 0.12), r.choice(("#E5483B", "#F2A65A", "#F2D244", "#8FCB7A")), w, seg=10)


# ---------- Sets ----------
def set_square():
    pflaster_vorn(seite=18)   # weit zurueck steht die Kamera auch schraeg
    for args in ((-6.3, 6.5, 2.7, 2.6, "#FFE3B8", "#C8584A", 0.5), (-3.35, 9.2, 2.8, 2.9, "#BFE0EE", "#4E6E9E", 0.18), (-0.35, 10.6, 2.7, 2.4, "#FFF1D6", "#D9704A", 0.0),
                 (2.65, 9.6, 2.9, 2.8, "#F7C6C0", "#7A4E78", -0.15), (5.6, 7.2, 2.6, 2.5, "#CFE7BE", "#3F7F74", -0.45), (-8.2, 2.6, 2.6, 2.4, "#F2D98C", "#8A5A9E", 0.9),
                 (7.8, 3.0, 2.6, 2.7, "#C9C4EC", "#B5503F", -0.9)):
        haus(args[0], args[1], args[2], args[3], args[4], args[5], args[6], fachwerk=args[0] < 4 and args[5] != "#3F7F74")
    marktstand(-2.35, 4.6, 0.3)
    baum(4.3, 5.2, 1.25)
    baum(-5.0, 3.8, 1.0, 1)
    baum(1.4, 13.5, 1.4, 1)
    laterne(2.5, 3.0)
    laterne(-3.9, 1.2)
    kette((-6, 6.3, 3.9), (6, 6.3, 3.7), 0.75)
    kette((-6, 7.8, 4.7), (6, 7.8, 4.9), 0.8, wimpel=True, n=20)
    kette((-4.0, 1.2, 3.5), (2.5, 3.0, 3.4), 0.45, wimpel=True, n=15)
    for x, y in ((3.5, 1.9), (-4.5, -0.4)):
        kegel((x, y, 0.22), 0.3, 0.45, "#C9694A", 0.36)
        busch(x, y, 0.55)
        for i in range(6):
            kugel((x - 0.25 + i * 0.1, y - 0.15, 0.5 + (i % 2) * 0.1), (0.07, 0.07, 0.07), "#F59AC0", seg=8)
    huegel(30)
    wolken()


def set_street():
    pflaster_vorn(seite=18)   # weit zurueck steht die Kamera auch schraeg
    y, lang = (VORN + 18) / 2, 18 - VORN   # Strasse und Gehwege
    kasten((0, y, 0.015), (3.4, lang, 0.03), "#8F93A6", 0.0)
    for i in range(-19, 14):
        kasten((0, -7 + i * 1.7, 0.035), (0.14, 0.8, 0.02), "#FFF6E5", 0.0)
    for s in (-1, 1):
        kasten((s * 1.82, y, 0.06), (0.22, lang, 0.14), "#D8D2C8", 0.05)
    farben = (("#FFE3B8", "#C8584A"), ("#BFE0EE", "#4E6E9E"), ("#F7C6C0", "#7A4E78"), ("#CFE7BE", "#3F7F74"), ("#FFF1D6", "#D9704A"), ("#C9C4EC", "#B5503F"))
    for i in range(6):
        s = -1 if i % 2 else 1
        wand, dach = farben[i]
        haus(s * (4.4 - 0.1 * (i // 2)), 2.6 + (i // 2) * 3.7 + (i % 2), 2.6, 2.5 + 0.2 * (i % 3), wand, dach, -s * 0.95, fachwerk=i % 3 != 1)
    haus(0, 17, 3.4, 3.0, "#F2D98C", "#8A5A9E")
    laterne(-2.3, 2.0)
    laterne(2.3, 5.5)
    laterne(-2.3, 9.5, False)
    kette((-3.6, 5, 4.0), (3.6, 5, 4.2), 0.6, wimpel=True)
    kette((-3.6, 9, 4.4), (3.6, 9, 4.2), 0.6)
    baum(2.9, 1.6, 0.8)
    baum(-3.0, 6.5, 0.9, 1)
    huegel(30)
    wolken(4)


# Baeume um das einsame Haus (x, y, Groesse, Art): seitlich erst hinter der Hausfront, nie zwischen Kamera und Tuer
WALD_SEITE = ((-2.7, 4.2, 1.25, 1), (-3.7, 3.1, 1.1, 0), (-4.7, 4.2, 1.4, 1), (-5.9, 2.9, 1.3, 1),
              (3.2, 4.4, 1.3, 1), (4.2, 3.2, 1.05, 0), (5.3, 4.3, 1.45, 1), (6.4, 2.9, 1.2, 1))


def set_house_front_einsam():
    """Feld einsam: kleines Haus im Wald; Tuer, Stufen und Lampe wie set_house_front."""
    wiese("#74AE55", seed=12, blumen=70)
    r, davor = random.Random(23), random.Random(24)   # eigener Zufall vorn: Pfad und Baeume im Bild bleiben
    for i in range(-34, 12):   # schmaler Trampelpfad von VORN bis vor die Stufen
        z = davor if i < 0 else r
        kasten((-0.43 + z.uniform(-0.12, 0.12), -8.4 + i * 0.92, -0.012), (0.58 + z.uniform(-0.1, 0.1), 1.1, 0.02), "#B79468", 0.01)
    haus(0.21, 3.2, 3.2, 2.6, "#FFE3B8", "#8E5A3C", 0.0, dachh=1.35)   # x: die Haustuer bleibt bei -0.43
    for i, (d, h) in enumerate(((0.95, 0.12), (0.6, 0.24))):
        kasten((-0.43, 3.0 - d / 2, h / 2), (1.5 - i * 0.2, d, h), "#C9BFB2", 0.04)
    kugel((0.22, 3.0, 1.45), (0.11, 0.11, 0.15), "@laterne", seg=12)
    punktlicht((0.22, 2.55, 1.45), 60)
    for reihe, (y, s) in enumerate(((6.6, 1.2), (8.4, 1.6), (11.0, 2.0), (14.0, 2.3))):
        for i in range(11):
            baum(-9 + i * 1.8 + r.uniform(-0.5, 0.5), y + r.uniform(-0.5, 0.5), s * r.uniform(0.85, 1.2), 0 if r.random() < 0.2 else 1)
    for x, y, s, art in WALD_SEITE:
        baum(x, y, s, art)
    busch(-2.2, 3.5, 1.0, "#4C9448")
    busch(2.6, 3.6, 1.2)
    huegel(32)
    wolken(13)


def set_house_front():
    wiese(blumen=60)
    pflaster_vorn(bereich=(-1.6, 1.6, -9, 3), zelle=0.55)
    haus(0.45, 3.2, 4.4, 3.0, "#FFE3B8", "#C8584A", 0.0, dachh=2.0)
    for i, (d, h) in enumerate(((0.95, 0.12), (0.6, 0.24))):
        kasten((-0.43, 3.0 - d / 2, h / 2), (1.5 - i * 0.2, d, h), "#C9BFB2", 0.04)
    kasten((-0.43, 2.8, 1.72), (1.25, 0.65, 0.12), "#C8584A", 0.05, rot=(0.3, 0, 0))
    kugel((0.22, 3.0, 1.45), (0.11, 0.11, 0.15), "@laterne", seg=12)
    punktlicht((0.22, 2.55, 1.45), 60)
    zaun(-4.6, -1.8, 1.6)
    zaun(1.8, 4.6, 1.6)
    busch(-2.4, 2.4, 1.1)
    busch(2.9, 2.5, 1.2)
    kegel((2.1, 0.9, 0.45), 0.06, 0.9, "#8A5A36")
    kasten((2.1, 0.9, 1.0), (0.45, 0.55, 0.32), "#5BA8D9", 0.1)
    haus(-5.6, 6.5, 2.6, 2.4, "#BFE0EE", "#4E6E9E", 0.35)
    haus(6.0, 7.5, 2.6, 2.6, "#CFE7BE", "#7A4E78", -0.4, fachwerk=False)
    baum(-3.6, 4.0, 1.1)
    baum(4.1, 4.5, 1.0, 1)
    kette((-4, 2.8, 3.5), (-1.7, 3.0, 3.1), 0.3, n=8)
    huegel(30)
    wolken(6)


KUPPE_EBEN = 0.6   # so weit (Anteil des Halbmessers) ist die Kuppe oben eben: dort stehen Figuren, Menge und Requisiten auf z = 0


def huegel_hoehe(x, y):
    """Hoehe der Kuppe (Mitte (0, 2), Halbmesser 9, Hang 5 tief): oben eben, dann ohne Knick abfallend."""
    r = math.hypot(x, y - 2) / 9
    return -5 + 5 * math.sqrt(max(0.0, 1 - (max(0.0, r - KUPPE_EBEN) / (1 - KUPPE_EBEN)) ** 2))


def _kuppe(farbe, ringe=24, teile=96):
    def f(bm):
        mitte = bm.verts.new((0, 2, 0))
        innen = []
        for k in range(ringe):   # am Rand dichter, dort faellt der Hang steil
            rr = KUPPE_EBEN + (1 - KUPPE_EBEN) * math.sin(math.pi / 2 * k / (ringe - 1))
            ring = []
            for n in range(teile):
                x, y = 9 * rr * math.cos(math.tau * n / teile), 2 + 9 * rr * math.sin(math.tau * n / teile)
                ring.append(bm.verts.new((x, y, huegel_hoehe(x, y))))
            for n in range(teile):
                m = (n + 1) % teile
                bm.faces.new((innen[n], ring[n], ring[m], innen[m]) if innen else (mitte, ring[n], ring[m]))
            innen = ring
    _obj(_mesh(("kuppe", farbe), f, farbe), (0, 0, 0))


def set_hilltop():
    _kuppe("#8CCB62")
    kasten((0, (VORN + 65) / 2, -4.2), (90, 65 - VORN, 0.3), "#79B86A", 0.0)
    r = random.Random(9)
    for i in range(20):
        x, y = -10 + (i % 7) * 3.2 + r.uniform(-0.8, 0.8), 17 + (i // 7) * 4 + r.uniform(-1, 1)
        haus(x, y, 2.0, 1.7, ("#FFE3B8", "#BFE0EE", "#F7C6C0", "#FFF1D6")[i % 4], ("#C8584A", "#4E6E9E", "#7A4E78", "#D9704A")[(i + 1) % 4],
             r.uniform(-0.4, 0.4), fachwerk=False, dachh=1.0, z=-4.1)
    for i in range(90):
        x, y = r.uniform(-4, 4), r.uniform(-4, 4)
        z = huegel_hoehe(x, y)
        kegel((x, y, z + 0.06), 0.05, 0.2, "#70B04C", 0.0, seg=5)
        if i % 4 == 0:
            kugel((x + 0.15, y, z + 0.08), (0.06, 0.06, 0.05), ("#FFFFFF", "#F2D244", "#F59AC0")[i % 3], seg=8)
    baum(3.0, 3.2, 1.25, z=huegel_hoehe(3.0, 3.2))
    for i in range(6):
        kasten((-3.8 + i * 0.6, 3.4, 0.05), (0.14, 0.14, 0.8), "#B5835A", 0.04)
    kasten((-2.3, 3.4, 0.3), (3.2, 0.07, 0.12), "#B5835A", 0.02)
    huegel(42, z=-3.5)
    wolken(8)


def set_forest_edge():
    wiese("#74AE55", seed=12, blumen=80)
    pflaster_vorn("#CDAE83", "#B79468", bereich=(-1.3, 1.3, -9, 7), zelle=0.6)
    r = random.Random(21)
    for reihe, (y, s) in enumerate(((6.0, 1.25), (8.2, 1.6), (11.0, 2.0), (14.0, 2.3))):
        for i in range(11):
            x = -9 + i * 1.8 + r.uniform(-0.5, 0.5)
            if reihe < 2 and abs(x) < 1.3:
                continue
            baum(x, y + r.uniform(-0.6, 0.6), s * r.uniform(0.85, 1.2), 0 if r.random() < 0.2 else 1)
    baum(-3.4, 2.6, 1.3, 1)
    baum(3.6, 1.8, 1.1)
    busch(-2.2, 3.6, 1.2)
    busch(2.4, 4.0, 1.4, "#4C9448")
    for x, y in ((-1.9, 1.2), (-2.15, 1.45), (2.2, 2.2)):
        kegel((x, y, 0.13), 0.08, 0.26, "#FFF2DC")
        halbkugel((x, y, 0.25), (0.22, 0.22, 0.17), "#E5483B")
    kegel((2.3, 0.4, 0.22), 0.22, 1.4, "#9A6A42", rot=(0, math.pi / 2, 0.3))
    huegel(32)
    wolken(13)


def _raum(wand, boden, seite=None):
    y, lang = (VORN + 5.5) / 2, 5.5 - VORN   # Boden und Dielenfugen
    kasten((0, y, -0.15), (13, lang, 0.3), boden, 0.0)
    for i in range(17):
        kasten((-6 + i * 0.75, y, 0.002), (0.02, lang, 0.004), "#8C6A4C", 0.0)
    kasten((0, 3.7, 7.0), (13, 0.4, 14), wand, 0.0)
    for s in (-1, 1):
        kasten((s * 4.6, -2.5, 7.0), (0.3, 16, 14), seite or wand, 0.0)
    kasten((0, 3.46, 0.16), (13, 0.1, 0.32), "#FFF6E5", 0.02)
    punktlicht((-2.2, -1.2, 4.2), 130, "#FFE2BC", innen=True, radius=0.9)


def _zimmerfenster(x, z, b=1.4, h=1.5, vorhang="#E5604D"):
    kasten((x, 3.45, z), (b + 0.22, 0.14, h + 0.22), "#FFF6E5", 0.05)
    kasten((x, 3.39, z), (b, 0.08, h), "@himmel", 0.0)
    kasten((x, 3.33, z), (0.08, 0.06, h), "#FFF6E5", 0.01)
    kasten((x, 3.33, z), (b, 0.06, 0.08), "#FFF6E5", 0.01)
    for s in (-1, 1):
        for i in range(3):
            kegel((x + s * (b / 2 + 0.12 + i * 0.13), 3.25, z - 0.05), 0.09, h + 0.45, vorhang, 0.07, seg=10)
    kegel((x, 3.22, z + h / 2 + 0.22), 0.04, b + 1.1, "#8A5A36", rot=(0, math.pi / 2, 0))


def _bild(x, z, b, h, f):
    kasten((x, 3.46, z), (b + 0.14, 0.08, h + 0.14), "#B9885C", 0.03)
    kasten((x, 3.4, z), (b, 0.06, h), f, 0.0)
    kugel((x - b * 0.15, 3.36, z - h * 0.1), (b * 0.22, 0.02, h * 0.2), "#FFF6E5", seg=12)


def set_bedroom():
    _raum("#C3B3EA", "#C89A6E", "#B7A5E0")
    for i in range(14):
        kasten((-4.2 + i * 0.65, 3.49, 4.5), (0.14, 0.02, 9), "#CDBFF0", 0.0)
    if not AKT.get("ohne_bett"):   # Blockszene mit Tuer: das Bett stuende im Tuerrahmen
        kasten((2.1, 2.4, 0.3), (2.6, 2.1, 0.55), "#8B5E3C", 0.1)
        kasten((2.1, 2.4, 0.72), (2.45, 2.0, 0.34), "#F7F4EF", 0.15)
        kasten((2.1, 1.95, 0.9), (2.55, 1.2, 0.3), "#5BA8D9", 0.14)
        kasten((2.1, 3.3, 0.95), (2.7, 0.22, 1.7), "#8B5E3C", 0.1)
        kugel((2.1, 2.95, 1.1), (0.75, 0.35, 0.22), "#FFFFFF")
    _zimmerfenster(-1.3, 2.7)
    kasten((-3.2, 2.9, 0.5), (1.1, 0.8, 1.0), "#B5835A", 0.06)
    kegel((-3.2, 2.8, 1.2), 0.07, 0.4, "#39404F")
    kegel((-3.2, 2.8, 1.55), 0.34, 0.42, "@laterne", 0.2)
    punktlicht((-3.0, 2.2, 1.6), 45, innen=True)
    _bild(0.7, 3.3, 0.8, 1.0, "#F2A65A")
    _bild(2.6, 2.9, 1.0, 0.7, "#8FCB7A")
    kegel((0.0, 0.2, 0.02), 1.9, 0.03, "#F4C9D6", seg=40)
    kegel((0.0, 0.2, 0.03), 1.4, 0.03, "#FBE3EA", seg=40)
    for i, f in enumerate(("#E5483B", "#F2D244", "#8FCB7A")):
        kasten((-2.3 + i * 0.12, 2.2 - i * 0.4, 0.16), (0.3, 0.3, 0.3), f, 0.05, rot=(0, 0, i * 0.5))
    kugel((-3.0, 1.4, 0.3), (0.3, 0.3, 0.3), "#5BA8D9")


def set_kitchen():
    warm = AKT.get("warm")   # Blockszenen: warme Wand statt Mint, das am Abend grau wirkt
    _raum(*(("#F7D39B", "#E5C290", "#EFC48C") if warm else ("#C8E8D2", "#E5C290", "#B8DCC4")))
    punktlicht((1.4, -1.0, 3.2), 90, "#FFC27A", innen=True, radius=0.9, schatten=False)
    for i in range(16):
        for j in range(2):
            kasten((-3.75 + i * 0.5, 3.48, 1.45 + j * 0.42), (0.46, 0.04, 0.38), "#FFEBD0" if warm else "#F2FBF8", 0.02)
    for i in range(6):
        x = -3.6 + i * 1.22
        kasten((x, 3.0, 0.55), (1.18, 0.85, 1.08), "#FFF1D6", 0.06)
        kasten((x, 2.54, 0.55), (0.9, 0.05, 0.75), "#F7DFB2", 0.04)
        kugel((x + 0.3, 2.48, 0.8), (0.05, 0.05, 0.05), "#B9885C", seg=8)
    kasten((0, 3.0, 1.14), (7.6, 0.98, 0.1), "#B9885C", 0.03)
    _zimmerfenster(-1.5, 2.9, 1.3, 1.1, "#F2C14E")
    kasten((1.7, 3.25, 3.1), (2.8, 0.55, 0.9), "#E5826A", 0.08)
    for i, f in enumerate(("#E5483B", "#F2D244", "#5BA8D9", "#8FCB7A", "#B38BD9")):
        kegel((0.7 + i * 0.5, 2.95, 2.22), 0.13, 0.3, f)
    kasten((1.7, 3.0, 2.05), (2.8, 0.5, 0.06), "#B9885C", 0.01)
    kegel((1.0, 2.9, 1.42), 0.34, 0.45, "#E5604D")
    kegel((1.0, 2.9, 1.68), 0.36, 0.07, "#C9473A")
    kugel((2.6, 2.85, 1.34), (0.3, 0.3, 0.17), "#FFFFFF")
    for i in range(3):
        kugel((2.5 + i * 0.12, 2.8, 1.46), (0.11, 0.11, 0.11), ("#E5483B", "#F2A65A", "#F2D244")[i], seg=10)
    kasten((3.7, 2.7, 1.4), (1.1, 1.2, 2.8), "#EAF1F5", 0.18)
    kasten((3.3, 2.05, 1.7), (0.07, 0.08, 0.8), "#9AA3AB", 0.02)
    kegel((-2.9, 0.9, 0.95), 0.85, 0.09, "#E8B77A", seg=32)
    kegel((-2.9, 0.9, 0.48), 0.09, 0.9, "#8A5A36")
    kegel((-2.7, 0.8, 1.1), 0.14, 0.22, "#5BA8D9")


def set_school():
    _raum("#FBE3A8", "#C9986A", "#F2D58F")
    mx, breit, zx, kx = (-0.85, 2.7, -0.95, -1.6) if AKT.get("tafel_links") else (0.0, 4.2, 0.0, -1.0)   # Schultuer: rechts frei
    kasten((mx, 3.46, 2.35), (breit, 0.1, 2.0), "#8A5A36", 0.04)
    kasten((mx, 3.39, 2.35), (breit - 0.25, 0.06, 1.78), "#2F6B5A", 0.0)
    # Kreidezeichnungen
    bogen((kx, 3.33, 2.5), 0.35, 0.02, 0, 360, "#F2FBF8")
    for a, b in (((0.2, 2.1), (0.7, 2.9)), ((0.7, 2.9), (1.2, 2.1)), ((1.2, 2.1), (0.2, 2.1))):
        strang((a[0] + zx, 3.34, a[1]), (b[0] + zx, 3.34, b[1]), 0.02, "#F2FBF8")
    kasten((mx, 3.32, 1.38), (breit - 0.2, 0.18, 0.08), "#B9885C", 0.02)
    _zimmerfenster(-3.3, 2.7, 0.9, 1.5, "#5BA8D9")
    kegel((3.1, 3.35, 3.4), 0.42, 0.08, "#E5604D", rot=(math.pi / 2, 0, 0), seg=32)
    kegel((3.1, 3.3, 3.4), 0.34, 0.08, "#FFFFFF", rot=(math.pi / 2, 0, 0), seg=32)
    strang((3.1, 3.24, 3.4), (3.1, 3.24, 3.66), 0.02, "#39404F")
    strang((3.1, 3.24, 3.4), (3.27, 3.24, 3.4), 0.025, "#39404F")
    for x in (-2.5, 2.5):
        for y in (0.6, 2.0):
            kasten((x, y, 0.72), (1.3, 0.75, 0.1), "#E8B77A", 0.04)
            for s in (-0.55, 0.55):
                kegel((x + s, y, 0.34), 0.05, 0.68, "#6A7386")
            kasten((x - 0.2, y, 0.8), (0.42, 0.3, 0.07), ("#E5483B", "#5BA8D9")[x > 0], 0.02)
    kasten((3.6, 3.1, 0.7), (1.2, 0.6, 1.4), "#B5835A", 0.05)
    kugel((3.6, 3.0, 1.75), (0.32, 0.32, 0.32), "#5BA8D9")
    kugel((3.52, 2.76, 1.82), (0.13, 0.09, 0.15), "#8FCB7A", seg=10)
    kette((-4.3, 3.2, 4.3), (4.3, 3.2, 4.3), 0.35, wimpel=True, n=18)


STUHL_Y, STUHL_Z = 0.5, 0.42   # Stuhl hinter dem Schultisch, Sitzhoehe


def schulplatz(x, y, leer_=False):
    """Schultisch mit Stuhl; Blick zur Kamera. leer_: Stuhl etwas abgerueckt und schraeg, nichts auf dem Tisch."""
    kasten((x, y, 0.62), (0.92, 0.52, 0.07), "#E8B77A", 0.03)
    for sx in (-0.38, 0.38):
        kegel((x + sx, y, 0.3), 0.04, 0.6, "#6A7386")
    alt = AKT["wurzel"]
    AKT["wurzel"] = _in((x + (0.12 if leer_ else 0.0), y + STUHL_Y + (0.14 if leer_ else 0.0), 0), alt)
    AKT["wurzel"].rotation_euler = (0, 0, 0.35 if leer_ else 0.0)
    kasten((0, 0, STUHL_Z), (0.5, 0.46, 0.06), "#D9704A", 0.03)
    for sx in (-0.2, 0.2):
        for sy in (-0.18, 0.18):
            kegel((sx, sy, STUHL_Z / 2), 0.03, STUHL_Z, "#6A7386")
        kasten((sx, 0.22, 0.78), (0.06, 0.05, 0.72), "#B8562F", 0.02)
    for z in (0.8, 1.04):
        kasten((0, 0.21, z), (0.5, 0.05, 0.15), "#D9704A", 0.03)
    AKT["wurzel"] = alt
    if not leer_:
        kasten((x + 0.2, y - 0.04, 0.68), (0.3, 0.22, 0.05), "#5BA8D9" if x < 0 else "#E5483B", 0.02)


BRETT, BRETT_D, STANGE_Y, STANGE_R = (1.22, 0.34), 0.05, 0.39, 0.035   # Trage: halbe Laenge und Breite des Bretts, Dicke; Stangen


def trage():
    """Holztrage: Brett auf zwei Stangen, Kissen am Kopfende (rechts). Masse des Getragenen, Ursprung in der Mitte der Stangen."""
    (lang, breit), d = BRETT, BRETT_D
    kasten((0, 0, 0), (2 * lang, 2 * breit, d), "#C98F55", 0.01)
    for sy in (-1, 1):
        kegel((0, sy * STANGE_Y, 0), STANGE_R, 2 * lang + 0.3, "#7A4E2C", rot=(0, math.pi / 2, 0), seg=14)
    for x in (-0.95, 0.0, 0.95):
        kasten((x, 0, -d / 2 - 0.008), (0.09, 2 * STANGE_Y, 0.03), "#8A5A36", 0.0)
    kugel((0.42, 0.0, 0.09), (0.36, 0.33, 0.1), "#F4EFE6")


def _set_regal(plaetze):
    """Keller mit Regalwand bis zur Decke; plaetze aus stadt_glas.REGAL, der helle Platz bleibt frei (stadt_glas stellt ihn)."""
    _raum("#4F4A5E", "#6E655F", "#47435A")
    y0 = plaetze[0][1]
    for z in sorted({p[2] for p in plaetze}):   # jedes Brett ist voll
        kasten((0, y0, z - 0.05), (5.4, 0.55, 0.09), "#7A5638", 0.02)
    for x in (-2.76, 2.76):
        kasten((x, y0 + 0.05, 2.75), (0.12, 0.5, 5.5), "#5E4230", 0.02)
    kasten((0, y0, 7.5), (10.0, 0.9, 4.0), "#5A4234", 0.03)   # Decke direkt ueber der obersten Reihe
    kasten((0, y0 - 0.5, 5.62), (10.0, 0.16, 0.24), "#7A5638", 0.03)
    hell = len(plaetze) - 4   # wie stadt_glas.HELL_PLATZ
    for k, (x, _, z) in enumerate(plaetze):
        if k != hell:   # Masse mal stadt_glas.REGAL_GR
            farbe = "@glas%d" % ((k * 3 + k // 8) % 5)
            kegel((x, y0, z + 0.28), 0.23, 0.56, farbe)
            kegel((x, y0, z + 0.6), 0.175, 0.08, farbe)
            kegel((x, y0, z + 0.7), 0.2, 0.11, "#C9CDD3")
    punktlicht((0.0, -0.4, 3.6), 90, innen=True, radius=0.9)


def set_cellar():
    if AKT.get("regal"):
        return _set_regal(AKT["regal"])
    _raum("#7F7B8C", "#6E655F", "#716D7F")
    r = random.Random(31)
    for j in range(11):
        for i in range(12):
            kasten((-4.5 + i * 0.82 + (j % 2) * 0.4, 3.49, 0.3 + j * 0.45), (0.74, 0.1, 0.38),
                   r.choice(("#8E8A9B", "#857F92", "#9792A3", "#79758A")), 0.07)
    for i in range(10):   # Treppe nach oben rechts
        kasten((0.55 + i * 0.36, 2.55, 0.14 + i * 0.29), (0.42, 1.5, 0.13), "#B9885C", 0.02)
        kasten((0.55 + i * 0.36, 2.9, (i * 0.29) / 2), (0.1, 0.1, max(0.05, i * 0.29)), "#7A5638", 0.01)
    strang((0.45, 1.8, 1.15), (3.8, 1.8, 3.85), 0.06, "#7A5638")
    for i in (0, 4, 8):
        strang((0.55 + i * 0.36, 1.8, 0.14 + i * 0.29), (0.55 + i * 0.36, 1.8, 1.2 + i * 0.29), 0.04, "#7A5638")
    kasten((4.2, 3.4, 3.8), (1.1, 0.1, 1.9), "#3A2B26", 0.04)
    kasten((4.2, 3.32, 3.8), (0.08, 0.05, 1.7), "@laterne", 0.0)
    for x, y, s in ((-3.0, 2.7, 0.9), (-2.2, 2.9, 0.65), (-2.85, 2.6, 0.55)):
        z = 0.45 if s > 0.6 else 1.15
        kasten((x, y, z), (s, s, s), "#B5835A", 0.04)
        kasten((x, y - s / 2, z), (s * 0.9, 0.04, 0.1), "#8A5A36", 0.01, rot=(0, 0.75, 0))
    kegel((-3.6, 1.6, 0.55), 0.42, 1.1, "#9A6A42")
    for z in (0.25, 0.85):
        kegel((-3.6, 1.6, z), 0.44, 0.08, "#4A4F5E")
    for z in (2.0, 2.8):
        kasten((-2.4, 3.3, z), (2.4, 0.4, 0.08), "#7A5638", 0.02)
        for i in range(6):
            kegel((-3.4 + i * 0.4, 3.25, z + 0.21), 0.13, 0.32, r.choice(("#C9694A", "#8FCB7A", "#E8C24A", "#9AA3AB")))
    strang((0.0, 1.6, 6.5), (0.0, 1.6, 3.7), 0.015, "#26222A")
    kugel((0.0, 1.6, 3.58), (0.14, 0.14, 0.17), "@laterne", seg=12)
    punktlicht((0.0, 1.2, 3.4), 120, innen=True, radius=0.15)


# ---------- Kamera "above": Zusatz zum Platz, nur in Szenen mit dieser Kamera sichtbar ----------
AUFSICHT_PFLASTER = (-16, 16, -18, 24)   # groesser als das Pflaster des Platzes: von oben ist nie eine Kante zu sehen
# Laternenkreis: (Mitte, Halbachse quer, Halbachse in die Tiefe, Anzahl, Groesse)
AUFSICHT_RING = ((0.0, 0.6), 3.6, 3.4, 16, 1.7)
# (x, y, Gieren): vorn mit der Front zum Platz, seitlich und eine zweite Reihe hinten
AUFSICHT_HAEUSER = (*((x, -6.2, math.pi) for x in (-6.2, -3.1, 0.1, 3.2, 6.3)), (-6.6, -2.2, math.pi / 2), (6.6, -2.2, -math.pi / 2),
                    *((x, 15.5, 0.0) for x in (-7.2, -3.6, 0.0, 3.6, 7.2)))
AUFSICHT_FARBEN = (("#FFE3B8", "#C8584A"), ("#BFE0EE", "#4E6E9E"), ("#FFF1D6", "#D9704A"), ("#F7C6C0", "#7A4E78"), ("#CFE7BE", "#3F7F74"))


def ring_orte():
    (mx, my), a, b, n, _ = AUFSICHT_RING
    return [(mx + a * math.cos(math.tau * (k + 0.5) / n), my + b * math.sin(math.tau * (k + 0.5) / n)) for k in range(n)]


def kleine_laterne(x, y, s, glas="@laterne"):
    """Bodenlaterne ohne eigenes Licht: nur das Glas leuchtet."""
    w = leer((x, y, 0))
    kegel((0, 0, 0.04 * s), 0.17 * s, 0.08 * s, "#39404F", eltern=w)
    kugel((0, 0, 0.27 * s), (0.13 * s, 0.13 * s, 0.19 * s), glas, w, seg=12)
    kegel((0, 0, 0.51 * s), 0.19 * s, 0.1 * s, "#39404F", 0.05 * s, eltern=w)


def aufsicht_kulisse():
    pflaster(bereich=AUFSICHT_PFLASTER, seed=6)
    for k, (x, y, gier) in enumerate(AUFSICHT_HAEUSER):
        wand, dach = AUFSICHT_FARBEN[k % len(AUFSICHT_FARBEN)]
        haus(x, y, 2.7, 2.4, wand, dach, gier, fachwerk=k % 2 == 0)
    for x, y in ring_orte():
        kleine_laterne(x, y, AUFSICHT_RING[4])


def aufsicht_fenster():
    """Offenes, helles Fenster vor dem oberen rechten Fenster des mittleren hinteren Hauses aus set_square (-0.35, 10.6, 2.7 x 2.4)."""
    x, y, z = -0.35 + 2.7 * 0.25, 10.42, 2.4 * 0.75
    kasten((x, y, z), (0.7, 0.03, 0.78), "@laterne", 0.0)
    for s in (-1, 1):   # Fluegel nach vorn aufgeschlagen
        kasten((x + s * 0.47, y - 0.14, z), (0.36, 0.05, 0.78), "#FFF6E5", 0.01, rot=(0, 0, -s * 0.9))


def set_hallway():
    """Schmaler Flur, nach vorn offen wie eine Buehne: Rueckwand mit Tueroeffnung, dahinter ein kleines dunkles Zimmer, schraege
    Seitenwaende (dort stehen die zwei anderen Tueren, stadt_tueren) und rechts eine Treppe."""
    y, lang = (VORN + 3.5) / 2, 3.5 - VORN
    kasten((0, y, -0.15), (13, lang, 0.3), "#B98A62", 0.0)
    for i in range(17):
        kasten((-6 + i * 0.75, y, 0.002), (0.02, lang, 0.004), "#8C6A4C", 0.0)
    kasten((0, 0.6, 0.012), (1.3, 5.6, 0.012), "#A8474A", 0.0)   # Laeufer zur mittleren Tuer
    for s in (-1, 1):
        kasten((s * 3.65, 3.6, 4.0), (6.1, 0.2, 8.0), "#D9C7A0", 0.0)
        kasten((s * 1.67, 2.25, 4.0), (0.2, 3.1, 8.0), "#CDB98F", 0.0, rot=(0, 0, s * 0.54))
    kasten((0, 3.6, 5.3), (1.2, 0.2, 5.4), "#D9C7A0", 0.0)
    kasten((0, 4.55, -0.15), (2.4, 1.9, 0.3), "#3A2F33", 0.0)   # das Zimmer dahinter
    kasten((0, 5.5, 1.6), (2.4, 0.1, 3.4), "#221D2A", 0.0)
    for s in (-1, 1):
        kasten((s * 1.2, 4.6, 1.6), (0.1, 1.9, 3.4), "#2A2433", 0.0)
    kasten((0.35, 5.1, 0.3), (0.6, 0.5, 0.6), "#4A3A35", 0.04)
    for i in range(6):   # Treppe am rechten Rand
        kasten((2.4, -0.6 + i * 0.36, 0.11 + i * 0.22), (0.7, 0.38, 0.22 + 0.001), "#8A5A36", 0.02)
    punktlicht((0.0, 0.3, 3.6), 120, "#FFE2BC", innen=True, radius=0.9)
    # Verlaengerungen nach oben und aussen, damit keine Kamera Himmel sieht; ohne Schattenwurf bleibt das Licht wie bisher
    rand = [((0, 3.62, 19.0), (44.0, 0.2, 22.0), "#D9C7A0")]
    rand += [((s * 14.35, 3.62, 3.9), (15.3, 0.2, 8.2), "#D9C7A0") for s in (-1, 1)]
    rand += [((s * 14.25, y, -0.15), (15.5, lang, 0.3), "#B98A62") for s in (-1, 1)]
    for ort, mass, farbe in rand:
        kasten(ort, mass, farbe, 0.0).visible_shadow = False


def set_school_front():
    """Schulhaus von vorn: Ziegelwand, zwei Stufen und hohe Fenster; die Doppeltuer kommt aus stadt_tueren, davor ein fahler Balken mit Schloss."""
    wiese(blumen=30)
    pflaster_vorn(bereich=(-3.0, 3.0, -9, 3), zelle=0.55)
    kasten((0, 3.75, 2.6), (8.4, 0.5, 5.2), "#C7725A", 0.05)
    kasten((0, 3.6, 5.3), (8.8, 0.8, 0.3), "#8E4A3C", 0.05)
    for i, (d, h) in enumerate(((1.2, 0.18), (0.8, 0.36))):
        kasten((0, 3.5 - d / 2, h / 2), (3.8 - i * 0.4, d, h), "#C9BFB2", 0.04)
    for s in (-1, 1):
        for z in (1.6, 3.6):
            fenster(s * 2.8, 3.45, z, 0.9, 1.2)
    fenster(0, 3.45, 4.5, 1.6, 0.7)
    huegel(30)
    wolken(6)


def set_clock_tower():
    """Oben am Uhrturm: Umgang, dahinter die Turmwand fuer das Zifferblatt (stadt_schule) mit Dach, rechts Gelaender, tief unten Huegel."""
    kasten((0, 0.55, -0.15), (5.6, 2.9, 0.3), "#C9BFB2", 0.05)
    kasten((0, 0.75, -2.8), (4.8, 2.3, 5.0), "#B5654C", 0.05)
    kasten((-0.8, 1.66, 2.0), (2.9, 0.9, 4.2), "#C7725A", 0.05)
    kasten((-0.8, 1.66, 4.2), (3.2, 1.1, 0.25), "#FFF2DC", 0.04)
    kegel((-0.8, 1.66, 5.05), 2.1, 1.5, "#4E6E9E", 0.05, rot=(0, 0, math.pi / 4), seg=4)
    for x in (0.9, 1.5, 2.1, 2.65):
        kasten((x, 1.8, 0.35), (0.09, 0.09, 0.7), "#6A4330", 0.02)
    kasten((1.8, 1.8, 0.74), (1.9, 0.12, 0.1), "#8A5A36", 0.03)
    punktlicht((0.8, -1.6, 3.2), 70, "#FFE2BC", radius=0.9)
    huegel(34, -5.0)
    wolken(3)


SET_BAUER = {"square": set_square, "street": set_street, "house_front": set_house_front, "hilltop": set_hilltop,
             "forest_edge": set_forest_edge, "school": set_school, "bedroom": set_bedroom, "kitchen": set_kitchen, "cellar": set_cellar}
BLOCK_BAUER = {"hallway": set_hallway, "school_front": set_school_front, "clock_tower": set_clock_tower}   # nur stil block
INNEN = ("school", "bedroom", "kitchen", "cellar")


# ---------- Requisiten (Ursprung = Unterkante Mitte, Groesse fuer die Pfote) ----------
def req_collar():
    bogen((0, 0, 0.22), 0.2, 0.05, 0, 360, "#D9363E")
    kugel((0, -0.03, 0.0), (0.08, 0.04, 0.08), "#F2C14E")
    for a in range(0, 360, 45):
        kugel((0.2 * math.cos(math.radians(a)), -0.055, 0.22 + 0.2 * math.sin(math.radians(a))), (0.022, 0.02, 0.022), "#FFF2DC", seg=8)


def req_key():
    bogen((-0.13, 0, 0.16), 0.1, 0.035, 0, 360, "#F2C14E")
    strang((-0.03, 0, 0.16), (0.3, 0, 0.16), 0.035, "#F2C14E")
    for x in (0.2, 0.28):
        kasten((x, 0, 0.09), (0.045, 0.05, 0.1), "#F2C14E", 0.01)


def req_letter():
    kasten((0, 0, 0.18), (0.52, 0.04, 0.34), "#FFF6E5", 0.01)
    for a, b in (((-0.25, 0.34), (0, 0.17)), ((0.25, 0.34), (0, 0.17))):
        strang((a[0], -0.028, a[1]), (b[0], -0.028, b[1]), 0.008, "#C9B48E")
    kugel((0, -0.035, 0.17), (0.055, 0.02, 0.055), "#D9363E", seg=12)


def req_lantern():
    kegel((0, 0, 0.04), 0.17, 0.08, "#39404F")
    glas = kugel((0, 0, 0.27), (0.13, 0.13, 0.19), "@flamme")
    if OPTIK["glas"]:
        glas.visible_shadow = False   # sonst verschattet das Glas das eigene Punktlicht
    for x in (-0.14, 0.14):
        kasten((x, 0, 0.27), (0.025, 0.025, 0.42), "#39404F", 0.0)
    kegel((0, 0, 0.51), 0.19, 0.1, "#39404F", 0.05)
    bogen((0, 0, 0.56), 0.09, 0.015, 0, 180, "#39404F")


def glasgefaess(r, h, farbe):
    """Einmachglas um den Ursprung (Mitte), hoeher als breit: durchsichtiger Koerper mit Schulter und Hals, darin der leuchtende
    Inhalt, Metalldeckel mit Rand."""
    _huelle(kegel((0, 0, -h * 0.06), r, h * 0.88, "#E7F4FA", seg=32))
    _huelle(kegel((0, 0, h * 0.42), r, h * 0.08, "#E7F4FA", r * 0.74, seg=32))
    _huelle(kegel((0, 0, h * 0.5), r * 0.74, h * 0.09, "#E7F4FA", seg=32))
    kegel((0, 0, -h * 0.2), r * 0.86, h * 0.54, farbe, seg=32)
    kegel((0, 0, h * 0.57), r * 0.82, h * 0.09, "#C9CDD3", seg=32)
    kegel((0, 0, h * 0.525), r * 0.86, h * 0.02, "#9AA3AB", seg=32)


def _huelle(o):
    """Glasmaterial: durchsichtig mit Glanz, wirft keinen Schatten."""
    if "glas" not in _ZMAT_UMRISS:
        m = bpy.data.materials.new("glas")
        m.use_nodes = True
        m.surface_render_method, m.use_backface_culling = "BLENDED", True
        p = m.node_tree.nodes.get("Principled BSDF")
        for name, wert in (("Base Color", lin("#E7F4FA")), ("Alpha", 0.4), ("Roughness", 0.08)):
            p.inputs[name].default_value = wert
        m.diffuse_color = (*lin("#E7F4FA")[:3], 0.4)
        _ZMAT_UMRISS["glas"] = m
    o.data.materials.clear()
    o.data.materials.append(_ZMAT_UMRISS["glas"])
    o.visible_shadow = False
    return o


def req_jar():
    """Einmachglas, so gross wie die Laterne; Deckel und leuchtender Inhalt stellt stadt_glas."""
    _huelle(kegel((0, 0, 0.21), 0.19, 0.42, "#E7F4FA", seg=24))
    _huelle(kegel((0, 0, 0.45), 0.15, 0.08, "#E7F4FA", seg=24))
    kegel((0, 0, 0.012), 0.19, 0.024, "#BFD9E6", seg=24)
    kegel((0, 0, 0.42), 0.195, 0.018, "#BFD9E6", seg=24)   # flacher Rand an der Schulter, kein Buegel


def req_pen():
    """Uebergrosser Stift, leicht schraeg, Spitze unten."""
    w = leer((0, 0, 0.34), rot=(0, 0.32, 0))
    kegel((0, 0, 0.03), 0.065, 0.44, "#2F4FA8", eltern=w)
    kegel((0, 0, 0.27), 0.07, 0.05, "#F2C14E", eltern=w)
    kegel((0, 0, 0.33), 0.05, 0.08, "#E5483B", eltern=w)
    kegel((0, 0, -0.22), 0.01, 0.1, "#F2D7A8", 0.065, eltern=w)
    kegel((0, 0, -0.29), 0.004, 0.045, "#26222A", 0.014, eltern=w)
    kasten((0, -0.066, 0.17), (0.028, 0.02, 0.2), "#F2C14E", 0.006, w)


def etikett(teile, b, h):
    """Papieretikett (Mitte im Ursprung, Blick nach -y) mit fertig umbrochenen Zeilen."""
    kasten((0, 0, 0), (b, 0.02, h), "#FFF6E5", 0.012)
    c = _textkurve("\n".join(teile), "#24140E")
    o = _obj(c, (0, -0.016, 0), rot=(math.pi / 2, 0, 0), name="text")
    bpy.context.view_layer.update()
    xs, ys = [p[0] for p in o.bound_box], [p[1] for p in o.bound_box]
    f = min(b * 0.9 / max(max(xs) - min(xs), 1e-3), h * 0.82 / max(max(ys) - min(ys), 1e-3))
    o.scale = (f, f, f)
    for dx in (-0.012, 0.012):
        _obj(c, (dx * f, -0.016, 0), (math.pi / 2, 0, 0), (f, f, f), name="text")


def req_mirror():
    kugel((0, 0, 0.45), (0.3, 0.035, 0.4), "#B9885C")
    kugel((0, -0.025, 0.45), (0.25, 0.03, 0.34), "#CDEBFA", rau=0.15)
    strang((-0.1, -0.06, 0.4), (0.05, -0.06, 0.62), 0.012, "#FFFFFF")
    kasten((0, 0, 0.04), (0.3, 0.2, 0.08), "#B9885C", 0.02)


def req_photo():
    kasten((0, 0, 0.27), (0.44, 0.05, 0.52), "#FFF6E5", 0.01)
    kasten((0, -0.03, 0.3), (0.36, 0.02, 0.36), "#8FB8D8", 0.0)
    kugel((-0.06, -0.045, 0.24), (0.08, 0.015, 0.09), "#9A5B2E", seg=12)
    kugel((0.09, -0.045, 0.22), (0.06, 0.015, 0.07), "#6E6A80", seg=12)


def req_box():
    kasten((0, 0, 0.2), (0.55, 0.45, 0.4), "#C9996A", 0.02)
    kasten((0, 0, 0.42), (0.6, 0.5, 0.08), "#B5835A", 0.02)
    kasten((0, -0.26, 0.42), (0.12, 0.03, 0.14), "#F2C14E", 0.01)


def req_bell():
    halbkugel((0, 0, 0.14), (0.2, 0.2, 0.3), "#F2C14E")
    bogen((0, 0, 0.14), 0.2, 0.035, 0, 360, "#E0A93A", rot=(math.pi / 2, 0, 0))
    kugel((0, 0, 0.09), (0.07, 0.07, 0.07), "#B9885C")
    kegel((0, 0, 0.53), 0.05, 0.18, "#8A5A36")


def req_cake():
    kegel((0, 0, 0.02), 0.38, 0.04, "#FFFFFF", seg=32)
    kegel((0, 0, 0.17), 0.3, 0.26, "#F59AC0", seg=32)
    kegel((0, 0, 0.38), 0.21, 0.18, "#FFF2DC", seg=32)
    for i in range(10):
        kugel((0.29 * math.cos(i * 0.628), 0.29 * math.sin(i * 0.628), 0.31), (0.05, 0.05, 0.05), "#E5483B", seg=20 if OPTIK["rund"] else 8)
    for i in range(7):   # halb abgebrannte Kerzen mit Wachstropfen
        x, y = (0.0, 0.0) if i == 6 else (0.135 * math.cos(i * 1.047), 0.135 * math.sin(i * 1.047))
        h = (0.09, 0.13, 0.07, 0.11, 0.08, 0.12, 0.1)[i]
        kegel((x, y, 0.47 + h / 2), 0.022, h, ("#5BA8D9", "#F2D244", "#8FCB7A")[i % 3], seg=8)
        kugel((x + 0.02, y - 0.012, 0.47 + h * 0.7), (0.012, 0.012, 0.028), "#FFF6E5", seg=8)
        kugel((x, y, 0.47 + h + 0.035), (0.022, 0.022, 0.04), "@flamme", seg=8)


def req_phone():
    kasten((0, 0, 0.22), (0.24, 0.05, 0.44), "#2D3140", 0.04)
    kasten((0, -0.03, 0.22), (0.2, 0.01, 0.37), "@himmel", 0.0)


def req_list():
    """Zettel mit Liste, hochkant: sechs Schreiblinien mit Kaestchen, kein lesbarer Text; die Ueberschrift kommt von aufschrift("list")."""
    kasten((0, 0, 0.34), (0.5, 0.035, 0.68), "#FFF6E5", 0.008)
    for i, laenge in enumerate((0.26, 0.3, 0.22, 0.28, 0.2, 0.25)):
        z = 0.59 - 0.1 * i
        kasten((-0.17, -0.022, z), (0.05, 0.008, 0.05), "#2B2530", 0.0)
        kasten((-0.17, -0.027, z), (0.028, 0.006, 0.028), "#FFF6E5", 0.0)
        kasten((-0.11 + laenge / 2, -0.022, z), (laenge, 0.008, 0.022), "#2B2530", 0.0)


def req_calendar():
    """Kalenderblatt: helles Blatt, roter Kopf, zwei Ringe; das Tagesfeld beschriftet aufschrift("calendar")."""
    kasten((0, 0, 0.3), (0.6, 0.04, 0.6), "#FFF6E5", 0.015)
    kasten((0, -0.024, 0.53), (0.6, 0.02, 0.14), "#D9363E", 0.008)
    for s in (-1, 1):
        bogen((s * 0.16, -0.03, 0.6), 0.05, 0.014, 0, 360, "#39404F")


def stelle_morgen(zeit, p):
    """Fensterfarbe (@himmel) um den Anteil p zum Morgen."""
    if "@himmel" in _ZMAT:
        hexf, glut = ZEITFARBEN["@himmel"][ZEIT_NR[zeit]]
        farbe = tuple(a + (b - a) * p for a, b in zip(lin(hexf), lin("#FFD29A")))
        m = _ZMAT["@himmel"]
        n = m.node_tree.nodes.get("Principled BSDF")
        n.inputs["Base Color"].default_value = farbe
        n.inputs["Emission Color"].default_value = farbe
        n.inputs["Emission Strength"].default_value = glut + (1.0 - glut) * p
        m.diffuse_color = farbe


def _hof_mat():
    """Durchsichtige Huelle, zur Mitte hin dichter: Mischung aus Durchsicht und Glut nach dem Blickwinkel."""
    if "hof" not in _ZMAT_UMRISS:
        m = bpy.data.materials.new("hof")
        m.use_nodes = True
        m.surface_render_method, m.use_backface_culling = "BLENDED", True
        nt = m.node_tree
        for n in list(nt.nodes):
            nt.nodes.remove(n)
        blick, um, hoch, dicht, frei, glut, mix, aus = (nt.nodes.new("ShaderNode" + n) for n in (
            "LayerWeight", "Math", "Math", "Math", "BsdfTransparent", "Emission", "MixShader", "OutputMaterial"))
        blick.inputs["Blend"].default_value = 0.5
        um.operation, um.inputs[0].default_value = "SUBTRACT", 1.0
        hoch.operation, hoch.inputs[1].default_value = "POWER", HOF_ABFALL
        dicht.operation, dicht.inputs[1].default_value = "MULTIPLY", HOF_DICHTE
        glut.inputs["Color"].default_value, glut.inputs["Strength"].default_value = lin("#FFB93C"), 1.4
        for a, b in ((blick.outputs["Facing"], um.inputs[1]), (um.outputs[0], hoch.inputs[0]), (hoch.outputs[0], dicht.inputs[0]),
                     (dicht.outputs[0], mix.inputs[0]), (frei.outputs[0], mix.inputs[1]), (glut.outputs[0], mix.inputs[2]),
                     (mix.outputs[0], aus.inputs["Surface"])):
            nt.links.new(a, b)
        _ZMAT_UMRISS["hof"] = m
    return _ZMAT_UMRISS["hof"]


def lichthof(radius, eltern=None):
    """Weicher warmer Schein um einen Lichtpunkt, wirft keinen Schatten. Nur fuer EEVEE: Workbench zeigt keine Durchsicht."""
    me = _mesh(("hof",), lambda bm: bmesh.ops.create_uvsphere(bm, u_segments=40, v_segments=20, radius=1.0), "@lichtpunkt")
    me.materials.clear()
    me.materials.append(_hof_mat())
    o = _obj(me, (0, 0, 0), None, (radius,) * 3, eltern)
    o.visible_shadow = False
    return o


HOF_ABFALL, HOF_DICHTE = 3.0, 0.45   # Abfall zum Rand, Deckung in der Mitte


def telefonlicht():
    """Schwaches kuehles Licht vor dem klingelnden Bildschirm. Nicht in AKT["lichter"]: haengt am Telefon, nicht an der Kulisse."""
    d = bpy.data.lights.new("k", "POINT")
    d.use_shadow, d.color, d.energy, d.shadow_soft_size = False, lin("#CFE6FF")[:3], KLINGEL_W, 0.15
    return _obj(d, (0, -0.22, 0.24), name="licht")


def stelle_klingel(kraft):
    """Leuchtstaerke des klingelnden Bildschirms, 1 = Grundwert."""
    if "@klingel" in _ZMAT:
        p = _ZMAT["@klingel"].node_tree.nodes.get("Principled BSDF")
        p.inputs["Emission Strength"].default_value = ZEITFARBEN["@klingel"][0][1] * kraft


KLINGEL_W = 7.0   # Watt des Telefonlichts


def req_sofa():
    kasten((0, 0, 0.3), (2.4, 0.9, 0.45), "#6D83C7", 0.14)
    kasten((0, 0.38, 0.85), (2.4, 0.3, 0.9), "#6D83C7", 0.14)
    for s in (-1, 1):
        kasten((s * 1.25, 0, 0.5), (0.32, 0.95, 0.75), "#5B71B5", 0.14)
        kasten((s * 0.55, -0.05, 0.58), (1.0, 0.75, 0.2), "#8397DC", 0.09)


def req_gift():
    kasten((0, 0, 0.2), (0.45, 0.45, 0.4), "#5BA8D9", 0.03)
    kasten((0, 0, 0.21), (0.1, 0.47, 0.42), "#F2C14E", 0.01)
    kasten((0, 0, 0.21), (0.47, 0.1, 0.42), "#F2C14E", 0.01)
    for s in (-1, 1):
        bogen((s * 0.09, 0, 0.46), 0.08, 0.028, 0, 360, "#F2C14E")


def req_gift_offen():
    """Geschenkkiste mit abgenommenem Deckel: Waende statt Block, innen Licht, der Deckel lehnt rechts daran (offen: "gift")."""
    kasten((0, 0, 0.02), (0.45, 0.45, 0.04), "#5BA8D9", 0.01)
    for s in (-1, 1):
        kasten((0, s * 0.205, 0.2), (0.45, 0.04, 0.4), "#5BA8D9", 0.01)
        kasten((s * 0.205, 0, 0.2), (0.04, 0.37, 0.4), "#5BA8D9", 0.01)
        kasten((0, s * 0.229, 0.2), (0.1, 0.012, 0.4), "#F2C14E", 0.0)
        kasten((s * 0.229, 0, 0.2), (0.012, 0.1, 0.4), "#F2C14E", 0.0)
    kugel((0, 0, 0.36), (0.18, 0.18, 0.13), "@leuchten")   # ragt ueber den Rand: auch von schraeg vorn zu sehen
    for x, y, z in ((-0.11, -0.06, 0.45), (0.09, 0.07, 0.5), (0.02, -0.02, 0.55)):
        kugel((x, y, z), (0.035, 0.035, 0.035), "@leuchten", seg=8)
    deckel = leer((0.31, 0, 0.245), rot=(0, 1.27, 0))
    kasten((0, 0, 0), (0.48, 0.48, 0.07), "#4E93C0", 0.02, deckel)
    kasten((0, 0, 0.04), (0.1, 0.49, 0.012), "#F2C14E", 0.0, deckel)
    kasten((0, 0, 0.04), (0.49, 0.1, 0.012), "#F2C14E", 0.0, deckel)
    for s in (-1, 1):
        bogen((0, s * 0.07, 0.07), 0.06, 0.022, 0, 360, "#F2C14E", eltern=deckel)


def req_cup():
    kegel((0, 0, 0.11), 0.095, 0.22, "#3C7FD0", 0.11, seg=32)
    bogen((0, 0, 0.22), 0.1, 0.012, 0, 360, "#FFFFFF", rot=(math.pi / 2, 0, 0))   # heller Rand
    kegel((0, 0, 0.222), 0.092, 0.006, "#6B3F24", seg=32)   # Kaffee
    bogen((0.1, 0, 0.115), 0.062, 0.02, -100, 100, "#3C7FD0")   # Henkel


def _tuer(offen):
    for s in (-1, 1):
        kasten((s * 0.68, 0, 1.25), (0.18, 0.24, 2.5), "#FFF2DC", 0.04)
    kasten((0, 0, 2.58), (1.55, 0.26, 0.18), "#FFF2DC", 0.04)
    if offen:
        kasten((0, 0.12, 1.24), (1.18, 0.02, 2.48), "#1D1826", 0.0)
    blatt = leer((-0.59, -0.02, 0), rot=(0, 0, -1.9 if offen else 0.0))
    kasten((0.59, 0, 1.24), (1.18, 0.1, 2.46), "#B5603E", 0.04, blatt)
    for z in (0.65, 1.75):
        kasten((0.59, -0.06, z), (0.82, 0.04, 0.8), "#C8744F", 0.04, blatt)
    kugel((1.02, -0.1, 1.15), (0.07, 0.07, 0.07), "#F2C14E", blatt, seg=10)


def req_door_open():
    _tuer(True)


def req_door_closed():
    _tuer(False)


def req_board():
    """Haengende Holztafel, Ursprung = Tafelmitte; die Schrift kommt von aufschrift("board")."""
    b, h = AUFSCHRIFT_ORT["board"][3:5]
    kasten((0, 0, 0), (b + 0.16, 0.08, h + 0.16), "#8A5A36", 0.03)
    for s in (-1, 1):
        kasten((0, -0.045, s * (h / 2 + 0.035)), (b + 0.2, 0.05, 0.11), "#A8713F", 0.02)
        strang((s * b * 0.32, 0.0, h / 2 + 0.08), (0.0, 0.0, TAFEL_NAGEL), 0.012, "#3A2B26")
        kugel((s * (b / 2 + 0.02), -0.08, h / 2 + 0.035), (0.035, 0.025, 0.035), "#D9B36A", seg=8)
    kugel((0, -0.02, TAFEL_NAGEL), (0.06, 0.05, 0.06), "#D9B36A", seg=10)


TAFEL_NAGEL = 1.1                                       # Aufhaengepunkt ueber der Tafelmitte
TAFEL_SCHRIFT = (0.92, 0.88, 0.8)                       # Anteil der Breite und Hoehe fuer die Schrift, Buchstaben schmaler
ZEICHEN_B, ZEICHEN_H, ZEILE_H = 0.602, 0.729, 1.11      # DejaVu Sans Mono je Schriftgrad: Vorschub, Versalhoehe, Zeilenabstand


def buchstaben_hoehe(zeilen):
    """Versalhoehe (Meter, eher knapp gerechnet) der Tafelschrift fuer diese Zeilen."""
    b, h = AUFSCHRIFT_ORT["board"][3:5]
    quer = b * TAFEL_SCHRIFT[0] / (TAFEL_SCHRIFT[2] * max(map(len, zeilen)) * ZEICHEN_B)
    hoch = h * TAFEL_SCHRIFT[1] / ((len(zeilen) - 1) * ZEILE_H + ZEICHEN_H)
    return min(quer, hoch) * ZEICHEN_H


def tafel_zeilen(text):
    """Grossbuchstaben in 3 bis 5 Zeilen (weniger Woerter: je Wort eine), so dass die Buchstaben moeglichst gross werden."""
    w = text.upper().split()
    moeglich = range(min(3, len(w)), min(5, len(w)) + 1)
    teilungen = ([" ".join(w[a:b]) for a, b in zip((0, *s), (*s, len(w)))] for n in moeglich for s in itertools.combinations(range(1, len(w)), n - 1))
    return max(teilungen, key=lambda z: (buchstaben_hoehe(z), -sum(len(x) ** 2 for x in z)))


TISCH_Z = 0.42


def tisch():
    """Niedriger Tisch unter dem Kuchen, Platte oben bei TISCH_Z."""
    kegel((0, 0, TISCH_Z - 0.035), 0.5, 0.07, "#B9885C", seg=32)
    kegel((0, 0, TISCH_Z / 2), 0.08, TISCH_Z - 0.06, "#8A5A36")
    kegel((0, 0, 0.02), 0.28, 0.04, "#8A5A36")


def spiegelrahmen():
    """Grosser Standspiegel um eine Figur der Groesse 1: Rahmen vorn (offen), helles Glas dahinter."""
    kugel((0, 0.85, 1.45), (1.2, 0.03, 1.55), "#CDEBFA", rau=0.2)
    for r, d, farbe in ((1.05, 0.1, "#B9885C"), (0.945, 0.022, "#F2C14E")):
        o = bogen((0, -0.75, 1.45), r, d, 0, 360, farbe)
        o.scale = (1, 1, 1.3)
    for a, b in (((-0.72, 2.05), (-0.5, 2.4)), ((-0.8, 1.8), (-0.68, 1.98))):
        strang((a[0], -0.78, a[1]), (b[0], -0.78, b[1]), 0.018, "#FFFFFF")


SCHILDSCHRIFT = "DejaVuSansMono.woff2"   # liegt Blender bei, ohne ueberlappende Konturen (die variablen Job-Schriften reissen Loecher)
# Aufschrift je Requisit: (x, y, z der Schildmitte, Breite, Hoehe, Schildfarbe)
AUFSCHRIFT_ORT = {
    "collar": (0, -0.11, 0.08, 0.56, 0.17, "#FFE9B0"), "bell": (0, -0.215, 0.27, 0.23, 0.17, "#FFF6E5"),
    "letter": (0, -0.075, 0.18, 0.5, 0.2, "#FFFFFF"), "cake": (0, -0.33, 0.17, 0.46, 0.17, "#FFF6E5"),
    "photo": (0, -0.05, 0.11, 0.42, 0.18, "#FFF6E5"), "box": (0, -0.285, 0.2, 0.5, 0.2, "#FFF6E5"),
    "gift": (0, -0.27, 0.2, 0.4, 0.17, "#FFF6E5"), "phone": (0, -0.045, 0.25, 0.2, 0.14, "#FFFFFF"),
    "mirror": (0, -0.12, 0.1, 0.44, 0.13, "#FFF6E5"), "key": (0.05, -0.06, 0.0, 0.36, 0.11, "#FFF6E5"),
    "lantern": (0, -0.2, 0.05, 0.34, 0.11, "#FFF6E5"), "sofa": (0, -0.49, 0.32, 0.9, 0.25, "#FFF6E5"),
    "cup": (0, -0.125, 0.11, 0.19, 0.11, "#FFF6E5"),
    "jar": (0, -0.2, 0.2, 0.36, 0.17, "#FFF6E5"), "pen": (0, -0.09, 0.3, 0.3, 0.12, "#FFF6E5"),
    "calendar": (0, -0.04, 0.23, 0.54, 0.38, "#FFF6E5"),
    "list": (0, -0.025, 0.575, 0.46, 0.11, "#FFF6E5"),   # deckt genau die Kopfzeile, flach auf dem Blatt
   
    "poster": (0, -0.035, 0.72, 0.6, 0.18, "#FFFFFF"),
    "door_open": (0, -0.17, 2.6, 1.3, 0.3, "#FFF6E5"), "door_closed": (0, -0.14, 1.22, 0.95, 0.28, "#FFF6E5"),
    "board": (0, -0.07, 0.0, 1.9, 1.5, "#FFF6E5"),
    "photo_rueck": (0, -0.058, 0.27, 0.36, 0.2, "#DCCBAA"),   # Rueckseite des Fotos (bewegung text): Schrift ohne Schild
    "robot": (0, -0.414, 0.52, 0.92, 0.64, "#16252F"),   # Bildschirm der Figur robot (stadt_roboter.py): helle Schrift, kein Schild
}


HAUSNUMMER_ORT = (0, -0.14, 1.45, 0.66, 0.62, "#FFF6E5")   # ein oder zwei Zeichen an der geschlossenen Tuer: grosse Tafel


def aufschrift_ort(req, text):
    """Eintrag aus AUFSCHRIFT_ORT; eine kurze Hausnummer an der geschlossenen Tuer bekommt die grosse Tafel."""
    return HAUSNUMMER_ORT if req == "door_closed" and 0 < len(text.lstrip("~=")) <= 2 else AUFSCHRIFT_ORT[req]


HANDSCHRIFT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "hand", "GochiHand-Regular.ttf")   # OFL, only for letters


def _textkurve(text, farbe, font=None):
    """Schriftobjekt-Daten in SCHILDSCHRIFT, sonst in der Schrift des Auftrags."""
    c = bpy.data.curves.new("t", "FONT")
    c.body, c.size, c.align_x, c.align_y, c.space_line = text, 1.0, "CENTER", "CENTER", 0.95
    for pfad in (os.path.join(bpy.utils.system_resource("DATAFILES", path="fonts"), SCHILDSCHRIFT), font):
        try:
            c.font = bpy.data.fonts.load(pfad, check_existing=True)
            break
        except (RuntimeError, TypeError):
            print(f"WARNUNG stadt: Schrift nicht ladbar: {os.path.basename(str(pfad))}", flush=True)
    c.materials.append(mat(farbe))
    return c


STRICH_FARBE, STRICH_UEBER, STRICH_DICKE = "#D81E26", 1.14, 0.19   # "=": Farbe, Laenge je Wortbreite, Dicke je Schildhoehe


def aufschrift(req, text, font=None, rand=None):
    """Schild mit Text vorn am Requisit (Blick nach -y). "~" vorn: in Leder eingeritzt, mit Kratzern. "=" vorn: rot durchgestrichen."""
    x, y, z, b, h, farbe = aufschrift_ort(req, text)
    ritz, durch = text.startswith("~"), text.startswith("=")
    text = text.lstrip("~=")
    tafel = req == "board"
    if tafel:
        text = "\n".join(tafel_zeilen(text))
    elif len(text) > {"list": 9, "robot": 6}.get(req, 12) and " " in text:   # zwei Zeilen
        mitte = min((i for i, c in enumerate(text) if c == " "), key=lambda i: abs(i - len(text) / 2))
        text = text[:mitte] + "\n" + text[mitte + 1:]
        if req != "robot":   # der Bildschirm ist schon hoch genug
            z, h = z + (0 if req == "photo_rueck" else h * 0.3), h * 1.6   # Rueckseite bleibt mittig
    if req not in ("robot", "photo_rueck"):
        kasten((x, y, z), (b, 0.025, h), "#C99A6B" if ritz else farbe, 0.012)
    if req == "robot":   # je Seite rund 7 Prozent Rand auf dem Bildschirm, mittig nach der Schrift selbst
        rand = 0.83
    c = _textkurve(text, "#3A1F14" if ritz else "@roboter" if req == "robot" else "#24140E", font)
    if req == "letter":
        c.font = bpy.data.fonts.load(HANDSCHRIFT, check_existing=True)
    o = _obj(c, (x, y - 0.018, z), rot=(math.pi / 2, 0, 0), name="text")
    bpy.context.view_layer.update()
    xs, ys = [p[0] for p in o.bound_box], [p[1] for p in o.bound_box]
    f = min(b * (rand or 0.9) / max(max(xs) - min(xs), 1e-3), h * 0.82 / max(max(ys) - min(ys), 1e-3))
    fx = f
    if rand:   # Innenabstand: auch die Schrift selbst mittig ausrichten, nicht nur ihren Vorschub
        x_t = x - (max(xs) + min(xs)) / 2 * f
        o.location = (x_t, y - 0.018, z)
    if tafel:   # schmalere Buchstaben, dafuer hoeher
        bb, hh, eng = TAFEL_SCHRIFT
        f = min(b * bb / (eng * max(max(xs) - min(xs), 1e-3)), h * hh / max(max(ys) - min(ys), 1e-3))
        fx = f * eng
    o.scale = (fx, f, f)
    for dx in () if ritz else (-0.012, 0.012):   # fett durch Versatz; curve.offset liesse die Buchstaben zulaufen
        _obj(c, ((x_t if rand else x) + dx * f, y - 0.018, z), (math.pi / 2, 0, 0), (fx, f, f), name="text")
    if durch:   # je Zeile ein leicht schraeger Strich vor der Schrift, etwas ueber die Wortbreite hinaus
        breite, zeilen = (max(xs) - min(xs)) * f * STRICH_UEBER, text.count("\n") + 1
        for n in range(zeilen):
            hoch = z + ((zeilen - 1) / 2 - n) * 0.95 * f
            kasten((x, y - 0.03, hoch), (breite, 0.01, h * STRICH_DICKE / zeilen ** 0.5), STRICH_FARBE, 0.0,
                   rot=(0, -math.atan2(h * 0.3 / zeilen, breite), 0))
    if ritz:   # Kratzer quer durch die Schrift
        r = random.Random(len(text))
        for _ in range(5):
            u, v = x + r.uniform(-0.45, 0.4) * b, z + r.uniform(-0.38, 0.38) * h
            strang((u, y - 0.022, v), (u + r.uniform(0.06, 0.16) * b, y - 0.022, v + r.uniform(-0.14, 0.14) * h), 0.0022, "#FFF0D8")


def req_coat():
    """Kleiner Kindermantel am Garderobenstaender, der auf dem Boden steht."""
    kegel((0, 0.09, 0.03), 0.24, 0.06, "#6B4A30", seg=20)
    kegel((0, 0.09, 0.49), 0.032, 0.94, "#8A5A36")
    kugel((0, 0.09, 0.98), (0.05, 0.05, 0.05), "#8A5A36", seg=10)
    kasten((0, 0.03, 0.8), (0.07, 0.12, 0.05), "#8A5A36", 0.01)
    kugel((0, -0.03, 0.8), (0.035, 0.035, 0.035), "#D9B36A", seg=8)
    kasten((0, 0, 0.72), (0.2, 0.09, 0.08), "#B03A2E", 0.03)
    kasten((0, 0, 0.42), (0.38, 0.1, 0.56), "#D9483B", 0.05)
    for s in (-1, 1):
        kasten((s * 0.24, 0, 0.45), (0.12, 0.09, 0.46), "#D9483B", 0.04, rot=(0, -s * 0.22, 0))
    for z in (0.56, 0.43, 0.3):
        kugel((0, -0.06, z), (0.028, 0.02, 0.028), "#F2C14E", seg=8)


def req_shoe():
    """Ein einzelner kleiner Schuh, Spitze zur Seite."""
    kasten((0, 0, 0.025), (0.4, 0.2, 0.05), "#FFF6E5", 0.015)
    kasten((0.02, 0, 0.09), (0.36, 0.18, 0.09), "#2F9C95", 0.04)
    kasten((-0.08, 0, 0.16), (0.18, 0.17, 0.08), "#2F9C95", 0.03)
    for x in (0.03, 0.09):
        kasten((x, 0, 0.14), (0.03, 0.14, 0.02), "#FFFFFF", 0.005)


def req_poster():
    """Aushang: helles Blatt, oben die Aufschrift (aufschrift("poster")), darunter ein gezeichnetes Kindergesicht aus Klotzen."""
    kasten((0, 0, 0.45), (0.66, 0.03, 0.9), "#FBF6E8", 0.01)
    kasten((0, -0.02, 0.33), (0.36, 0.01, 0.34), "#F2C29C", 0.02)
    kasten((0, -0.025, 0.52), (0.42, 0.012, 0.11), "#7A4526", 0.02)
    for s in (-1, 1):
        kasten((s * 0.2, -0.025, 0.42), (0.06, 0.012, 0.16), "#7A4526", 0.01)
        kasten((s * 0.08, -0.028, 0.35), (0.06, 0.006, 0.07), "#3B2A26", 0.0)
    kasten((0, -0.028, 0.23), (0.13, 0.006, 0.025), "#3B2A26", 0.0)
    kasten((0, -0.02, 0.1), (0.46, 0.01, 0.08), "#E4572E", 0.01)
    for s in (-1, 1):
        kugel((s * 0.28, -0.02, 0.86), (0.028, 0.02, 0.028), "#D9363E", seg=8)


REQ_BAUER = {n: globals()["req_" + n] for n in ("list", "collar", "door_open", "door_closed", "key", "letter", "lantern", "mirror", "photo",
                                                "box", "bell", "cake", "phone", "sofa", "gift", "cup", "board", "calendar", "coat", "shoe", "poster", "jar", "pen")}
GROSS = ("door_open", "door_closed", "sofa", "board")   # stehen am Platz, werden nie in der Pfote gehalten


# ---------- Handlungen: Halsbandreihen, Schild mit zwei Zeilen, Schluessel, Halsband am Hals, Glockengestell ----------
SCHILD = (0.64, 0.36, 0.17)                  # Breite, Hoehe, Mitte (z) des Schilds mit zwei Zeilen
SCHILD_Y = -0.131                            # knapp vor der Schrift: hier laeuft die Schluesselspitze
ZEILE = {"oben": 0.085, "unten": -0.085}     # Zeilenmitte ab Schildmitte
SCHRIFT_H, SCHRIFT_B = 0.155, 0.602          # Schriftgrad; Vorschub je Zeichen (Festbreite)
KRATZ_X = 0.285
KRATZ_Z = (0.0, 0.018, -0.028, 0.036, -0.04, 0.028)   # Hoehe der Umkehrpunkte: der erste Strich geht mitten durch den Namen
REIHE_X, FACH = 1.9, ((-1.5, 0.25), (-1.05, 0.88))   # Abstand der Namensgruppen; je Fach (Tiefe, Hoehe)
SCHLUESSEL, GRIFF = 1.1, 0.43                # Groesse; Abstand Spitze bis Pfote bei Groesse 1
GESTELL_Z, GLOCKE_GR = 3.2, 2.1              # Aufhaengung und Groesse der Glocke im Gestell


def kratz_punkt(j):
    """Umkehrpunkt j des Zickzacks quer durch die obere Zeile, ab Schildmitte."""
    return KRATZ_X * (1 if j % 2 else -1), ZEILE["oben"] + KRATZ_Z[j]


def kratz_weg(p):
    """Fortschritt 0-1 -> (x, z der Spitze ab Schildmitte, [Anteil je Strich])."""
    n = len(KRATZ_Z) - 1
    q = min(1.0, max(0.0, p)) * n
    j = min(n - 1, int(q))
    (x0, z0), (x1, z1), u = kratz_punkt(j), kratz_punkt(j + 1), q - j
    return x0 + (x1 - x0) * u, z0 + (z1 - z0) * u, [min(1.0, max(0.0, q - k)) for k in range(n)]


def schreib_weg(p, n):
    """Fortschritt 0-1 bei n Buchstaben -> (x, z der Spitze ab Schildmitte, Zahl der fertigen Buchstaben)."""
    q = min(1.0, max(0.0, p)) * n
    j = min(n - 1, int(q))
    u, schritt = q - j, SCHRIFT_H * SCHRIFT_B
    return (j - (n - 1) / 2 + 0.7 * (u - 0.5)) * schritt, ZEILE["unten"] + 0.055 * math.cos(u * 3 * math.pi), min(n, int(q + 0.3))


def _in(ort, eltern=None, skala=None):
    """Alles Folgende haengt an diesem Punkt."""
    AKT["wurzel"] = leer(ort, eltern, skala=skala)
    return AKT["wurzel"]


def halsbaender(namen, font=None):
    """Je Name eine Gruppe nebeneinander, darin zwei Halsbaender je Fach, das hintere Fach hoeher."""
    wurzel, gruppen = AKT["wurzel"], list(dict.fromkeys(namen))
    for g, name in enumerate(gruppen):
        x, n = (g - (len(gruppen) - 1) / 2) * REIHE_X, min(namen.count(name), 2 * len(FACH))
        for j in range(n):
            (y, z), voll = FACH[j // 2], 2 * (j // 2) + 1 < n
            if j % 2 == 0:
                kasten((x, y + 0.05, z / 2), (1.3, 0.42, z), "#B5835A", 0.03, wurzel)
            _in((x + (0.31 * (1 if j % 2 else -1) if voll else 0.0), y, z + 0.01), wurzel)
            REQ_BAUER["collar"]()
            aufschrift("collar", name, font)
    AKT["wurzel"] = wurzel


def schild_zwei(oben, unten="", font=None, ring=True):
    """Halsband mit grossem Lederschild. Rueckgabe: {"striche": [Strich], "buchstaben": [[Objekt]]}, gebaut ist der fertige Zustand."""
    wurzel, (b, h, zm) = AKT["wurzel"], SCHILD
    if ring:
        _in((0, 0, 0.2), wurzel)
        REQ_BAUER["collar"]()
        AKT["wurzel"] = wurzel
    kasten((0, -0.11, zm), (b, 0.025, h), "#C99A6B", 0.012)

    def zeile(text, wo):
        out, gr = [], min(SCHRIFT_H, b * 0.92 / (SCHRIFT_B * max(1, len(text))))
        for i, z in enumerate(text):
            c = _textkurve(z, "#3A1F14", font)
            x, teile = (i - (len(text) - 1) / 2) * gr * SCHRIFT_B, []
            for dx in (0.0, -0.012, 0.012):   # fett durch Versatz wie in aufschrift
                teile.append(_obj(c, (x + dx * gr, -0.128, zm + ZEILE[wo]), (math.pi / 2, 0, 0), (gr, gr, gr), name="text"))
            out.append(teile)
        return out
    zeile(oben, "oben")
    striche = []
    for j in range(len(KRATZ_Z) - 1):
        (x0, z0), (x1, z1) = kratz_punkt(j), kratz_punkt(j + 1)
        s = leer((x0, SCHILD_Y, zm + z0), rot=(0, -math.atan2(z1 - z0, x1 - x0), 0))
        lang = math.hypot(x1 - x0, z1 - z0)
        striche.append((s, kasten((lang / 2, 0, 0), (lang, 0.006, 0.013), "#FFF0D8", 0.0, s)))
    return {"striche": striche, "buchstaben": zeile(unten, "unten")}


def stelle_schild(teile, anteile, fertig):
    """Kratzstriche bis zu ihrem Anteil und die ersten `fertig` Buchstaben zeigen."""
    for (wurzel, strich), a in zip(teile["striche"], anteile):
        wurzel.scale = (max(a, 0.001), 1, 1)
        strich.hide_render = a <= 0
    for i, objekte in enumerate(teile["buchstaben"]):
        for o in objekte:
            o.hide_render = i >= fertig


def schluesselhand(fell):
    """Schluessel, Spitze im Ursprung, Griff nach oben. Rueckgabe: Pfote und Arm (nur zu sehen, wenn keine Figur ihn haelt)."""
    wurzel, k = AKT["wurzel"], SCHLUESSEL
    AKT["wurzel"] = leer((-0.16 * k, 0, 0.3 * k), rot=(0, math.pi / 2, 0), skala=(k, k, k))
    REQ_BAUER["key"]()
    AKT["wurzel"] = wurzel
    return [kugel((0, 0, GRIFF * k + 0.03), (0.13, 0.13, 0.125), fell), kugel((0.03, 0, GRIFF * k + 0.55), (0.115, 0.125, 0.55), fell)]


def halsband(oben="", unten="", font=None):
    """Halsband fuer den Hals einer Figur der Groesse 1, Mitte im Ursprung. Rueckgabe: (Wurzel, Anhaenger)."""
    wurzel = AKT["wurzel"]
    bogen((0, 0, 0), 0.31, 0.05, 0, 360, "#D9363E", rot=(math.pi / 2, 0, 0))
    for a in range(0, 360, 45):
        w = math.radians(a + 22.5)
        kugel((0.35 * math.cos(w), 0.35 * math.sin(w), 0.0), (0.024, 0.024, 0.024), "#FFF2DC", seg=8)
    haenger = leer((0, -0.36, -0.03), wurzel)
    if oben or unten:
        _in((0, 0.05, -0.24), haenger, (0.68, 0.68, 0.68))
        schild_zwei(oben, unten, font, ring=False)
    else:
        kugel((0, -0.02, -0.06), (0.07, 0.04, 0.07), "#F2C14E", haenger)
    AKT["wurzel"] = wurzel
    return wurzel, haenger


def glockengestell():
    """Glocke zwischen zwei Pfosten. Rueckgabe: Drehpunkt, sie schwingt um dessen y-Achse."""
    wurzel = AKT["wurzel"]
    for s in (-1, 1):
        kasten((s * 1.12, 0, 1.7), (0.18, 0.2, 3.4), "#8A5A36", 0.03)
        kasten((s * 1.12, 0, 0.1), (0.5, 0.6, 0.2), "#B9AFA4", 0.04)
    kasten((0, 0, GESTELL_Z + 0.14), (2.7, 0.24, 0.22), "#8A5A36", 0.03)
    dreh = _in((0, 0, GESTELL_Z), wurzel)
    _in((0, 0, -0.63 * GLOCKE_GR), dreh, (GLOCKE_GR,) * 3)
    REQ_BAUER["bell"]()
    AKT["wurzel"] = wurzel
    return dreh


def laterne_an(figur_wurzel):
    """Laterne in der rechten Pfote (Haltung "hold"), haengt an der Figur."""
    _in((0.47, -0.62, 0.73), figur_wurzel, (0.9, 0.9, 0.9))
    REQ_BAUER["lantern"]()
