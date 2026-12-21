"""Hintergrund-Loop `desk`: Schreibtisch mit Laptop, Tasse, Notizbuch; Kamera schwenkt langsam hin und zurueck. Aufruf:
blender -b --factory-startup --python hg_desk.py -- --variante dunkel|hell --ausgabe DIR [--bilder 1,75,150]
Nahtlos: Kamerawinkel = A*sin(phase), Abstand = R + B*cos(phase) (je genau ein Zyklus pro Loop)."""
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hg_code as hc   # noqa: E402

bpy = hc.bpy
R_KAM, ELEV, AZ_AMP = 8.6, 40.0, 14.0
ZIEL = (0.0, 0.6, 0.9)


def pbr(name, hexf, rau=0.5, metall=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    p = m.node_tree.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = hc.lin(hexf)
    p.inputs["Roughness"].default_value = rau
    p.inputs["Metallic"].default_value = metall
    return m


def box(name, groesse, mat, pos, rot=(0, 0, 0), parent=None):
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=pos)
    o = bpy.context.active_object
    o.name = name
    o.scale = groesse
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    b = o.modifiers.new("b", "BEVEL")
    b.width, b.segments = 0.04, 3
    for p in o.data.polygons:
        p.use_smooth = True
    o.data.materials.append(mat)
    o.rotation_euler = tuple(math.radians(x) for x in rot)
    if parent:
        o.parent = parent
    return o


def baue_desk(opt):
    var = opt["variante"]
    d = var == "dunkel"
    bg = "#07080C" if d else "#EEF0F4"
    sc = hc.szene(opt, bg, glow=(0.6, 7, 0.6) if d else None)
    cam = hc.kamera(sc, lens=52, fstop=1.2 if True else None, fokus=R_KAM)
    cam.data.shift_y = 0.14
    tgt = bpy.data.objects.new("ziel", None)
    sc.collection.objects.link(tgt)
    tgt.location = ZIEL
    tc = cam.constraints.new("TRACK_TO")
    tc.target, tc.track_axis, tc.up_axis = tgt, "TRACK_NEGATIVE_Z", "UP_Y"

    tisch = pbr("tisch", "#14161C" if d else "#F7F7F9", 0.55)
    alu = pbr("alu", "#2A2D35" if d else "#D9DCE2", 0.35, 0.8)
    box("tisch", (600, 600, 0.4), tisch, (0, 200, -0.2))
    lap = box("laptop_basis", (3.4, 2.3, 0.13), alu, (0, -0.2, 0.065))
    hinge_y = 0.95
    ang = 18.0
    sch = box("laptop_schirm", (3.4, 0.09, 2.2), alu, (0, hinge_y + 1.1 * math.sin(math.radians(ang)), 0.13 + 1.1 * math.cos(math.radians(ang))),
              rot=(-ang, 0, 0))
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0, 0, 0), rotation=(math.radians(90), 0, 0))
    disp = bpy.context.active_object
    disp.name = "display"
    disp.scale = (3.2, 2.0, 1.0)
    disp.parent = sch
    disp.location = (0, -0.055, 0)
    disp.data.materials.append(hc.mat_em("disp", "#0A0E16" if d else "#FFFFFF", 1.0))
    # Code-Zeilen auf dem Display (Panel-Mesh, an den Schirm gehaengt)
    mats = hc.panel_mats(var)
    pn = hc.panel("dcode", 3.0, 1.9, random.Random(5), mats, True)
    pn.parent = sch
    pn.location = (0, -0.06, 0)
    pn.scale = (1, 1, 1)
    pn.rotation_euler = (0, 0, 0)
    # Tastaturflaeche und Trackpad
    tast = pbr("tast", "#0D0F14" if d else "#C9CDD6", 0.6)
    box("tastatur", (3.0, 1.0, 0.03), tast, (0, -0.45, 0.14))
    box("trackpad", (1.1, 0.6, 0.03), pbr("tp", "#1A1D24" if d else "#E4E7EC", 0.4), (0, -1.0, 0.14))
    # Tasse
    bpy.ops.mesh.primitive_cylinder_add(radius=0.42, depth=0.7, location=(2.9, 0.1, 0.35), vertices=48)
    tasse = bpy.context.active_object
    for p in tasse.data.polygons:
        p.use_smooth = True
    tasse.data.materials.append(pbr("tasse", "#3A3F4B" if d else "#FFFFFF", 0.3))
    # Notizbuch und Stift
    box("buch", (1.7, 2.2, 0.16), pbr("buch", "#1D2B45" if d else "#0071E3", 0.6), (-3.2, -0.4, 0.08), rot=(0, 0, 18))
    box("stift", (0.09, 1.5, 0.09), pbr("stift", "#8B5CFF" if d else "#1D1D1F", 0.4), (-2.1, -1.5, 0.05), rot=(0, 0, -28))
    # Pflanze (zwei Kugeln) und Lampe als Tiefenakzent
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.55, location=(4.4, 2.6, 0.9), segments=32, ring_count=16)
    pfl = bpy.context.active_object
    pfl.data.materials.append(pbr("pfl", "#1F6B4A" if d else "#7DBB8E", 0.7))
    lampe = hc.mat_em("lampe", "#27D3FF" if d else "#FFFFFF", 6.0 if d else 1.0)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.35, location=(-4.2, 3.4, 2.4), segments=24, ring_count=12)
    bpy.context.active_object.data.materials.append(lampe)
    # Licht
    if d:
        for nm, pos, farbe, e in (("schirm", (0, -2.0, 2.6), (0.55, 0.85, 1.0), 800), ("warm", (-5, -3, 6), (1.0, 0.6, 0.35), 900)):
            li = bpy.data.lights.new(nm, "POINT")
            li.color, li.energy, li.shadow_soft_size = farbe, e, 0.8
            lo = bpy.data.objects.new(nm, li)
            lo.location = pos
            sc.collection.objects.link(lo)
    else:
        li = bpy.data.lights.new("sonne", "SUN")
        li.energy, li.angle, li.color = 2.6, math.radians(18), (1.0, 0.97, 0.93)
        lo = bpy.data.objects.new("sonne", li)
        lo.rotation_euler = (math.radians(50), math.radians(10), math.radians(-30))
        sc.collection.objects.link(lo)
        sc.world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.55
    hc.ruhe_scheibe(cam, bg, 0.45 if d else 0.35)

    def update(f):
        t = hc.phase(f)
        az = math.radians(AZ_AMP) * math.sin(t) + math.radians(-90)
        r = R_KAM + 0.7 * (1 - math.cos(t)) * 0.5
        el = math.radians(ELEV + 2.0 * math.sin(t))
        cam.location = (ZIEL[0] + r * math.cos(el) * math.cos(az), ZIEL[1] + r * math.cos(el) * math.sin(az), ZIEL[2] + r * math.sin(el))

    hc.rendern(sc, opt, update)


if bpy is not None and __name__ == "__main__":
    baue_desk(hc.args())
