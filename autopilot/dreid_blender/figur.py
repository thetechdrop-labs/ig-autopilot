"""Blender-Szene `figur` (Story): Figuren aus Grundformen (Kugelkopf, Kloetzchenkoerper, Punktaugen, Strichmund) in Sets aus
einfachen Kaesten (Clay-Look). Kaum Animation, Schnitt (neue Kamera) je Satz nach den Wortzeiten der Stimme.
Aufruf: blender -b --factory-startup --python figur.py -- job.json
Job-Segmente: set, figuren, woerter, start, dauer (siehe autopilot/dreid.py job_aus)."""
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mg  # noqa: E402
from mg import bpy, lin  # noqa: E402

if bpy is not None:
    import bmesh
    from mathutils import Matrix, Vector

SETS = ("apartment", "kitchen", "supermarket", "checkout", "sofa", "car", "bedroom", "restaurant")
STANDARD_SET = "apartment"
KOERPER = {"you": "#F4806B", "partner": "#5BA8D9", "friend": "#8FCB7A", "cashier": "#E8C24A", "neighbor": "#B38BD9",
           "waiter": "#F0EDE4", "parent": "#E59AB8"}
HAUT = {"you": "#F3CBA7", "partner": "#D9A27C", "friend": "#F6D6B8", "cashier": "#C98F6A", "neighbor": "#EFC6A0",
        "waiter": "#E3B48F", "parent": "#F0CFAE"}
PERSONAL = ("cashier", "waiter")     # stehen hinter Tresen/Kasse
MIN_SCHNITT, MAX_SCHNITT = 1.3, 4.4  # Sekunden je Einstellung
# Kamera-Einstellungen: (Abstand, Gieren, Hoehe, Zielhoehe, Schiebung vertikal, Linse)
KAMERAS = [(9.4, 0.0, 1.9, 1.25, 0.23, 45), (6.6, 0.0, 1.7, 1.55, 0.23, 45), (8.6, 0.38, 2.1, 1.25, 0.23, 45),
           (8.6, -0.38, 1.7, 1.25, 0.23, 45), (7.6, 0.0, 3.4, 1.0, 0.23, 45), (7.0, 0.30, 1.4, 1.6, 0.23, 45)]
KAMERA_FOLGE = (0, 1, 2, 1, 3, 4, 5, 0, 2, 3, 1, 5)
_AKT = {"col": None, "wurzel": None}
_MAT = {}


# ---------- Hilfen ----------
def matte(hexf, rau=0.9, glut=None):
    k = (hexf, rau, glut)
    if k in _MAT:
        return _MAT[k]
    m = bpy.data.materials.new(f"m{len(_MAT)}")
    m.use_nodes = True
    p = m.node_tree.nodes.get("Principled BSDF")
    p.inputs["Base Color"].default_value = lin(hexf)
    p.inputs["Roughness"].default_value = rau
    try:
        p.inputs["Specular IOR Level"].default_value = 0.15
    except KeyError:
        pass
    if glut:
        p.inputs["Emission Color"].default_value = lin(glut)
        p.inputs["Emission Strength"].default_value = 3.0
    m.diffuse_color = lin(hexf)    # Workbench
    m.roughness = rau
    m.metallic = 0.0
    _MAT[k] = m
    return m


def _objekt(name, bm, mat, pos, rot, eltern, glatt=True):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    if glatt:
        for p in me.polygons:
            p.use_smooth = True
    me.materials.append(mat)
    o = bpy.data.objects.new(name, me)
    _AKT["col"].objects.link(o)
    o.location = pos
    if rot:
        o.rotation_euler = rot
    o.parent = eltern if eltern is not None else _AKT["wurzel"]
    return o


def bx(name, groesse, pos, hexf, bevel=0.05, rot=None, eltern=None, rau=0.9, glut=None):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Diagonal((groesse[0], groesse[1], groesse[2], 1.0)))
    o = _objekt(name, bm, matte(hexf, rau, glut), pos, rot, eltern)
    if bevel:
        b = o.modifiers.new("b", "BEVEL")
        b.width = min(bevel, min(groesse) * 0.45)
        b.segments = 3
        b.harden_normals = True
    return o


def kug(name, r, pos, hexf, skala=None, eltern=None, rau=0.9, glut=None, seg=20):
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=seg // 2, radius=r)
    o = _objekt(name, bm, matte(hexf, rau, glut), pos, None, eltern)
    if skala:
        o.scale = skala
    return o


def zyl(name, r, h, pos, hexf, rot=None, eltern=None, rau=0.9, glut=None, seg=24, r2=None):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=seg, radius1=r, radius2=r if r2 is None else r2, depth=h)
    return _objekt(name, bm, matte(hexf, rau, glut), pos, rot, eltern)


def ring(name, r, dicke, pos, hexf, rot=None, eltern=None):
    bm = bmesh.new()
    n, m = 28, 10
    verts = [[bm.verts.new(((r + dicke * math.cos(b * 2 * math.pi / m)) * math.cos(a * 2 * math.pi / n),
                            (r + dicke * math.cos(b * 2 * math.pi / m)) * math.sin(a * 2 * math.pi / n),
                            dicke * math.sin(b * 2 * math.pi / m))) for b in range(m)] for a in range(n)]
    for a in range(n):
        for b in range(m):
            bm.faces.new((verts[a][b], verts[(a + 1) % n][b], verts[(a + 1) % n][(b + 1) % m], verts[a][(b + 1) % m]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return _objekt(name, bm, matte(hexf), pos, rot, eltern)


def leer(name, pos, eltern=None, rot=None):
    o = bpy.data.objects.new(name, None)
    _AKT["col"].objects.link(o)
    o.location = pos
    if rot:
        o.rotation_euler = rot
    o.parent = eltern if eltern is not None else _AKT["wurzel"]
    return o


# ---------- Sets ----------
def raum(wand, boden, wand2=None):
    bx("boden", (15, 22, 0.3), (0, -4.0, -0.15), boden, 0.02)
    bx("rueckwand", (15, 0.4, 14), (0, 3.2, 7.0), wand, 0.02)
    for sx in (-1, 1):
        bx("seitenwand", (0.4, 22, 14), (sx * 4.8, -4.0, 7.0), wand2 or wand, 0.02)
    bx("leiste", (15, 0.12, 0.35), (0, 2.96, 0.175), "#FFFFFF", 0.02, rau=0.8)


def fenster(x, z=2.6, breite=1.7, hoehe=2.0, himmel="#9ED3F5", rahmen="#FFF6E5"):
    bx("fensterrahmen", (breite + 0.25, 0.12, hoehe + 0.25), (x, 2.93, z), rahmen, 0.04)
    bx("scheibe", (breite, 0.06, hoehe), (x, 2.86, z), himmel, 0.0, rau=0.3)
    bx("kreuz_v", (0.09, 0.1, hoehe), (x, 2.84, z), rahmen, 0.01)
    bx("kreuz_h", (breite, 0.1, 0.09), (x, 2.84, z), rahmen, 0.01)


def pflanze(x, y, h=1.1):
    zyl("topf", 0.38, 0.55, (x, y, 0.275), "#C9694A", r2=0.3)
    for i, (dx, dy, dz, r) in enumerate(((0, 0, 0.0, 0.38), (0.22, 0.1, 0.35, 0.3), (-0.2, -0.05, 0.4, 0.3), (0.0, 0.1, 0.75, 0.27))):
        kug(f"blatt{i}", r, (x + dx, y + dy, 0.85 + dz * h), "#6FB86A" if i % 2 else "#58A65C")


def stehlampe(x, y):
    zyl("fuss", 0.3, 0.06, (x, y, 0.03), "#444A57")
    zyl("stange", 0.04, 3.0, (x, y, 1.5), "#444A57")
    zyl("schirm", 0.36, 0.5, (x, y, 3.0), "#FFE9A8", r2=0.22, glut="#FFD27A")


def bild(x, z, b, h, hexf, y=2.94):
    bx("bildrahmen", (b + 0.16, 0.08, h + 0.16), (x, y, z), "#F6F1E7", 0.03)
    bx("bild", (b, 0.06, h), (x, y - 0.04, z), hexf, 0.0)


def set_apartment():
    raum("#F2D7B6", "#C99A6B")
    fenster(-1.7)
    bild(1.9, 3.1, 0.9, 1.2, "#E9695B")
    bild(3.3, 2.7, 0.6, 0.8, "#5BA8D9")
    bx("teppich", (5.2, 3.8, 0.05), (0, -0.2, 0.02), "#7FB3A8", 0.02)
    pflanze(3.5, 2.2)
    stehlampe(-3.7, 2.3)
    bx("kommode", (2.2, 0.8, 1.0), (-2.6, 2.5, 0.5), "#B5835A", 0.05)
    kug("vase", 0.2, (-2.6, 2.5, 1.2), "#E8C24A", (1, 1, 1.4))


def set_kitchen():
    raum("#8CC9C2", "#EDEDE6")
    bx("theke", (6.2, 0.95, 1.0), (0.9, 2.45, 0.5), "#F7F3EA", 0.04)
    bx("platte", (6.3, 1.05, 0.1), (0.9, 2.45, 1.05), "#B9885C", 0.03)
    bx("kuehlschrank", (1.4, 1.2, 3.1), (-3.5, 2.3, 1.55), "#E8EEF2", 0.08)
    bx("kuehl_griff", (0.08, 0.1, 0.9), (-2.85, 1.68, 1.9), "#9AA3AB", 0.02)
    bx("oberschrank", (4.4, 0.7, 1.2), (1.5, 2.75, 3.9), "#F2B84B", 0.05)
    for sx in (-1, 1):
        bx("tuer_griff", (0.06, 0.08, 0.4), (1.5 + sx * 1.1, 2.37, 3.9), "#7A5A2B", 0.01)
    zyl("topf", 0.38, 0.5, (0.9, 2.3, 1.35), "#9AA3AB")
    zyl("topf_deckel", 0.4, 0.06, (0.9, 2.3, 1.63), "#7D858D")
    bx("brett", (1.2, 0.7, 0.07), (2.6, 2.3, 1.13), "#E6C48A", 0.02)
    kug("tomate", 0.17, (2.4, 2.3, 1.32), "#E5483B")
    kug("zitrone", 0.15, (2.85, 2.25, 1.3), "#F2D244", (1.2, 1, 1))
    fenster(-1.0, z=3.0, breite=1.1, hoehe=1.1)


def set_supermarket():
    raum("#F6E7C8", "#CFCFD6")
    rnd = random.Random(7)
    farben = ["#E5483B", "#F2D244", "#5BA8D9", "#8FCB7A", "#F2A65A", "#B38BD9", "#FFFFFF"]
    for sx in (-1, 1):
        bx("regal", (3.6, 0.8, 3.6), (sx * 2.1, 2.55, 1.8), "#4F7CAC", 0.05)
        for r in range(4):
            bx("brett", (3.5, 0.9, 0.08), (sx * 2.1, 2.5, 0.35 + r * 0.9), "#E7EEF5", 0.02)
            for c in range(6):
                bx("ware", (0.38, 0.3, rnd.choice((0.45, 0.55, 0.6, 0.7))), (sx * 2.1 - 1.4 + c * 0.56, 2.28, 0.4 + r * 0.9 + 0.2), rnd.choice(farben), 0.04)
    bx("schild", (3.0, 0.16, 0.8), (0, 2.8, 4.6), "#E85D4A", 0.06)
    bx("schild_streifen", (2.6, 0.18, 0.2), (0, 2.78, 4.6), "#FFF6E5", 0.03)
    # Einkaufswagen
    bx("wagenkorb", (1.3, 0.9, 0.7), (3.0, -0.4, 1.15), "#C3C9D3", 0.05, rau=0.5)
    bx("wagengriff", (1.3, 0.08, 0.08), (3.0, -0.9, 1.7), "#444A57", 0.02)
    for dx in (-0.5, 0.5):
        for dy in (-0.25, 0.25):
            kug("rad", 0.12, (3.0 + dx, -0.4 + dy, 0.14), "#2F3340")
    for i, c in enumerate(("#E5483B", "#F2D244", "#8FCB7A")):
        bx("im_wagen", (0.35, 0.3, 0.38), (2.6 + i * 0.4, -0.4, 1.7), c, 0.04)


def set_checkout():
    raum("#BFD7EA", "#8B8FA3")
    bx("band_korpus", (5.0, 1.0, 0.9), (-0.3, 1.4, 0.45), "#3A3D4A", 0.05)
    bx("band", (4.9, 0.85, 0.08), (-0.3, 1.4, 0.94), "#1E2029", 0.02)
    bx("kasse_korpus", (1.5, 1.2, 0.95), (3.0, 1.5, 0.475), "#E6E9EE", 0.05)
    bx("kasse_schirm", (0.9, 0.12, 0.7), (3.0, 1.35, 1.6), "#2D3140", 0.04, rot=(-0.35, 0, 0))
    bx("kasse_schirm_flaeche", (0.75, 0.04, 0.55), (3.0, 1.29, 1.6), "#7FD6C4", 0.0, rot=(-0.35, 0, 0), glut="#7FD6C4")
    for i, c in enumerate(("#E5483B", "#F2D244", "#5BA8D9", "#8FCB7A")):
        bx("ware", (0.4, 0.35, 0.3 + 0.07 * i), (-2.1 + i * 0.75, 1.4, 1.1 + 0.035 * i), c, 0.05)
    zyl("lampe_stange", 0.05, 4.2, (-2.9, 2.6, 2.1), "#444A57")
    bx("lampe_schild", (1.0, 0.16, 0.9), (-2.9, 2.5, 4.3), "#F2D244", 0.06, glut="#F2A65A")
    bx("tafel", (3.4, 0.12, 0.7), (0.6, 2.8, 4.4), "#4F7CAC", 0.05)
    bx("trenner", (0.1, 0.9, 0.7), (-2.4, 1.4, 1.3), "#B8BCC4", 0.02)


def set_sofa():
    raum("#E8B4B8", "#6B8FB3")
    bx("sofa_sitz", (4.4, 1.5, 0.7), (0, 1.8, 0.35), "#6D83C7", 0.12)
    bx("sofa_lehne", (4.4, 0.55, 1.5), (0, 2.45, 1.15), "#6D83C7", 0.14)
    for sx in (-1, 1):
        bx("sofa_arm", (0.55, 1.6, 1.15), (sx * 2.2, 1.8, 0.575), "#5B71B5", 0.14)
        bx("kissen", (1.75, 1.05, 0.28), (sx * 1.0, 1.75, 0.84), "#8397DC", 0.12)
    bx("kissen_deko", (0.7, 0.3, 0.7), (-1.7, 2.0, 1.3), "#F2D244", 0.1, rot=(0, 0, 0.3))
    bx("tisch", (2.4, 1.1, 0.5), (0, -1.3, 0.25), "#C48B5A", 0.05)
    zyl("tasse", 0.13, 0.2, (0.5, -1.3, 0.6), "#FFFFFF")
    bild(-1.2, 3.8, 1.8, 1.2, "#8FCB7A")
    bild(1.4, 3.6, 1.0, 1.4, "#F2A65A")
    stehlampe(3.7, 2.4)
    pflanze(-3.8, 2.3)


def set_car():
    raum("#BDE3F7", "#4B4E5C")
    bx("strassenstreifen", (0.4, 22, 0.02), (0, -4, 0.01), "#FFFFFF", 0.0)
    bx("autoboden", (4.8, 4.6, 0.2), (0, 0.6, 0.35), "#2E3140", 0.03)
    for sx in (-1, 1):
        bx("tuer", (0.25, 4.6, 1.15), (sx * 2.4, 0.6, 0.75), "#E5604D", 0.08)
        bx("saeule", (0.25, 0.3, 2.1), (sx * 2.4, 2.4, 1.45), "#E5604D", 0.06)
        bx("saeule_v", (0.25, 0.3, 2.0), (sx * 2.4, -1.3, 1.4), "#E5604D", 0.06)
        bx("spiegel", (0.3, 0.3, 0.2), (sx * 2.7, -1.0, 1.5), "#E5604D", 0.05)
    bx("armaturenbrett", (4.8, 0.9, 0.85), (0, -1.3, 1.0), "#3B3F52", 0.1)
    bx("anzeige", (1.0, 0.1, 0.5), (0.2, -1.78, 1.55), "#7FD6C4", 0.04, glut="#7FD6C4")
    ring("lenkrad", 0.42, 0.06, (-0.95, -1.05, 1.5), "#22242F", rot=(-0.9, 0, 0))
    bx("lenkstange", (0.09, 0.09, 0.5), (-0.95, -1.15, 1.3), "#22242F", 0.02, rot=(-0.9, 0, 0))
    for sx in (-1, 1):
        bx("sitz", (1.35, 0.5, 1.6), (sx * 1.0, 2.0, 1.15), "#B8B1A6", 0.14, rot=(-0.12, 0, 0))
        bx("kopfstuetze", (0.6, 0.25, 0.4), (sx * 1.0, 2.1, 2.1), "#B8B1A6", 0.08)
    bx("dach_vorn", (4.8, 0.3, 0.3), (0, -1.3, 3.4), "#E5604D", 0.05)
    kug("sonne", 0.8, (3.0, 3.0, 6.2), "#FFE79A", glut="#FFE79A")


def set_bedroom():
    raum("#C9B8E8", "#B98E6A")
    bx("bett_rahmen", (4.6, 3.4, 0.6), (0, 1.4, 0.3), "#8B5E3C", 0.06)
    bx("matratze", (4.4, 3.3, 0.4), (0, 1.45, 0.78), "#F7F4EF", 0.14)
    bx("kopfteil", (4.8, 0.3, 2.0), (0, 3.0, 1.0), "#8B5E3C", 0.1)
    for sx in (-1, 1):
        bx("kissen", (1.6, 0.8, 0.35), (sx * 1.05, 2.55, 1.15), "#FFFFFF", 0.14)
    bx("decke", (4.5, 1.9, 0.38), (0, 0.55, 1.0), "#E4746B", 0.15)
    bx("decke_rand", (4.55, 0.4, 0.2), (0, 1.5, 1.22), "#F7F4EF", 0.07)
    bx("nachttisch", (1.0, 0.9, 0.9), (3.5, 2.5, 0.45), "#B5835A", 0.05)
    zyl("nl_fuss", 0.1, 0.35, (3.5, 2.5, 1.1), "#444A57")
    kug("nl_schirm", 0.3, (3.5, 2.5, 1.5), "#FFE9A8", glut="#FFD27A")
    fenster(-2.7, z=3.2, breite=1.3, hoehe=1.6, himmel="#33407A")
    kug("mond", 0.28, (-2.7, 2.75, 3.4), "#FFF3C4", glut="#FFF3C4")


def set_restaurant():
    raum("#7A2E3B", "#3B2A2F", wand2="#6A2632")
    zyl("tisch_fuss", 0.12, 1.0, (0, -0.6, 0.5), "#2B2020")
    zyl("tisch_platte", 1.7, 0.1, (0, -0.6, 1.05), "#E9E2D3")
    zyl("decke_tisch", 1.74, 0.03, (0, -0.6, 1.1), "#FFFFFF", seg=28)
    zyl("kerze", 0.07, 0.45, (0, -0.6, 1.35), "#FFF6E5")
    kug("flamme", 0.07, (0, -0.6, 1.65), "#FFD24A", (1, 1, 1.5), glut="#FFB347", seg=12)
    for sx in (-1, 1):
        zyl("teller", 0.38, 0.04, (sx * 0.8, -1.2, 1.14), "#FFFFFF")
        bx("stuhl_sitz", (1.1, 1.0, 0.15), (sx * 1.0, 1.7, 0.85), "#B5835A", 0.04)
        bx("stuhl_lehne", (1.1, 0.15, 1.5), (sx * 1.0, 2.3, 1.45), "#B5835A", 0.05)
        zyl("lampe_kabel", 0.02, 2.4, (sx * 1.8, 1.5, 5.8), "#222222")
        zyl("lampe", 0.55, 0.45, (sx * 1.8, 1.5, 4.5), "#F2B84B", r2=0.2, glut="#FFC66A")
    bild(0, 3.4, 2.4, 1.5, "#E8C24A")
    bx("fenster_streifen", (0.9, 0.1, 2.2), (-3.4, 2.9, 2.6), "#2E3A6B", 0.04)


SET_BAUER = {"apartment": set_apartment, "kitchen": set_kitchen, "supermarket": set_supermarket, "checkout": set_checkout,
             "sofa": set_sofa, "car": set_car, "bedroom": set_bedroom, "restaurant": set_restaurant}
# (Hoehe der Figurenwurzel, y der Figuren) fuer sitzende Szenen; sonst stehend (0, 0)
SITZ = {"sofa": (0.42, 1.45), "car": (0.5, 0.55), "bedroom": (0.5, 2.0), "restaurant": (0.38, 1.35)}


# ---------- Figuren ----------
def baue_figur(rolle, eltern, nr):
    koerper = KOERPER.get(rolle, "#BBBBBB")
    haut = HAUT.get(rolle, "#F3CBA7")
    w = leer(f"fig_{rolle}", (0, 0, 0), eltern)
    rumpf = bx("rumpf", (0.95, 0.6, 1.0), (0, 0, 1.05), koerper, 0.2, eltern=w)
    for sx in (-1, 1):
        bx("bein", (0.32, 0.34, 0.6), (sx * 0.2, 0, 0.3), "#3E4258", 0.08, eltern=w)
    kopf = leer("kopf", (0, 0, 1.92), w)
    kug("schaedel", 0.47, (0, 0, 0), haut, eltern=kopf, rau=0.8, seg=28)
    augen = [kug("auge", 0.058, (sx * 0.17, -0.425, 0.07), "#1B1B22", (1, 0.7, 1.15), eltern=kopf, rau=0.4, seg=12) for sx in (-1, 1)]
    for sx in (-1, 1):
        bx("braue", (0.13, 0.03, 0.03), (sx * 0.17, -0.43, 0.19), "#2A1F1B", 0.01, rot=(0, 0, sx * 0.12), eltern=kopf)
    mund = bx("mund", (0.17, 0.03, 0.03), (0, -0.445, -0.12), "#6B2B2B", 0.01, eltern=kopf)
    arme = []
    for sx in (-1, 1):
        sch = leer("schulter", (sx * 0.58, 0, 1.45), w)
        bx("arm", (0.2, 0.22, 0.72), (0, 0, -0.3), koerper, 0.08, eltern=sch)
        kug("hand", 0.12, (0, 0, -0.7), haut, eltern=sch, seg=12)
        sch.rotation_euler = (0, sx * 0.1, 0)
        arme.append(sch)
    f, art = {"you": ("#4A3126", "dutt"), "partner": ("#2F2A26", "kurz"), "friend": ("#C9774B", "stachel"),
              "cashier": ("#E8C24A", "muetze"), "neighbor": ("#8E8E96", "glatze"), "waiter": ("#1F1D22", "glatt"),
              "parent": ("#B8B1A6", "brille")}.get(rolle, ("#4A3126", "kurz"))
    if art in ("dutt", "kurz", "stachel", "glatt", "brille", "muetze"):
        kug("haar", 0.49, (0, 0.05, 0.23 if art == "muetze" else 0.2), "#D9453A" if art == "muetze" else f,
            (1.0, 1.0, 0.7 if art in ("dutt", "stachel", "muetze") else 0.62), eltern=kopf, seg=24)
    if art == "dutt":
        kug("dutt", 0.17, (0, 0.22, 0.52), f, eltern=kopf, seg=14)
    if art == "stachel":
        for i in range(5):
            zyl("stachel", 0.07, 0.3, ((i - 2) * 0.17, 0.0, 0.52 - abs(i - 2) * 0.05), f, r2=0.0, eltern=kopf, seg=8, rot=(0, (i - 2) * 0.28, 0))
    if art == "muetze":
        bx("schirm", (0.5, 0.35, 0.05), (0, -0.4, 0.3), "#D9453A", 0.02, eltern=kopf)
    if art == "glatze":
        bx("schnurrbart", (0.28, 0.05, 0.05), (0, -0.44, -0.07), f, 0.02, eltern=kopf)
        for sx in (-1, 1):
            kug("ohr_haar", 0.1, (sx * 0.43, 0.05, 0.1), f, eltern=kopf, seg=10)
    if art == "brille":
        for sx in (-1, 1):
            ring("brille", 0.075, 0.012, (sx * 0.17, -0.44, 0.07), "#22242F", rot=(math.pi / 2, 0, 0), eltern=kopf)
    if rolle == "waiter":
        for sx in (-1, 1):
            bx("fliege", (0.14, 0.04, 0.14), (sx * 0.1, -0.32, 1.52), "#22242F", 0.02, rot=(0, sx * 0.5, 0), eltern=w)
    if rolle == "cashier":
        bx("schuerze", (0.7, 0.04, 0.6), (0, -0.32, 0.85), "#FFFFFF", 0.04, eltern=w)
    return {"wurzel": w, "rumpf": rumpf, "kopf": kopf, "augen": augen, "mund": mund, "arme": arme, "rolle": rolle, "nr": nr}


def positionen(figuren, setname):
    """Liste (x, y, z, gieren) je Figur: Gruppe vorn, Personal (Kasse/Kellner) hinter dem Tresen."""
    sitz_z, sitz_y = SITZ.get(setname, (0.0, 0.0))
    personal = [i for i, r in enumerate(figuren) if r in PERSONAL and setname in ("checkout", "restaurant", "supermarket")]
    gruppe = [i for i in range(len(figuren)) if i not in personal]
    out = {}
    n = len(gruppe)
    xs = {1: [0.0], 2: [-0.95, 0.95], 3: [-1.4, 0.0, 1.4]}.get(n, [])
    for k, i in enumerate(gruppe):
        gier = 0.0 if n == 1 else (0.32 if k == 0 else -0.32 if k == n - 1 else 0.0)
        y = sitz_y + (0.35 if (n == 3 and k == 1) else 0.0)
        x = xs[k] - (0.5 if personal and setname == "checkout" else 0.0)
        if setname == "checkout":
            y = -1.2
        out[i] = (x, y, sitz_z, gier)
    for i in personal:
        out[i] = {"checkout": (1.0, 2.35, 0.0, 0.0), "restaurant": (2.2, 2.0, 0.0, -0.3)}.get(setname, (2.0, 1.2, 0.0, -0.3))
    return [out[i] for i in range(len(figuren))]


def aktualisiere_figur(f, t, pop, rms):
    nr = f["nr"]
    ph = t * 1.1 + nr * 1.7
    f["wurzel"].scale = (pop, pop, pop * (1.0 + 0.012 * math.sin(t * 1.9 + nr)))
    f["kopf"].rotation_euler = (0.03 * math.sin(ph * 0.9), 0.05 * math.sin(ph), 0.05 * math.sin(ph * 0.7 + 1.0))
    f["kopf"].location.z = 1.92 + 0.012 * math.sin(ph * 2.0) + 0.02 * rms
    p = (t + nr * 0.9) % 3.7
    b = math.sin((p - 3.4) / 0.14 * math.pi) if 3.4 <= p <= 3.54 else 0.0
    for a in f["augen"]:
        a.scale = (1.0, 0.7, 1.15 * max(0.12, 1.0 - 0.9 * b))
    for s, a in zip((-1, 1), f["arme"]):
        a.rotation_euler = (0.06 * math.sin(ph * 1.3 + s), s * (0.1 + 0.02 * math.sin(ph * 0.8)), 0)


# ---------- Schnitt ----------
def schnitte(job):
    """Einstellungen [{t0, t1, seg, nr}]: Schnitt am Segmentbeginn und an Satzanfaengen (Wortzeiten der Stimme)."""
    segs = job["segs"]
    ende = max(job["dauer"], 1.0)
    out = []
    for si, s in enumerate(segs):
        t0 = 0.0 if si == 0 else s["start"]
        t1 = ende if si == len(segs) - 1 else segs[si + 1]["start"]
        punkte = [t0]
        ws = s.get("woerter") or []
        for i in range(1, len(ws)):
            if ws[i - 1][0].rstrip("\"')]").endswith((".", "!", "?")) and ws[i][1] - punkte[-1] >= MIN_SCHNITT and t1 - ws[i][1] >= MIN_SCHNITT:
                punkte.append(ws[i][1] - 0.04)
        fein = []
        for a, b in zip(punkte, punkte[1:] + [t1]):
            n = max(1, int(math.ceil((b - a) / MAX_SCHNITT)))
            fein += [a + (b - a) * k / n for k in range(n)]
        fein.append(t1)
        for k in range(len(fein) - 1):
            out.append({"t0": fein[k], "t1": fein[k + 1], "seg": si, "nr": k})
    return out


def baue_welt(sc):
    w = bpy.data.worlds.new("w")
    sc.world = w
    w.color = (0.93, 0.92, 0.9)
    w.use_nodes = True
    bg = w.node_tree.nodes.get("Background")
    bg.inputs["Color"].default_value = (0.93, 0.92, 0.9, 1.0)
    bg.inputs["Strength"].default_value = 0.9


def stelle_engine_ein(sc, engine):
    if engine.startswith("WORKBENCH"):
        sh = sc.display.shading
        sh.light = "STUDIO"
        sh.studio_light = "studio.sl"
        sh.color_type = "MATERIAL"
        sh.show_specular_highlight = False
        sh.show_cavity = True
        sh.cavity_type = "BOTH"
        sh.cavity_ridge_factor = 0.5
        sh.cavity_valley_factor = 0.8
        sc.view_settings.exposure = 1.3   # Studio-Licht ist dunkel, die Clay-Farben sollen frisch wirken
        sh.show_shadows = True
        sh.shadow_intensity = 0.4
        sh.show_object_outline = False
        sh.use_studiolight_view_rotation = False   # Licht fest in der Welt: kein Helligkeitswechsel bei Schwenks
        sc.display.render_aa = "8"
        sc.display.light_direction = (-0.4, -0.5, 0.75)
        sc.display.shadow_shift = 0.1
    elif engine.startswith("EEVEE"):
        ee = sc.eevee
        for a, v in (("use_gtao", True), ("gtao_distance", 0.6), ("use_shadows", True), ("use_raytracing", False),
                     ("shadow_ray_count", 1), ("shadow_step_count", 6), ("use_fast_gi", False)):
            try:
                setattr(ee, a, v)
            except (AttributeError, TypeError):
                pass
    sc.view_settings.view_transform = "Standard"


def main():
    job = mg.lade_job()
    engine = job.get("engine", "CYCLES").upper()
    sc = mg.basis(job, glow=False)
    baue_welt(sc)
    stelle_engine_ein(sc, engine)
    rms = mg.Rms(job.get("rms"), job.get("rms_hz", 60))
    fps = job["fps"]
    sonne = bpy.data.lights.new("sonne", "SUN")
    sonne.energy = 3.2
    sonne.angle = math.radians(18)
    so = bpy.data.objects.new("sonne", sonne)
    sc.collection.objects.link(so)
    so.rotation_euler = (math.radians(52), 0, math.radians(-28))
    cd = bpy.data.cameras.new("cam")
    cd.sensor_fit, cd.sensor_height, cd.clip_end = "VERTICAL", 36.0, 120
    cam = bpy.data.objects.new("cam", cd)
    sc.collection.objects.link(cam)
    sc.camera = cam
    inst, seg_inst = {}, []
    for si, s in enumerate(job["segs"]):
        if si > 0 and not s.get("set") and not s.get("figuren"):   # ohne Story-Felder (z. B. Schluss): wie das Segment davor
            seg_inst.append(seg_inst[-1])
            continue
        setname = s.get("set") if s.get("set") in SET_BAUER else STANDARD_SET
        figs = [r for r in (s.get("figuren") or []) if isinstance(r, str)][:3] or ["you"]
        key = (setname, tuple(figs))
        if key not in inst:
            col = bpy.data.collections.new(f"i{len(inst)}")
            sc.collection.children.link(col)
            _AKT["col"], _AKT["wurzel"] = col, None
            wurzel = leer("set", (len(inst) * 40.0, 0, 0), None)
            _AKT["wurzel"] = wurzel
            SET_BAUER[setname]()
            fl = []
            for nr, (r, (x, y, z, g)) in enumerate(zip(figs, positionen(figs, setname))):
                fg = baue_figur(r, wurzel, nr)
                fg["wurzel"].location = (x, y, z)
                fg["wurzel"].rotation_euler = (0, 0, g)
                fl.append(fg)
            inst[key] = {"col": col, "ox": wurzel.location.x, "figs": fl, "set": setname}
        seg_inst.append(inst[key])
    sch = schnitte(job)
    for i, s in enumerate(sch):
        s["kam"] = KAMERAS[KAMERA_FOLGE[i % len(KAMERA_FOLGE)]]
    glatt_rms = [0.0]

    def handler(szene, *_):
        t = szene.frame_current / fps
        i = 0
        for k, s in enumerate(sch):
            if s["t0"] <= t + 1e-6:
                i = k
        s = sch[i]
        ins = seg_inst[s["seg"]]
        for o in inst.values():
            o["col"].hide_render = o is not ins
        a, b = s["t0"], max(s["t1"], s["t0"] + 0.01)
        d, gier, hoehe, ziel_z, shift, lens = s["kam"]
        d *= 1.0 - 0.07 * min(1.0, max(0.0, (t - a) / (b - a)))
        pos = Vector((ins["ox"] + d * math.sin(gier), -d * math.cos(gier), hoehe))
        ziel = Vector((ins["ox"], 0.0, ziel_z))
        cam.location = pos
        cam.rotation_euler = (ziel - pos).to_track_quat("-Z", "Y").to_euler()
        cd.lens, cd.shift_y = lens, shift
        lt = t - job["segs"][s["seg"]]["start"] if s["nr"] == 0 else 9.0
        pop = 0.86 + 0.14 * min(1.4, mg.ease_out_back(lt / 0.32)) if lt < 0.32 else 1.0
        glatt_rms[0] = glatt_rms[0] * 0.5 + min(1.0, rms(t) * 1.1) * 0.5
        for f in ins["figs"]:
            aktualisiere_figur(f, t, pop, glatt_rms[0])
    bpy.app.handlers.frame_change_pre.append(handler)
    mg.rendere(job)


if bpy is not None and __name__ == "__main__":
    main()
