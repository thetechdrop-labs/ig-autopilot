"""Blender-Szene `mg` (Motion Graphics): 3D-Bildtext, Laptop-Mockup mit Tipp-Text, Kamerafahrt. Aufruf:
blender -b --factory-startup --python mg.py -- job.json
Gemeinsame Helfer (Welt, Licht, Kamera, Text, Material) nutzt auch figur.py."""
import json
import math
import os
import sys

try:
    import bpy
    from mathutils import Vector
except ImportError:   # Import ausserhalb von Blender (Syntaxtest)
    bpy = None

CYAN, VIOLETT = "#27D3FF", "#8B5CFF"
WB_BELICHTUNG, WB_HINTERGRUND, WB_ANHEBUNG = 1.4, 0.012, 0.02   # Workbench-Look: Belichtung, Hintergrund (Anteil der Akzentfarbe, linear), Aufhellung dunkler Materialien (Laptop hebt sich ab)
HEADLINE_HOEHE, HEADLINE_Z = 1.05, 2.15   # mg: Hoehe/Mitte der Headline (3 Zeilen duerfen die Laptop-Kante nicht beruehren)


def lin(hexfarbe):
    h = hexfarbe.lstrip("#")
    return tuple(pow(int(h[i:i + 2], 16) / 255.0, 2.2) for i in (0, 2, 4)) + (1.0,)


def ease_out_back(x):
    x = min(1.0, max(0.0, x))
    c = 1.70158
    return 1 + (c + 1) * (x - 1) ** 3 + c * (x - 1) ** 2


def smooth(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def lade_job():
    pfad = sys.argv[sys.argv.index("--") + 1]
    with open(pfad, encoding="utf-8") as f:
        return json.load(f)


class Rms:
    def __init__(self, werte, hz):
        self.w, self.hz = werte or [0.0], hz

    def __call__(self, t):
        x = max(0.0, t) * self.hz
        i = int(x)
        a = self.w[min(i, len(self.w) - 1)]
        b = self.w[min(i + 1, len(self.w) - 1)]
        return a + (b - a) * (x - i)


# ---------- Material ----------
def _knoten(m):
    m.use_nodes = True
    nt = m.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    return nt


def mat_emission(name, hexf, staerke):
    m = bpy.data.materials.new(name)
    nt = _knoten(m)
    e = nt.nodes.new("ShaderNodeEmission")
    e.inputs["Color"].default_value = lin(hexf)
    e.inputs["Strength"].default_value = staerke
    o = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(e.outputs[0], o.inputs[0])
    return m


def mat_pbr(name, hexf, rau=0.4, metall=0.0, glut=None, glut_st=0.0):
    m = bpy.data.materials.new(name)
    nt = _knoten(m)
    p = nt.nodes.new("ShaderNodeBsdfPrincipled")
    p.inputs["Base Color"].default_value = lin(hexf)
    p.inputs["Roughness"].default_value = rau
    p.inputs["Metallic"].default_value = metall
    if glut:
        p.inputs["Emission Color"].default_value = lin(glut)
        p.inputs["Emission Strength"].default_value = glut_st
    o = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(p.outputs[0], o.inputs[0])
    return m


def objekt(name, mesh_op, mat=None, **kw):
    mesh_op(**kw)
    o = bpy.context.active_object
    o.name = name
    if mat:
        o.data.materials.append(mat)
    return o


def glatt(o):
    for p in o.data.polygons:
        p.use_smooth = True
    return o


def kugel(name, r, mat, pos=(0, 0, 0), seg=32):
    o = objekt(name, bpy.ops.mesh.primitive_uv_sphere_add, mat, radius=r, segments=seg, ring_count=seg // 2, location=pos)
    return glatt(o)


def box(name, groesse, mat, pos=(0, 0, 0), bevel=0.05):
    o = objekt(name, bpy.ops.mesh.primitive_cube_add, mat, size=1.0, location=pos)
    o.scale = groesse
    bpy.ops.object.transform_apply(scale=True)
    b = o.modifiers.new("b", "BEVEL")
    b.width, b.segments = bevel, 4
    return glatt(o)


# ---------- Text ----------
def zerlege_marker(text):
    """'a *b c* d' -> ('a b c d', Liste gleicher Länge mit 1 für markierte Zeichen)."""
    out, mk, an = [], [], False
    for ch in text:
        if ch == "*":
            an = not an
            continue
        out.append(ch)
        mk.append(1 if an else 0)
    return "".join(out), mk


def text_obj(name, text, font, mats, groesse=0.5, breite=3.2, extrude=0.06, fett=0.012, align="CENTER"):
    c = bpy.data.curves.new(name, "FONT")
    k, mk = zerlege_marker(text)
    c.body = k
    c.font = font
    c.size = groesse
    c.extrude = extrude
    c.bevel_depth = fett
    c.bevel_resolution = 2
    c.align_x = align
    c.align_y = "CENTER"
    c.space_line = 0.95
    c.text_boxes[0].width = breite
    for i, m in enumerate(mats):
        c.materials.append(m)
    for i, f in enumerate(c.body_format):
        f.material_index = mk[i] if i < len(mk) else 0
    o = bpy.data.objects.new(name, c)
    bpy.context.collection.objects.link(o)
    return o


def passe_ein(o, max_b, max_h):
    bpy.context.view_layer.update()
    d = o.dimensions
    f = min(max_b / max(d.x, 1e-6), max_h / max(d.y, 1e-6), 1.6)
    o.scale = (f, f, f)
    bpy.context.view_layer.update()
    return f


# ---------- Szene ----------
def basis(job, glow=True):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    w, h = job["aufloesung"]
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = w, h, 100
    sc.render.fps = job["fps"]
    sc.frame_start, sc.frame_end = job.get("von", 0), job.get("bis", job["frames"] - 1)
    sc.frame_step = int(job.get("schritt", 1))   # nur Vorschau-Stills (Entwicklung); Renderlauf immer 1
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGB"
    sc.render.image_settings.compression = 3
    sc.render.filepath = os.path.join(job["ausgabe"], "f_")
    sc.render.use_file_extension = True
    sc.render.film_transparent = False
    engine = job.get("engine", "CYCLES").upper()
    sc.render.engine = ("CYCLES" if engine.startswith("CYCLES") else "BLENDER_WORKBENCH" if engine.startswith("WORKBENCH")
                        else "BLENDER_EEVEE_NEXT")
    if sc.render.engine == "BLENDER_WORKBENCH":
        pass   # Einstellungen setzt die Szene (figur.py: Studio-Licht, Clay, Cavity, Schatten)
    elif sc.render.engine == "CYCLES":
        cy = sc.cycles
        cy.device = "CPU"
        cy.samples = int(job["samples"])
        cy.use_adaptive_sampling = True
        cy.adaptive_threshold = 0.05
        cy.use_denoising = True
        try:
            cy.denoiser = "OPENIMAGEDENOISE"
        except Exception:
            pass
        cy.max_bounces = 3
        cy.diffuse_bounces, cy.glossy_bounces, cy.transmission_bounces = 2, 2, 1
        cy.caustics_reflective = cy.caustics_refractive = False
        cy.sample_clamp_indirect = 8.0
        cy.film_exposure = 1.0
    else:
        sc.eevee.taa_render_samples = int(job["samples"])
    sc.view_settings.view_transform = "Standard"
    sc.render.threads_mode = "AUTO"
    if glow:
        welt(sc, job["design"])
        compositor(sc)
    return sc


def welt(sc, design):
    w = bpy.data.worlds.new("w")
    sc.world = w
    w.use_nodes = True
    nt = w.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    vm = nt.nodes.new("ShaderNodeVectorMath")
    vm.operation = "DISTANCE"
    vm.inputs[1].default_value = (0.5, 0.46, 0.0)
    rp = nt.nodes.new("ShaderNodeValToRGB")
    acc = lin(design["akzent"])
    cr = rp.color_ramp
    cr.elements[0].position, cr.elements[0].color = 0.0, tuple(0.22 * a for a in acc[:3]) + (1,)
    cr.elements[1].position, cr.elements[1].color = 0.55, (0.0015, 0.0015, 0.002, 1)
    mid = cr.elements.new(0.3)
    mid.color = tuple(0.06 * a for a in acc[:3]) + (1,)
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Strength"].default_value = 1.0
    o = nt.nodes.new("ShaderNodeOutputWorld")
    nt.links.new(tc.outputs["Window"], vm.inputs[0])
    nt.links.new(vm.outputs["Value"], rp.inputs["Fac"])
    nt.links.new(rp.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs[0], o.inputs[0])


def _knoten_farbe(m):
    """Farbe des Materials aus dem Node-Baum (Emission: Color, Principled: Base Color); sonst None."""
    if not m.use_nodes or m.node_tree is None:
        return None
    for n in m.node_tree.nodes:
        if n.bl_idname == "ShaderNodeEmission":
            return tuple(n.inputs["Color"].default_value)
    for n in m.node_tree.nodes:
        if n.bl_idname == "ShaderNodeBsdfPrincipled":
            return tuple(n.inputs["Base Color"].default_value)
    return None


def workbench_look(sc, design):
    """Nur Workbench-Zweig: Workbench ignoriert Node-Farben, Emission und den World-Node. Darum Studio-Licht, Farbe je Material
    (diffuse_color aus dem Node-Baum), Hintergrund ueber world.color (dunkel, akzentgetoent). Aufruf nach dem Szenenaufbau."""
    sh = sc.display.shading
    sh.light = "STUDIO"
    sh.studio_light = "studio.sl"
    sh.color_type = "MATERIAL"
    sh.show_specular_highlight = False
    sh.show_cavity = False
    sh.show_shadows = False
    sh.show_object_outline = False
    sh.use_studiolight_view_rotation = False
    sc.display.render_aa = "8"
    sc.view_settings.exposure = WB_BELICHTUNG
    for m in bpy.data.materials:
        c = _knoten_farbe(m)
        if c is not None:
            m.diffuse_color = (c[0] + WB_ANHEBUNG, c[1] + WB_ANHEBUNG, c[2] + WB_ANHEBUNG, 1.0)
            m.metallic = 0.0
            m.roughness = 0.6
    acc = lin(design["akzent"])
    w = sc.world or bpy.data.worlds.new("w")
    sc.world = w
    w.color = tuple(WB_HINTERGRUND * a for a in acc[:3])


def compositor(sc):
    sc.use_nodes = True
    nt = sc.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    rl = nt.nodes.new("CompositorNodeRLayers")
    gl = nt.nodes.new("CompositorNodeGlare")
    gl.glare_type = "FOG_GLOW"
    gl.quality = "MEDIUM"
    gl.threshold = 1.1
    gl.size = 7
    gl.mix = -0.35
    co = nt.nodes.new("CompositorNodeComposite")
    nt.links.new(rl.outputs["Image"], gl.inputs["Image"])
    nt.links.new(gl.outputs["Image"], co.inputs["Image"])


def kamera(sc, ziel_z, lens=45):
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    bpy.context.collection.objects.link(cam)
    cd = cam.data
    cd.lens, cd.sensor_fit, cd.sensor_height = lens, "VERTICAL", 36.0
    cd.clip_end = 80
    cd.dof.use_dof = True
    cd.dof.aperture_fstop = 3.2
    tgt = bpy.data.objects.new("tgt", None)
    bpy.context.collection.objects.link(tgt)
    tgt.location = (0, 0, ziel_z)
    c = cam.constraints.new("TRACK_TO")
    c.target, c.track_axis, c.up_axis = tgt, "TRACK_NEGATIVE_Z", "UP_Y"
    cd.dof.focus_object = tgt
    sc.camera = cam
    return cam, tgt


def licht(name, typ, pos, hexf, energie, groesse=3.0, ziel=(0, 0, 1)):
    ld = bpy.data.lights.new(name, typ)
    ld.color = lin(hexf)[:3]
    ld.energy = energie
    if typ == "AREA":
        ld.size = groesse
    o = bpy.data.objects.new(name, ld)
    bpy.context.collection.objects.link(o)
    o.location = pos
    d = Vector(ziel) - Vector(pos)
    o.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    return o


def schwebeteile(design, n=14, seed=3):
    """Weich unscharfe Neon-Formen in Tiefe, driften in der Szene. Rückgabe: Liste (obj, start, amp, freq, phase, drehung)."""
    import random
    r = random.Random(seed)
    farben = [(design["akzent"], 4.0), (CYAN, 3.0), (VIOLETT, 3.0), ("#FFFFFF", 2.0)]
    out = []
    for i in range(n):
        hexf, st = farben[i % len(farben)]
        m = mat_emission(f"fl{i}", hexf, st)
        art = i % 3
        if art == 0:
            o = objekt(f"fl{i}", bpy.ops.mesh.primitive_ico_sphere_add, m, radius=r.uniform(0.12, 0.3), subdivisions=2)
        elif art == 1:
            o = objekt(f"fl{i}", bpy.ops.mesh.primitive_torus_add, m, major_radius=r.uniform(0.2, 0.4), minor_radius=0.045)
        else:
            o = objekt(f"fl{i}", bpy.ops.mesh.primitive_cube_add, m, size=r.uniform(0.2, 0.4))
        side = -1 if i % 2 else 1
        x = side * r.uniform(1.7, 4.2)
        y = r.uniform(-7.0, 2.5)
        z = r.uniform(-0.8, 4.5)
        out.append((o, (x, y, z), (r.uniform(0.1, 0.4), r.uniform(0.1, 0.3), r.uniform(0.2, 0.5)),
                    r.uniform(0.15, 0.4), r.uniform(0, 6.28), (r.uniform(-1, 1), r.uniform(-1, 1), r.uniform(-1, 1))))
    return out


def bewege_schwebeteile(teile, t):
    for o, p, a, f, ph, rot in teile:
        o.location = (p[0] + a[0] * math.sin(f * t + ph), p[1] + a[1] * math.cos(f * t * 0.8 + ph), p[2] + a[2] * math.sin(f * t * 1.3 + ph * 2))
        o.rotation_euler = (rot[0] * t * 0.6, rot[1] * t * 0.5, rot[2] * t * 0.4)


def seg_texte(job, font, design, breite, hoehe_max, pos, hook_extra=1.0):
    """Je Segment ein 3D-Bildtext (Marker * = Akzentfarbe). Rückgabe Liste (obj, basis_skala, seg)."""
    weiss = mat_pbr("txtw", "#FFFFFF", 0.35, 0.0, "#FFFFFF", 0.35)
    akz = mat_pbr("txta", design["akzent"], 0.3, 0.0, design["akzent"], 1.5)
    out = []
    for i, s in enumerate(job["segs"]):
        text = s["bild"].replace("\n", " ")
        if s["art"] == "outro" or s["art"] == "intro":
            pass
        o = text_obj(f"t{i}", text, font, [weiss, akz], groesse=0.5, breite=breite)
        f = passe_ein(o, breite, hoehe_max * (hook_extra if s["art"] == "intro" else 1.0))
        o.location = pos
        o.scale = (0, 0, 0)
        out.append((o, f, s))
    return out


def setze_texte(texte, t, pos, breite, wippen=1.0):
    for o, f, s in texte:
        lt = t - s["start"]
        ende = s["start"] + s["dauer"]
        if lt < 0 or t >= ende + 1e-6:
            o.scale = (0, 0, 0)
            o.hide_render = True
            continue
        o.hide_render = False
        e = ease_out_back((lt + (0.3 if s["art"] == "intro" else 0.0)) / 0.45)
        aus = smooth((t - (ende - 0.25)) / 0.25)
        k = max(0.0, e) * (1.0 - aus) * f
        o.scale = (k, k, k)
        o.location = (pos[0] - breite * 0.5 * k, pos[1] - 0.25 * aus * wippen, pos[2] + 0.03 * math.sin(t * 2.1) * wippen)
        o.rotation_euler = (math.pi / 2 + 0.05 * math.sin(t * 1.3), 0.015 * math.sin(t * 1.1), (1 - smooth(lt / 0.6)) * 0.5 + 0.05 * math.sin(t * 1.7))


def segment_index(job, t):
    i = 0
    for j, s in enumerate(job["segs"]):
        if s["start"] <= t:
            i = j
    return i


def kamera_fahrt(cam, tgt, job, t, d0, ziel, hoehe, ampl=0.2):
    """Orbit mit Szenen-Kick: je Segment neues Ziel-Gieren (abwechselnd), weich übergeblendet, dazu langsamer Push-in."""
    i = segment_index(job, t)
    s = job["segs"][i]
    ziel_g = (1 if i % 2 else -1) * ampl
    vor_g = (-1 if i % 2 else 1) * ampl if i > 0 else 0.0
    g = vor_g + (ziel_g - vor_g) * smooth((t - s["start"]) / 1.1)
    g += 0.04 * math.sin(t * 0.9)
    gesamt = max(job["dauer"], 1.0)
    d = d0 * (1.06 - 0.12 * (t / gesamt)) + 0.15 * math.sin(t * 0.5)
    hz = hoehe + 0.12 * math.sin(t * 0.7 + 1)
    cam.location = (ziel[0] + d * math.sin(g), ziel[1] - d * math.cos(g), ziel[2] + hz)
    tgt.location = (ziel[0] + 0.05 * math.sin(t * 0.6), ziel[1], ziel[2] + 0.04 * math.cos(t * 0.5))


def schreibe_info(job):
    info = {"engine": bpy.context.scene.render.engine, "blender": bpy.app.version_string, "geraet": "CPU"}
    with open(os.path.join(job["ausgabe"], "info.json"), "w", encoding="utf-8") as f:
        json.dump(info, f)


def rendere(job):
    bpy.ops.render.render(animation=True)
    schreibe_info(job)


# ---------- Laptop ----------
def laptop(font_mono, design):
    """Rückgabe (wurzel, screen_text_objekt, cursor). Maße: Deckel 3,0 x 1,9; Bildschirm-Mitte lokal (0, 0, 0)."""
    alu = mat_pbr("alu", "#2B2B31", 0.32, 0.9)
    dunkel = mat_pbr("dunkel", "#0B0B10", 0.5, 0.0)
    taste = mat_pbr("taste", "#16161B", 0.45, 0.2)
    wurzel = bpy.data.objects.new("laptop", None)
    bpy.context.collection.objects.link(wurzel)
    basis_ = box("basis", (3.1, 2.0, 0.09), alu, (0, 0, 0), 0.035)
    basis_.parent = wurzel
    kb = box("tastenfeld", (2.8, 1.1, 0.02), dunkel, (0, 0.2, 0.055), 0.01)
    kb.parent = wurzel
    # Tasten: ein Mesh aus kleinen Quadern
    import bmesh
    me = bpy.data.meshes.new("tasten")
    bm = bmesh.new()
    for r in range(5):
        for c in range(13):
            bmesh.ops.create_cube(bm, size=1.0, matrix=__import__("mathutils").Matrix.LocRotScale(
                Vector((-1.2 + c * 0.2, 0.55 - r * 0.2, 0.075)), None, Vector((0.16, 0.15, 0.03))))
    bm.to_mesh(me)
    bm.free()
    tasten = bpy.data.objects.new("tasten", me)
    bpy.context.collection.objects.link(tasten)
    tasten.data.materials.append(taste)
    tasten.parent = wurzel
    pad = box("pad", (0.9, 0.5, 0.01), mat_pbr("pad", "#202026", 0.3, 0.5), (0, -0.62, 0.07), 0.005)
    pad.parent = wurzel
    # Deckel am hinteren Rand, 108 Grad geöffnet
    scharnier = bpy.data.objects.new("scharnier", None)
    bpy.context.collection.objects.link(scharnier)
    scharnier.parent = wurzel
    scharnier.location = (0, 1.0, 0.05)
    scharnier.rotation_euler = (math.radians(-10), 0, 0)
    deckel = box("deckel", (3.1, 0.07, 2.0), alu, (0, 0.0, 1.0), 0.035)
    deckel.parent = scharnier
    bild = box("bildschirm", (2.92, 0.01, 1.82), mat_pbr("scr", "#08080C", 0.7, 0.0), (0, -0.04, 1.0), 0.0)
    bild.parent = scharnier
    # Akzent-Leiste und Fensterpunkte
    leiste = box("leiste", (2.92, 0.012, 0.012), mat_emission("leiste", design["akzent"], 6.0), (0, -0.05, 1.89), 0.0)
    leiste.parent = scharnier
    for j, c in enumerate(("#FF5F57", "#FEBC2E", "#28C840")):
        p = objekt(f"punkt{j}", bpy.ops.mesh.primitive_cylinder_add, mat_emission(f"p{j}", c, 2.0), radius=0.045, depth=0.01,
                   location=(-1.32 + j * 0.14, -0.05, 1.77), rotation=(math.radians(90), 0, 0))
        p.parent = scharnier
    prompt = box("prompt", (2.6, 0.01, 1.35), mat_pbr("prm", "#121218", 0.85, 0.0), (0, -0.05, 0.95), 0.02)
    prompt.parent = scharnier
    txt = text_obj("tippen", "", font_mono, [mat_pbr("tip", "#F2F2F7", 0.5, 0.0, "#FFFFFF", 1.5), mat_emission("tipa", design["akzent"], 4.0)],
                   groesse=0.18, breite=2.4, extrude=0.0, fett=0.0, align="LEFT")
    txt.data.align_y = "TOP"
    txt.parent = scharnier
    txt.location = (-1.2, -0.065, 1.5)
    txt.rotation_euler = (math.radians(90), 0, 0)
    return wurzel, scharnier, txt


def laptop_text(seg):
    return seg["sprech"] if seg["art"] != "inhalt" or not seg.get("code") else seg["code"]


def main():
    job = lade_job()
    d = job["design"]
    sc = basis(job)
    rms = Rms(job.get("rms"), job.get("rms_hz", 60))
    font = bpy.data.fonts.load(job["font"])
    font_mono = bpy.data.fonts.load(job["font_mono"])
    cam, tgt = kamera(sc, 0.35)
    licht("key", "AREA", (-3.5, -4.5, 5.0), "#FFF1E6", 2200, 5.0, (0, 0, 0.8))
    licht("rim", "AREA", (4.0, 2.5, 3.0), CYAN, 1500, 4.0, (0, 0, 0.8))
    licht("fuell", "AREA", (3.0, -4.0, 0.5), d["akzent"], 1000, 4.0, (0, 0, 0.8))
    teile = schwebeteile(d)
    wurzel, scharnier, tipp = laptop(font_mono, d)
    ring = objekt("ring", bpy.ops.mesh.primitive_torus_add, mat_emission("ringm", d["akzent"], 2.2), major_radius=2.5, minor_radius=0.03, location=(0, 0.2, -0.95))
    ring.scale = (1.0, 0.8, 1.0)
    wurzel.location = (0, 0.0, -0.85)
    wurzel.rotation_euler = (0, 0, 0)
    # Dreizeilige Headline: kleiner (hoehe_max 1.05) und hoeher (Mitte z 2.1), Unterkante ueber der Laptop-Oberkante (z ~1.3)
    texte = seg_texte(job, font, d, 2.9, HEADLINE_HOEHE, (0, 0.0, HEADLINE_Z), hook_extra=1.0)
    cursor_mat = None
    if sc.render.engine == "BLENDER_WORKBENCH":
        workbench_look(sc, d)

    def handler(szene, *_):
        t = szene.frame_current / job["fps"]
        kamera_fahrt(cam, tgt, job, t, 7.6, (0, 0, 0.25), 2.1)
        bewege_schwebeteile(teile, t)
        ring.scale = (1.0 + 0.05 * math.sin(t * 2), 0.8 + 0.04 * math.sin(t * 2), 1.0)
        setze_texte(texte, t, (0, 0.0, HEADLINE_Z), 2.9)
        wurzel.rotation_euler = (0, 0, 0.05 * math.sin(t * 0.8))
        i = segment_index(job, t)
        s = job["segs"][i]
        lt = t - s["start"]
        voll = laptop_text(s)
        voll = voll if len(voll) <= 100 else voll[:97] + "..."
        anteil = smooth(lt / max(0.5, s["dauer"] * 0.85)) if s["art"] != "intro" else min(1.0, lt / max(0.5, s["dauer"] * 0.85))
        n = int(len(voll) * anteil)
        cur = "|" if (int(t * 2.5) % 2 == 0 or n < len(voll)) else " "
        tipp.data.body = "> " + voll[:n] + cur
        tipp.data.materials  # Material-Index je Zeichen bleibt 0
        for f in tipp.data.body_format:
            f.material_index = 0
    bpy.app.handlers.frame_change_pre.append(handler)
    rendere(job)


if bpy is not None and __name__ == "__main__":
    main()
