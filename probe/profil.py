"""Profilbilder von Bruno (quadratische Standbilder). Auftrag in profil.json, Start: bildprobe.py --profil.

Szene, Licht und Optik kommen unveraendert aus stadt.main. Alles Besondere (feine Augen, Kopfhaltung, Kamera fuer den runden
Ausschnitt, Seitenlicht, Fell und Stoff) passiert nur in diesem Probelauf, die optionalen Felder nur wenn sie im Auftrag stehen."""
import math
import os
from pathlib import Path

KANTE_PX, SAMPLES, SEG, FPS = 1080, 64, 48, 30
LINSE, BLENDE = 110, 1.0
RAND = 0.94   # Kopf samt Ohren liegt in einem Kreis mit diesem Anteil der Bildbreite
OPTIK = {"licht": True, "nah": True}
# Optik-Plan Nr. 5, nur fuer Bilder mit "stoff": (Noise, Bump, Sheen, Farbschwankung) und die Farben von Bruno und seinem Halstuch
OBERFLAECHE = {"fell": (35.0, 0.15, 0.35, 0.06), "stoff": (90.0, 0.08, 0.2, 0.0)}
FARBEN = {"fell": ("#A8642F", "#6E3B1C", "#F7E2BC"), "stoff": ("#E0303A", "#C2222E")}


def baue_job(bilder, aus):
    bilder = sorted(bilder, key=lambda b: bool(b.get("stoff")))   # Fell und Stoff aendern die Materialien: diese Bilder zuletzt
    n = len(bilder)
    segs = [{"start": float(k), "dauer": 1.0, "szene": {
        "satz": "Placeholder.", "set": b["set"], "zeit": b["zeit"], "menge": False, "requisiten": [], "kamera": "close", "sprecher": None,
        "figuren": [{"id": "bruno", "ausdruck": b["ausdruck"], "aktion": "idle", "platz": "mitte"}]}} for k, b in enumerate(bilder)]
    return {"art": "stadt", "fps": FPS, "aufloesung": [KANTE_PX, KANTE_PX], "samples": 12, "engine": "BLENDER_EEVEE_NEXT",
            "dauer": float(n), "frames": n * FPS, "rms": [0.0], "rms_hz": 60, "design": {}, "optik": OPTIK,
            "ausgabe": str(Path(aus) / "roh" / "profil"), "segs": segs, "profil": bilder}


def posen(fig, b):
    """Optionale Felder auf die schon animierte Figur; ohne Feld bleibt der Wert von figuren.bewege stehen."""
    kopf = b.get("kopf")
    if kopf:   # Grad: nick, neigung (seitlich), gier (Drehung)
        fig["kopf"].rotation_euler = tuple(math.radians(kopf.get(k, 0)) for k in ("nick", "neigung", "gier"))
    if b.get("mund"):
        fig["mund"][1].scale = tuple(b["mund"])
    if b.get("lachmund"):
        lachmund(fig)
    if b.get("augen"):
        for g, *_ in fig["augen"]:
            g.scale = (b["augen"],) * 3
    for (braue, _), heben in zip(fig["brauen"], b.get("brauen") or []):
        braue.location.z += heben
        braue.location.y += 1.3 * heben   # die Stirn weicht oben zurueck


def lach_form(x, z):
    """Hoehe eines Punkts der Einheitskugel im lachenden Mund: oben fast gerade, Mundwinkel hochgezogen."""
    return (0.08 * z if z > 0 else z) + 0.4 * x * x


def lachmund(fig):
    """Offener Mund ohne die Mundlinie darueber (sie saehe darin wie Zaehne aus). Die Form entsteht einmal je Lauf."""
    linien, offen = fig["mund"]
    for teile in linien.values():
        for o in teile:
            o.hide_render = True
    if fig.get("lachmund"):
        return
    fig["lachmund"] = True
    hoehle = max(offen.children, key=lambda o: o.scale[0])
    for v in hoehle.data.vertices:
        v.co.z = lach_form(v.co.x, v.co.z)
    hoehle.data.update()
    offen.location.z += 0.035
    offen.location.y -= 0.012


def kreis_rahmen(punkte, linse=LINSE, rand=RAND, sensor=36.0):
    """Kamera blickt nach +y auf ein quadratisches Bild: (Ort, Abstand zur Motivmitte), so dass alle Punkte im runden Ausschnitt liegen."""
    mx, my, mz = ((min(a) + max(a)) / 2 for a in zip(*punkte))
    abstand = max(math.hypot(x - mx, z - mz) * linse / sensor / (rand / 2) + my - y for x, y, z in punkte)
    return (mx, my - abstand, mz), abstand


def feiner(figuren, sets, bmesh):
    """Figurenteile mit mindestens SEG Segmenten (Augen, Pupillen, Glanzpunkte, Lider), nur in diesem Lauf."""
    def kugel(*a, seg=24, **kw):
        return sets.kugel(*a, seg=max(seg, SEG), **kw)

    def halbkugel(pos, achsen, farbe, eltern=None, rot=None):
        def f(bm):
            bmesh.ops.create_uvsphere(bm, u_segments=SEG, v_segments=SEG // 2, radius=1.0)
            bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.co.z < -0.01], context="VERTS")
        return sets._obj(sets._mesh(("hf", farbe), f, farbe), pos, rot, achsen, eltern)
    figuren.kugel, figuren.halbkugel = kugel, halbkugel


def oberflaeche(mat, art):
    skala, staerke, sheen, schwankung = OBERFLAECHE[art]
    nt = mat.node_tree
    p = nt.nodes.get("Principled BSDF")
    ort, rauschen, bump = (nt.nodes.new(x) for x in ("ShaderNodeNewGeometry", "ShaderNodeTexNoise", "ShaderNodeBump"))
    rauschen.inputs["Scale"].default_value = skala
    bump.inputs["Strength"].default_value, bump.inputs["Distance"].default_value = staerke, 0.02
    nt.links.new(ort.outputs["Position"], rauschen.inputs["Vector"])
    nt.links.new(rauschen.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], p.inputs["Normal"])
    p.inputs["Sheen Weight"].default_value = sheen
    if schwankung:
        bereich, hsv = nt.nodes.new("ShaderNodeMapRange"), nt.nodes.new("ShaderNodeHueSaturation")
        for i, v in enumerate((0.3, 0.7, 1 - schwankung, 1 + schwankung), 1):
            bereich.inputs[i].default_value = v
        hsv.inputs["Color"].default_value = tuple(p.inputs["Base Color"].default_value)
        nt.links.new(rauschen.outputs["Fac"], bereich.inputs["Value"])
        nt.links.new(bereich.outputs["Result"], hsv.inputs["Value"])
        nt.links.new(hsv.outputs["Color"], p.inputs["Base Color"])


def fell_und_stoff(teile, lin):
    """Materialien der uebergebenen Objekte anhand ihrer Farbe als Fell oder Stoff. Rueckgabe: Anzahl."""
    fertig = set()
    for o in teile:
        for m in (o.data.materials if o.type == "MESH" else []):
            for art, farben in FARBEN.items():
                if m.name not in fertig and any(max(abs(a - b) for a, b in zip(m.diffuse_color, lin(f))) < 1e-3 for f in farben):
                    oberflaeche(m, art)
                    fertig.add(m.name)
    return len(fertig)


def haenge_ein(stadt, bpy, bmesh):
    """In Blender vor stadt.main() aufrufen: feine Figur, Figur merken, eigenes Rendern statt der Animation."""
    figuren, gebaut = stadt.figuren, {}
    feiner(figuren, stadt.sets, bmesh)
    baue = figuren.baue_figur

    def merke(name, *a, **kw):
        gebaut[name] = baue(name, *a, **kw)
        return gebaut[name]
    figuren.baue_figur = merke
    stadt.mg.rendere = lambda job: rendere(bpy, stadt, gebaut["bruno"], job)


def rendere(bpy, stadt, fig, job):
    sc = bpy.context.scene
    stellen = bpy.app.handlers.frame_change_pre.pop()   # selbst aufrufen, sonst stellt das Rendern die Figur wieder zurueck
    licht = bpy.data.lights.new("seite", "POINT")
    seite = bpy.data.objects.new("seite", licht)
    sc.collection.objects.link(seite)
    for k, b in enumerate(job["profil"]):
        sc.frame_current = k * FPS + FPS // 2
        stellen(sc)
        posen(fig, b)
        if b.get("ohne_set"):   # ruhiger Hintergrund: nur der Himmel
            bpy.data.collections["set_" + b["set"]].hide_render = True
        if b.get("stoff"):
            n = fell_und_stoff(bpy.data.collections["fig_bruno"].all_objects, stadt.lin)
            print(f"WARNUNG profil: Fell und Stoff auf {n} Materialien", flush=True)   # WARNUNG-Zeilen zeigt bildprobe.lauf
        bpy.context.view_layer.update()
        punkte = [tuple(o.matrix_world @ v.co) for o in fig["kopf"].children_recursive
                  if o.type == "MESH" and not o.hide_render for v in o.data.vertices]
        ort, _ = kreis_rahmen(punkte)
        augen = [sum(g.matrix_world.translation[i] for g, *_ in fig["augen"]) / len(fig["augen"]) for i in range(3)]
        cam = sc.camera
        cam.location, cam.rotation_euler = ort, (math.pi / 2, 0.0, 0.0)
        cd = cam.data
        cd.lens, cd.shift_x, cd.shift_y = LINSE, 0.0, 0.0
        cd.dof.use_dof, cd.dof.aperture_fstop, cd.dof.focus_distance = True, BLENDE, augen[1] - 0.12 - ort[1]
        s = b.get("seitenlicht")
        seite.hide_render = not s
        if s:
            licht.color, licht.energy, licht.shadow_soft_size = stadt.lin(s["farbe"])[:3], s["watt"], 0.3
            seite.location = tuple(a + d for a, d in zip(augen, s["ort"]))
        sc.eevee.taa_render_samples = SAMPLES
        sc.render.filepath = os.path.join(job["ausgabe"], b["name"])
        bpy.ops.render.render(write_still=True)


def bericht(job, aus, fertig):
    """Endbilder mit Tonwert wie im Video, dazu je ein runder Ausschnitt bei 110 Pixel."""
    from PIL import Image, ImageDraw
    ziel = Path(aus) / "bilder"
    ziel.mkdir(parents=True, exist_ok=True)
    maske = Image.new("L", (440, 440), 0)
    ImageDraw.Draw(maske).ellipse((0, 0, 439, 439), fill=255)
    maske = maske.resize((110, 110), Image.LANCZOS)
    for b in job["profil"]:
        with Image.open(Path(job["ausgabe"]) / f"{b['name']}.png") as roh:
            end = fertig(roh, b["zeit"], True)
        end.save(ziel / f"{b['name']}.png")
        klein = end.resize((110, 110), Image.LANCZOS)
        klein.putalpha(maske)
        klein.save(ziel / f"{b['name']}_kreis110.png")
