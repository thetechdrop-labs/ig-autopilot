"""Hintergrund-Loop `code` (schwebende Code-Panels, Terminal-Glimmen) und gemeinsame Helfer fuer hg_licht.py / hg_desk.py.
Aufruf: blender -b --factory-startup --python hg_code.py -- --variante dunkel|hell --ausgabe DIR [--bilder 1,75,150]
Nahtlos: alle Bewegungen sind Funktionen von sin/cos(2*pi*k*(frame-1)/150) mit ganzzahligem k; Bild 151 waere gleich Bild 1."""
import math
import os
import random
import sys

try:
    import bpy
except ImportError:   # Import ausserhalb von Blender (Syntaxtest)
    bpy = None

W, H, FPS, N = 720, 1280, 15, 150


def lin(hexfarbe):
    h = hexfarbe.lstrip("#")
    return tuple(pow(int(h[i:i + 2], 16) / 255.0, 2.2) for i in (0, 2, 4)) + (1.0,)


def phase(f):
    """Zyklus-Winkel 0..2pi (ausschliesslich) ueber die 150 Bilder."""
    return 2 * math.pi * (f - 1) / N


def args():
    a = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    out = {"variante": "dunkel", "ausgabe": ".", "bilder": None, "engine": "EEVEE"}
    for i in range(0, len(a) - 1, 2):
        out[a[i].lstrip("-")] = a[i + 1]
    if out["variante"] not in ("dunkel", "hell"):
        raise SystemExit("--variante dunkel|hell")
    out["bilder"] = [int(x) for x in out["bilder"].split(",")] if out["bilder"] else list(range(1, N + 1))
    return out


def szene(opt, bg_hex, glow=None):
    """Leere Szene: 720x1280, 15 fps, EEVEE, einfarbige Welt; glow=(Schwelle, Groesse, Mix) fuer Fog-Glow im Compositor."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    r = sc.render
    r.resolution_x, r.resolution_y, r.resolution_percentage = W, H, 100
    r.fps = FPS
    sc.frame_start, sc.frame_end = 1, N
    r.image_settings.file_format, r.image_settings.color_mode = "PNG", "RGB"
    r.image_settings.compression = 3
    r.engine = "BLENDER_WORKBENCH" if opt["engine"].upper().startswith("WORK") else "BLENDER_EEVEE_NEXT"
    if r.engine == "BLENDER_EEVEE_NEXT":
        sc.eevee.taa_render_samples = 48
        try:
            sc.eevee.use_raytracing = False
        except AttributeError:
            pass
    sc.view_settings.view_transform = "Standard"
    sc.view_settings.look = "None"
    w = bpy.data.worlds.new("w")
    sc.world = w
    w.use_nodes = True
    bg = w.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value = lin(bg_hex)
    bg.inputs["Strength"].default_value = 1.0
    if glow:
        sc.use_nodes = True
        nt = sc.node_tree
        for n in list(nt.nodes):
            nt.nodes.remove(n)
        rl, gl, co = nt.nodes.new("CompositorNodeRLayers"), nt.nodes.new("CompositorNodeGlare"), nt.nodes.new("CompositorNodeComposite")
        gl.glare_type, gl.quality = "FOG_GLOW", "MEDIUM"
        gl.threshold, gl.size, gl.mix = glow
        nt.links.new(rl.outputs["Image"], gl.inputs["Image"])
        nt.links.new(gl.outputs["Image"], co.inputs["Image"])
    return sc


def kamera(sc, pos=(0, -12, 0), rot=(90, 0, 0), lens=40, fstop=None, fokus=12.0):
    cd = bpy.data.cameras.new("cam")
    cd.sensor_fit, cd.sensor_width, cd.lens = "HORIZONTAL", 36, lens
    if fstop:
        cd.dof.use_dof, cd.dof.focus_distance, cd.dof.aperture_fstop = True, fokus, fstop
    cam = bpy.data.objects.new("cam", cd)
    sc.collection.objects.link(cam)
    cam.location = pos
    cam.rotation_euler = tuple(math.radians(x) for x in rot)
    sc.camera = cam
    return cam


def mat_em(name, hexf, staerke=1.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    e = nt.nodes.new("ShaderNodeEmission")
    e.inputs["Color"].default_value = lin(hexf)
    e.inputs["Strength"].default_value = staerke
    o = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(e.outputs[0], o.inputs[0])
    m["em"] = e.name
    return m


def mat_weich(name, hexf, staerke, alpha, additiv, kante=3.0):
    """Weiche Scheibe (Bokeh): radialer Verlauf als Alpha. additiv: Transparent + Emission (Neon), sonst Alpha-Mix."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    m.surface_render_method = "BLENDED"
    m.use_backface_culling = False
    nt = m.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    gr = nt.nodes.new("ShaderNodeTexGradient")
    gr.gradient_type = "SPHERICAL"
    mu = nt.nodes.new("ShaderNodeMath")
    mu.operation, mu.use_clamp = "MULTIPLY", True
    mu.inputs[1].default_value = kante
    al = nt.nodes.new("ShaderNodeMath")
    al.operation = "MULTIPLY"
    al.inputs[1].default_value = alpha
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = lin(hexf)
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    o = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(tc.outputs["Object"], gr.inputs["Vector"])
    nt.links.new(gr.outputs["Fac"], mu.inputs[0])
    nt.links.new(mu.outputs[0], al.inputs[0])
    if additiv:
        em.inputs["Strength"].default_value = staerke
        sm = nt.nodes.new("ShaderNodeMath")
        sm.operation = "MULTIPLY"
        nt.links.new(al.outputs[0], sm.inputs[0])
        sm.inputs[1].default_value = staerke
        nt.links.new(sm.outputs[0], em.inputs["Strength"])
        ad = nt.nodes.new("ShaderNodeAddShader")
        nt.links.new(tr.outputs[0], ad.inputs[0])
        nt.links.new(em.outputs[0], ad.inputs[1])
        nt.links.new(ad.outputs[0], o.inputs[0])
    else:
        em.inputs["Strength"].default_value = staerke
        mx = nt.nodes.new("ShaderNodeMixShader")
        nt.links.new(al.outputs[0], mx.inputs[0])
        nt.links.new(tr.outputs[0], mx.inputs[1])
        nt.links.new(em.outputs[0], mx.inputs[2])
        nt.links.new(mx.outputs[0], o.inputs[0])
    return m


def scheibe(sc, name, mat, pos, radius):
    """Kreisfoermige Flaeche zur Kamera (Blick +y), Objektkoordinaten -1..1 fuer den Verlauf."""
    bpy.ops.mesh.primitive_plane_add(size=2.0, location=pos, rotation=(math.radians(90), 0, 0))
    o = bpy.context.active_object
    o.name = name
    o.scale = (radius, radius, radius)
    o.data.materials.append(mat)
    return o


def ruhe_scheibe(cam, hexf, alpha, radius=7.5):
    """Weicher Schleier vor der Kamera: senkt den Kontrast in der Bildmitte (Platz fuer Text)."""
    m = mat_weich("ruhe", hexf, 1.0, alpha, False, kante=1.6)
    o = scheibe(bpy.context.scene, "ruhe", m, (0, 0, 0), radius)
    o.scale = (radius * 0.8, radius * 1.4, 1.0)
    o.parent = cam
    o.location = (0, 0, -4.0)
    o.rotation_euler = (0, 0, 0)
    o.scale = (2.2, 3.9, 1.0)
    return o


def rendern(sc, opt, update):
    os.makedirs(opt["ausgabe"], exist_ok=True)
    for f in opt["bilder"]:
        sc.frame_current = f
        update(f)
        sc.render.filepath = os.path.join(opt["ausgabe"], "f_%04d.png" % f)
        bpy.ops.render.render(write_still=True)


# ---------- Code-Panels ----------
PAL = {
    "dunkel": {"bg": "#05060A", "card": "#0B0E16", "rand": "#1B2638", "line": "#5C6B85", "akz": "#27D3FF", "vio": "#8B5CFF",
               "dim": "#222B3B", "cursor": "#27D3FF", "st": (1.0, 1.0, 1.4, 1.3, 1.0, 1.0)},
    "hell": {"bg": "#F2F4F8", "card": "#FFFFFF", "rand": "#DDE2EB", "line": "#B8C0CE", "akz": "#0071E3", "vio": "#7AA7E8",
             "dim": "#E8ECF2", "cursor": "#0071E3", "st": (1.0, 1.0, 1.0, 1.0, 1.0, 1.0)},
}
SLOTS = ("card", "rand", "line", "akz", "vio", "dim", "cursor")


def panel_mats(var):
    p = PAL[var]
    st = p["st"]
    return [mat_em("p_" + k, p[k], (1.0, 1.0, st[0], st[3], st[2], 1.0, 1.0)[i]) for i, k in enumerate(SLOTS)]


def panel(name, w, h, rnd, mats, terminal=False):
    """Ein Mesh mit Karte, Rand, Kopfpunkten und Code-Zeilen (Material-Slots nach SLOTS)."""
    verts, faces, midx = [], [], []

    def quad(x0, z0, x1, z1, y, m):
        i = len(verts)
        verts.extend([(x0, y, z0), (x1, y, z0), (x1, y, z1), (x0, y, z1)])
        faces.append((i, i + 1, i + 2, i + 3))
        midx.append(m)

    quad(-w / 2 - 0.07, -h / 2 - 0.07, w / 2 + 0.07, h / 2 + 0.07, 0.02, 1)
    quad(-w / 2, -h / 2, w / 2, h / 2, 0.0, 0)
    for k in range(3):
        quad(-w / 2 + 0.18 + k * 0.2, h / 2 - 0.3, -w / 2 + 0.3 + k * 0.2, h / 2 - 0.18, -0.01, (3, 4, 5)[k])
    z = h / 2 - 0.65
    rows = 0
    while z > -h / 2 + 0.3:
        x = -w / 2 + 0.3 + rnd.choice((0, 0, 0.3, 0.6))
        if terminal:
            quad(x, z - 0.05, x + 0.1, z + 0.05, -0.01, 3)
            x += 0.25
        for _ in range(rnd.randint(1, 3)):
            sw = rnd.uniform(0.3, 1.4)
            if x + sw > w / 2 - 0.3:
                break
            quad(x, z - 0.045, x + sw, z + 0.045, -0.01, rnd.choice((2, 2, 2, 3, 4, 5)) if not terminal else rnd.choice((2, 2, 3)))
            x += sw + 0.14
        z -= 0.23
        rows += 1
    if terminal:
        quad(-w / 2 + 0.55, z + 0.1, -w / 2 + 0.7, z + 0.34, -0.01, 6)   # Cursor
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.update()
    for m in mats:
        me.materials.append(m)
    for p, mi in zip(me.polygons, midx):
        p.material_index = mi
    o = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(o)
    return o


def cursor_staerke(f, var):
    """Blinken: 5 volle Perioden je Loop (ganzzahlig, nahtlos), weich."""
    s = 0.5 + 0.5 * math.sin(5 * phase(f))
    return (0.15 + 0.85 * s * s) * (1.6 if var == "dunkel" else 1.0)


# (x, z, y/Tiefe, Breite, Hoehe, Terminal, Yaw, Roll, Amplitude)
LAYOUT = [
    (-3.0, 7.0, 0.5, 3.4, 2.3, False, 12, 3, 0.5), (3.4, 6.3, -1.5, 3.0, 2.0, True, -14, -3, 0.6), (0.2, 9.0, 3.0, 3.8, 2.4, False, 6, 2, 0.4),
    (-3.6, -6.5, -1.0, 3.2, 2.2, True, 14, -2, 0.5), (3.0, -7.3, 1.0, 3.6, 2.4, False, -10, 3, 0.6), (-0.4, -9.4, 4.0, 3.8, 2.4, True, 5, 1, 0.4),
    (-4.8, 0.5, 2.5, 3.0, 2.2, False, 20, 2, 0.4), (4.9, -0.8, 2.0, 3.0, 2.2, True, -20, -2, 0.4), (0.0, 1.5, 6.0, 3.2, 2.2, False, 0, 0, 0.2),
]


def baue_code(opt):
    var = opt["variante"]
    p = PAL[var]
    sc = szene(opt, p["bg"], glow=(0.5, 8, 0.6) if var == "dunkel" else None)
    cam = kamera(sc, fstop=0.7)
    mats = panel_mats(var)
    rnd = random.Random(11)
    objs = []
    for i, (x, z, y, w, h, term, yaw, roll, amp) in enumerate(LAYOUT):
        o = panel("panel%d" % i, w, h, rnd, mats, term)
        objs.append((o, x, z, y, yaw, roll, amp, i))
    ruhe_scheibe(cam, p["bg"], 0.62 if var == "dunkel" else 0.7)
    cur = mats[6].node_tree.nodes[mats[6]["em"]]

    def update(f):
        t = phase(f)
        for o, x, z, y, yaw, roll, amp, i in objs:
            k = 1 + i % 2
            o.location = (x + amp * math.sin(k * t + i), y + 0.6 * amp * math.sin(t + 2 * i), z + amp * math.cos(k * t + 1.7 * i))
            o.rotation_euler = (math.radians(1.5) * math.sin(t + i), math.radians(roll) + math.radians(1.5) * math.cos(t + i),
                                math.radians(yaw * 2.2) + math.radians(4) * math.sin(k * t + i))
        cur.inputs["Strength"].default_value = cursor_staerke(f, var)

    rendern(sc, opt, update)


if bpy is not None and __name__ == "__main__":
    baue_code(args())
