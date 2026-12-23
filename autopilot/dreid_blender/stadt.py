"""Blender-Szene `stadt` (Barkington): Tierfiguren in Sets, je Segment eine Szene (seg["szene"]) mit eigener Kameraeinstellung.
Aufruf wie figur.py: blender -b --factory-startup --python stadt.py -- job.json. Ausgabe f_*.png und info.json, kein Text im Bild."""
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mg  # noqa: E402
from mg import bpy, lin  # noqa: E402

SETS = ("square", "street", "house_front", "hilltop", "forest_edge", "school", "bedroom", "kitchen", "cellar")
ZEITEN = ("tag", "abend", "nacht")
FIGUREN = ("bruno", "mum", "emma", "max", "mayor", "teacher", "shopkeeper", "pup_a", "pup_b", "stranger")
AUSDRUECKE = ("neutral", "happy", "sad", "scared", "suspicious")
AKTIONEN = ("idle", "walk", "talk", "look_left", "look_right", "look_down", "turn_away", "hold")
PLAETZE = {"links": (-0.82, 0.1), "mitte": (0.0, -0.1), "rechts": (0.82, 0.1), "hinten": (0.2, 1.7)}
REQUISITEN = ("collar", "door_open", "door_closed", "key", "letter", "lantern", "mirror", "photo", "box", "bell", "cake", "phone", "sofa", "gift")
# Kamera: (sichtbare Hoehe am Motiv, Linse, Kamerahoehe ueber Ziel, Gieren, Ziel im Bild von oben, Blende fuer Unschaerfe)
KAMERAS = {
    "wide": (7.6, 38, 1.5, 0.0, 0.68, None),
    "medium": (4.3, 55, 0.6, 0.12, 0.66, 0.75),
    "close": (2.6, 75, 0.15, -0.1, 0.62, 0.35),
    "over_shoulder": (3.7, 50, 0.55, 0.3, 0.57, None),
    "low": (4.3, 30, -1.0, -0.15, 0.68, None),
    "high": (4.7, 45, 1.9, 0.2, 0.64, None),
    "tracking": (4.7, 45, 0.6, 0.2, 0.66, None),
    "detail": (1.9, 80, 0.55, 0.08, 0.6, 0.3),
}
BREITE = 0.5625   # Hochformat 9:16
# Figurenmasse bei Groesse 1: Groesse, halbe Kopfbreite mit Ohren, hoechster Punkt (Ohren, Hut)
GROESSE = {"bruno": 1.0, "mum": 1.32, "emma": 1.02, "max": 1.26, "mayor": 1.4, "teacher": 1.25, "shopkeeper": 1.3, "pup_a": 0.72,
           "pup_b": 0.72, "stranger": 1.0}
HALB = {"bruno": 0.8, "mum": 0.82, "emma": 0.74, "max": 0.82, "mayor": 0.76, "teacher": 0.74, "shopkeeper": 0.74, "pup_a": 0.8,
        "pup_b": 0.74, "stranger": 0.8}
OBEN = {"bruno": 2.15, "mum": 2.15, "emma": 2.4, "max": 2.35, "mayor": 2.62, "teacher": 2.95, "shopkeeper": 2.45, "pup_a": 2.15,
        "pup_b": 2.4, "stranger": 2.45}
KOPF_Z, GESICHT = 1.58, 0.64   # Kopfmitte und Gesichtsradius
KOPF_OBEN = 0.34   # oberster Kopf (von oben): darueber Untertitel und Serienname
SITZ_Z = 0.68      # Sitzflaeche des Sofas
MAX_TEXT = 24
WAND_X = 4.1       # Seitenwaende der Innenraeume bei 4.45
MENGE_ORTE = ((-2.3, 2.0), (2.1, 2.4), (-1.2, 3.0), (1.1, 2.9), (-3.1, 3.6), (3.0, 3.8), (0.1, 3.0), (-1.9, 4.6), (1.9, 4.9))
# je Szenennummer: (zusaetzliches Gieren, zusaetzliche Kamerahoehe); deterministisch
VARIANTEN = ((0.0, 0.0), (0.4, 0.0), (-0.22, -1.1), (-0.42, 0.25), (0.18, 0.9), (0.34, -0.85))


def variante(i, kamera):
    """Leichte Abweichung der Kameraeinstellung fuer Szene i."""
    dg, dh = VARIANTEN[i % len(VARIANTEN)]
    if kamera == "detail":
        dg *= 0.4
    return dg, 0.0 if kamera in ("detail", "over_shoulder", "low", "high") else dh


def von_hinten(szene, i):
    """Index von Bruno, wenn er in dieser Szene von hinten zu sehen ist, sonst None. Nie, wenn sein Mund sich bewegt."""
    if len(szene["figuren"]) > 2 or (szene["kamera"] == "over_shoulder" and len(szene["figuren"]) < 2):
        return None
    for k, f in enumerate(szene["figuren"]):
        if f["id"] == "bruno" and szene["sprecher"] != "bruno" and f["aktion"] not in ("talk", "walk", "hold"):
            if szene["kamera"] == "over_shoulder" or (szene["kamera"] == "wide" and i % 2):
                return k
    return None


def blickfeld(gier, kamera_gier, spiel):
    """Koerperdrehung auf kamera_gier +/- spiel begrenzen, damit das Gesicht sichtbar bleibt."""
    d = (gier - kamera_gier + math.pi) % math.tau - math.pi
    return kamera_gier + max(-spiel, min(spiel, d))


def warne(text):
    print(f"WARNUNG stadt: {text}", flush=True)


def _wahl(wert, erlaubt, rueckfall, was):
    if wert in erlaubt:
        return wert
    if wert is not None:
        warne(f"unbekannt ({was}): {str(wert)[:40]!r}, nehme {rueckfall}")
    return rueckfall


def _aufschrift(roh, requisiten):
    """{requisit: text} nur fuer Requisiten der Szene; "~" vorn = eingeritzt; laenger als MAX_TEXT wird gekuerzt."""
    out = {}
    if not isinstance(roh, dict):
        if roh is not None:
            warne("aufschrift ist kein Objekt, ignoriert")
        return out
    for r, text in roh.items():
        if r not in requisiten or not isinstance(text, str):
            warne(f"aufschrift ignoriert: {str(r)[:40]!r}")
            continue
        ritz = text.startswith("~")
        rein = " ".join("".join(c for c in text.lstrip("~") if c.isprintable()).split())
        if len(rein) > MAX_TEXT:
            warne(f"aufschrift gekuerzt ({r}): {len(rein)} Zeichen")
            rein = rein[:MAX_TEXT].rstrip()
        if rein:
            out[r] = ("~" if ritz else "") + rein
    return out


def normalisiere(szene):
    """Szenen-Dict pruefen und auf bekannte Werte bringen (Rueckfall square/idle/neutral/medium)."""
    s = szene if isinstance(szene, dict) else {}
    figuren, da = [], set()
    for f in s.get("figuren") if isinstance(s.get("figuren"), list) else []:
        fid = f.get("id") if isinstance(f, dict) else None
        if fid not in FIGUREN or fid in da:
            warne(f"Figur uebersprungen: {str(fid)[:40]!r}")
            continue
        if len(figuren) == 4:
            warne("mehr als 4 Figuren, Rest entfaellt")
            break
        da.add(fid)
        figuren.append({"id": fid, "ausdruck": _wahl(f.get("ausdruck"), AUSDRUECKE, "neutral", "ausdruck"),
                        "aktion": _wahl(f.get("aktion"), AKTIONEN, "idle", "aktion"),
                        "platz": _wahl(f.get("platz"), tuple(PLAETZE), "mitte", "platz")})
    req = []
    for r in s.get("requisiten") if isinstance(s.get("requisiten"), list) else []:
        if r in REQUISITEN and r not in req:
            req.append(r)
        elif r not in REQUISITEN:
            warne(f"Requisit uebersprungen: {str(r)[:40]!r}")
    return {"set": _wahl(s.get("set"), SETS, "square", "set"), "zeit": _wahl(s.get("zeit"), ZEITEN, "tag", "zeit"),
            "figuren": figuren, "menge": s.get("menge") is True, "requisiten": req,
            "starr": [i for i in s["starr"] if isinstance(i, str) and (i in da or i == "menge")] if isinstance(s.get("starr"), list) else [],
            "blinzelt": next((i for i in da if i == s.get("blinzelt")), None),
            "aufschrift": _aufschrift(s.get("aufschrift"), req),
            "kamera": _wahl(s.get("kamera"), tuple(KAMERAS), "medium", "kamera"),
            "sprecher": next((i for i in da if i == s.get("sprecher")), None)}


def szenen_liste(job):
    """Je Segment eine normalisierte Szene mit t0/t1; `szene: null` haelt die vorige Szene (gleiches t0, Bewegung laeuft weiter)."""
    segs = job.get("segs") or [{}]
    ende = max(float(job.get("dauer") or 0.0), 1.0)
    out = []
    for i, s in enumerate(segs):
        t0 = 0.0 if i == 0 else float(s.get("start") or 0.0)
        if isinstance(s.get("szene"), dict) or not out:
            out.append({**normalisiere(s.get("szene")), "t0": t0, "t1": ende})
            if len(out) > 1:
                out[-2]["t1"] = t0
    return out


def index_bei(szenen, t):
    i = 0
    for k, s in enumerate(szenen):
        if s["t0"] <= t + 1e-6:
            i = k
    return i


def plaetze(figuren):
    """(x, y) je Figur; doppelt belegte Plaetze ruecken auf den naechsten freien."""
    frei = list(PLAETZE)
    out = []
    for f in figuren:
        p = f["platz"] if f["platz"] in frei else (frei[0] if frei else "hinten")
        if p in frei:
            frei.remove(p)
        out.append(PLAETZE[p])
    return out


def fokus_index(szene):
    ids = [f["id"] for f in szene["figuren"]]
    for wunsch in (szene["sprecher"], "bruno"):
        if wunsch in ids:
            return ids.index(wunsch)
    return 0 if ids else None


# ---------- Anordnung und Bildausschnitt (ohne Blender) ----------
def welt_xy(u, d, gier):
    """Kamerabezogene Koordinaten (u = rechts, d = Tiefe) in Weltkoordinaten."""
    return u * math.cos(gier) - d * math.sin(gier), u * math.sin(gier) + d * math.cos(gier)


def sitzer(szene):
    """Index der Figur, die auf dem Sofa sitzt: Max, sonst die erste, die nicht spricht; nie beim Laufen oder mit Tuer im Bild."""
    req = szene["requisiten"]
    if "sofa" not in req or any(r.startswith("door_") for r in req):
        return None
    da = [k for k, f in enumerate(szene["figuren"]) if f["aktion"] != "walk"]
    for k in da:
        if szene["figuren"][k]["id"] == "max":
            return k
    return next((k for k in da if szene["figuren"][k]["id"] != szene["sprecher"]), None)


def anordnung(szene):
    """Je Figur dict(u, d, hoch): vordere Reihe nebeneinander nach Kopfbreite, ab 3 Figuren hintere Reihe auf einem Podest."""
    figs = szene["figuren"]
    n = len(figs)
    if not n:
        return []
    gr = [GROESSE[f["id"]] for f in figs]
    halb = [HALB[f["id"]] * g for f, g in zip(figs, gr)]
    rang = [{"links": -1.0, "mitte": 0.0, "rechts": 1.0, "hinten": 0.5}[f["platz"]] for f in figs]
    sitz = sitzer(szene)
    wichtig = sorted(range(n), key=lambda k: (figs[k]["aktion"] != "walk", k != sitz, figs[k]["id"] != szene["sprecher"],
                                              figs[k]["platz"] == "hinten", figs[k]["id"] != "bruno", gr[k], k))
    vorn = sorted(wichtig[:2] if n > 2 else wichtig, key=lambda k: (rang[k], k))
    hinten = sorted((k for k in range(n) if k not in vorn), key=lambda k: (rang[k], k))
    u = [0.0] * n
    for a, b in zip(vorn, vorn[1:]):
        u[b] = u[a] + halb[a] + halb[b] + 0.04
    mitte = (min(u[k] - halb[k] for k in vorn) + max(u[k] + halb[k] for k in vorn)) / 2
    for k in vorn:
        u[k] -= mitte
    if len(hinten) == 1:
        u[hinten[0]] = (u[vorn[0]] + u[vorn[1]]) / 2
    elif hinten:
        a, b = hinten
        weit = max((u[vorn[1]] - u[vorn[0]]) / 2, (halb[a] + halb[b]) / 2 + 0.02)
        u[a], u[b] = -weit, weit
    lift = 0.0
    for b in hinten:
        for f in vorn:
            du, summe = abs(u[b] - u[f]), GESICHT * (gr[b] + gr[f])
            lift = max(lift, KOPF_Z * gr[f] + math.sqrt(max(0.0, summe * summe - du * du)) - KOPF_Z * gr[b] + 0.1)
            if du < summe * 0.7:   # Hut und Ohren der vorderen Figur
                lift = max(lift, OBEN[figs[f]["id"]] * gr[f] - 0.2 - (KOPF_Z - GESICHT) * gr[b])
    out = []
    for k in range(n):
        d = 1.1 if k in hinten else (-0.75 if sitz is not None and k != sitz else 0.0)
        hoch = lift if k in hinten else (SITZ_Z - 0.3 * gr[k] if k == sitz else 0.0)
        out.append({"u": u[k], "d": d, "hoch": hoch})
    return out


def kamera_ort(ziel, hoehe, linse, kam_h, gier, anteil=0.5):
    abstand = hoehe * linse / 36.0 * (1.035 - 0.07 * anteil)
    return (ziel[0] + abstand * math.sin(gier), ziel[1] - abstand * math.cos(gier), max(0.22, ziel[2] + kam_h))


def bildpunkt(cp, ziel, linse, ziel_f, p):
    """Weltpunkt -> (x, y) als Anteil des Hochformatbilds, y von oben (Kamera wie in Blender, shift_y = ziel_f - 0.5)."""
    f = [z - c for z, c in zip(ziel, cp)]
    lang = math.sqrt(sum(x * x for x in f))
    f = [x / lang for x in f]
    q = math.hypot(f[0], f[1]) or 1.0
    r = (f[1] / q, -f[0] / q, 0.0)
    o = (r[1] * f[2], -r[0] * f[2], r[0] * f[1] - r[1] * f[0])
    v = [a - c for a, c in zip(p, cp)]
    hoehe = sum(a * b for a, b in zip(v, f)) * 36.0 / linse
    return 0.5 + sum(a * b for a, b in zip(v, r)) / (hoehe * BREITE), ziel_f - sum(a * b for a, b in zip(v, o)) / hoehe


def rahmen(kamera, figuren, lage, gier, kam_h):
    """Ausschnitt fuer die ganze Gruppe: Koepfe ab KOPF_OBEN, Fuesse im Bild. Rueckgabe (ziel, hoehe, ziel_f).
    `lage` = [(x, y, hoch)] in Weltkoordinaten."""
    linse = KAMERAS[kamera][1]
    teile = [(x, y, hoch, GROESSE[f["id"]], OBEN[f["id"]], HALB[f["id"]]) for f, (x, y, hoch) in zip(figuren, lage)]
    oben = max(hoch + o * g for _, _, hoch, g, o, _ in teile)
    us = [(x * math.cos(gier) + y * math.sin(gier), h * g) for x, y, _, g, _, h in teile]
    links, rechts = min(u - h for u, h in us), max(u + h for u, h in us)
    hoehe = max(oben / (0.6 if kamera == "high" else 0.66), (rechts - links) * 1.03 / BREITE)
    mx, my = welt_xy((links + rechts) / 2, 0.0, gier)
    ziel, ziel_f = (mx, my, oben / 2), 0.63
    for _ in range(14):
        cp = kamera_ort(ziel, hoehe, linse, kam_h, gier)
        koepfe = [bildpunkt(cp, ziel, linse, ziel_f, (x, y, hoch + o * g)) for x, y, hoch, g, o, _ in teile]
        ziel_f += KOPF_OBEN - min(p[1] for p in koepfe)
        fuss = max(bildpunkt(cp, ziel, linse, ziel_f, (x, y, max(0.0, hoch)))[1] for x, y, hoch, *_ in teile)
        seiten = []
        for x, y, hoch, g, _, h in teile:
            for s in (-1, 1):
                seiten.append(bildpunkt(cp, ziel, linse, ziel_f, (x + s * h * g * math.cos(gier), y + s * h * g * math.sin(gier),
                                                                   hoch + KOPF_Z * g))[0])
        if fuss <= 0.97 and min(seiten) >= 0.0 and max(seiten) <= 1.0:
            break
        hoehe *= 1.07
    return ziel, hoehe, ziel_f


def schild_ecken(ort, text, pos, skala=1.0, gier=0.0):
    """Mitte und vier Ecken eines Schilds in Weltkoordinaten; `ort` = Eintrag aus AUFSCHRIFT_ORT, `pos` = Ursprung des Requisits."""
    x, y, z, b, h = ort[:5]
    if len(text.lstrip("~")) > 12 and " " in text:
        z, h = z + h * 0.3, h * 1.6   # zwei Zeilen wachsen nach oben, nicht in den Sockel
    out = []
    for dx, dz in ((0, 0), (-1, -1), (1, -1), (-1, 1), (1, 1)):
        px, py = (x + dx * b / 2) * skala, y * skala
        out.append((pos[0] + px * math.cos(gier) - py * math.sin(gier), pos[1] + px * math.sin(gier) + py * math.cos(gier),
                    pos[2] + (z + dz * h / 2) * skala))
    return out


def passe_schild(ziel, hoehe, ziel_f, linse, kam_h, gier, punkte):
    """Bildhoehe so weit vergroessern (Kamera zurueck), bis alle Punkte im Bild liegen."""
    for _ in range(60):
        cp = kamera_ort(ziel, hoehe, linse, kam_h, gier, 1.0)
        bild = [bildpunkt(cp, ziel, linse, ziel_f, p) for p in punkte]
        if all(0.04 <= x <= 0.96 and 0.04 <= y <= 0.96 for x, y in bild):
            break
        hoehe *= 1.05
    return hoehe


def gier_im_raum(gier, hoehe, linse, ziel_x):
    """In Innenraeumen die Kamera zwischen den Seitenwaenden halten (sonst ist nur die Wand im Bild)."""
    abstand = hoehe * linse / 36.0 * 1.035
    links, rechts = (math.asin(max(-1.0, min(1.0, (w - ziel_x) / abstand))) for w in (-WAND_X, WAND_X))
    return max(links, min(rechts, gier))


def tiefe(cp, ziel, punkt):
    """Abstand eines Punkts entlang der Blickachse (Schaerfeebene)."""
    f = [z - c for z, c in zip(ziel, cp)]
    return sum((p - c) * a for p, c, a in zip(punkt, cp, f)) / math.sqrt(sum(a * a for a in f))


# ---------- Blender ----------
HIMMEL = {   # Horizont, Mitte, Zenit, Umgebungslicht (Farbe, Staerke), Sonne (Farbe, Energie, Neigung, Gieren), Aufheller, Belichtung Workbench
    "tag": ("#CFEBFA", "#8CC8F2", "#4E93DC", ("#C9D6F0", 0.75), ("#FFF0D6", 3.1, 48, -32), ("#D6E4FF", 0.7), 1.25),
    "abend": ("#FFB58A", "#C98AB8", "#4F559E", ("#B9A0C8", 0.55), ("#FF9E5C", 2.6, 68, -48), ("#A9A4E8", 0.55), 0.75),
    "nacht": ("#34478A", "#1B2862", "#0B1236", ("#5566B0", 0.42), ("#8FA8FF", 0.85, 42, 28), ("#7E8FE0", 0.35), 0.0),
}


def _welt(sc):
    w = bpy.data.worlds.new("himmel")
    sc.world = w
    w.use_nodes = True
    nt = w.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    tc, sep, rampe = (nt.nodes.new(x) for x in ("ShaderNodeTexCoord", "ShaderNodeSeparateXYZ", "ShaderNodeValToRGB"))
    sicht, licht, mix, weg, aus = (nt.nodes.new(x) for x in ("ShaderNodeBackground", "ShaderNodeBackground", "ShaderNodeMixShader",
                                                             "ShaderNodeLightPath", "ShaderNodeOutputWorld"))
    cr = rampe.color_ramp
    cr.elements[0].position, cr.elements[1].position = 0.03, 0.42
    cr.elements.new(0.17)
    nt.links.new(tc.outputs["Generated"], sep.inputs[0])
    nt.links.new(sep.outputs["Z"], rampe.inputs["Fac"])
    nt.links.new(rampe.outputs["Color"], sicht.inputs["Color"])
    nt.links.new(weg.outputs["Is Camera Ray"], mix.inputs[0])
    nt.links.new(licht.outputs[0], mix.inputs[1])
    nt.links.new(sicht.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], aus.inputs[0])
    return w, cr, licht


def _engine(sc, job):
    engine = job.get("engine", "CYCLES").upper()
    if engine.startswith("WORKBENCH"):
        figur.stelle_engine_ein(sc, engine)
        sc.display.shading.background_type = "WORLD"
    elif engine.startswith("EEVEE"):
        ee = sc.eevee
        ee.taa_render_samples = max(8, min(int(job.get("samples") or 16), 24))
        for a, v in (("use_shadows", True), ("shadow_ray_count", 2), ("shadow_step_count", 6), ("shadow_resolution_scale", 0.75),
                     ("use_raytracing", True), ("ray_tracing_method", "SCREEN"), ("use_fast_gi", True),
                     ("fast_gi_method", "AMBIENT_OCCLUSION_ONLY"), ("fast_gi_distance", 0.9), ("fast_gi_ray_count", 2), ("fast_gi_step_count", 6)):
            try:
                setattr(ee, a, v)
            except (AttributeError, TypeError):
                pass
    sc.view_settings.view_transform = "Standard"


def _sammlung(sc, name, ox=0.0):
    col = bpy.data.collections.new(name)
    sc.collection.children.link(col)
    sets.AKT["col"], sets.AKT["wurzel"] = col, None
    w = sets.leer((ox, 0, 0))
    sets.AKT["wurzel"] = w
    return col, w


def _menge(sc, setname):
    """Statisten im Hintergrund, je Set einmal."""
    col, w = _sammlung(sc, "menge_" + setname)
    r = random.Random(17)
    innen = setname in sets.INNEN
    leute = []
    for i, (x, y) in enumerate(MENGE_ORTE):
        if innen:
            y = min(y * 0.6 + 0.6, 2.6)
            if i > 5:
                continue
        n = r.choice(("pup_a", "pup_b", "bruno", "emma", "teacher", "shopkeeper"))
        farbe = r.choice(("#D9A066", "#9AA4B8", "#E8D3B0", "#B5715A", "#C9B8E0", "#8FB59A"))
        f = figuren.baue_figur(n, w, farbe)
        g = r.uniform(0.62, 0.78)
        f["wurzel"].location, f["wurzel"].scale = (x + r.uniform(-0.2, 0.2), y, 0), (g, g, g)
        f["wurzel"].rotation_euler = (0, 0, -0.18 * x + r.uniform(-0.3, 0.3))
        leute.append((f, r.choice(("neutral", "happy", "neutral", "suspicious")), i + 3))
    return {"col": col, "w": w, "leute": leute}


def main():
    job = mg.lade_job()
    sc = mg.basis(job, glow=False)
    _engine(sc, job)
    wb = sc.render.engine == "BLENDER_WORKBENCH"
    fps = job["fps"]
    rms = mg.Rms(job.get("rms"), job.get("rms_hz", 60))
    szenen = szenen_liste(job)
    welt, rampe, umgebung = _welt(sc)

    def sonne(name, winkel, schatten):
        d = bpy.data.lights.new(name, "SUN")
        d.angle = math.radians(winkel)
        d.use_shadow = schatten
        o = bpy.data.objects.new(name, d)
        sc.collection.objects.link(o)
        return d, o
    sd, so = sonne("sonne", 9, True)
    fd, fo = sonne("aufheller", 40, False)
    fo.rotation_euler = (math.radians(78), 0, math.radians(30))
    ad = bpy.data.lights.new("gesicht", "AREA")
    ad.size, ad.color, ad.use_shadow = 2.0, lin("#FFD9AE")[:3], False
    ao = bpy.data.objects.new("gesicht", ad)
    sc.collection.objects.link(ao)
    cd = bpy.data.cameras.new("cam")
    cd.sensor_fit, cd.sensor_height, cd.clip_end = "VERTICAL", 36.0, 300
    cam = bpy.data.objects.new("cam", cd)
    sc.collection.objects.link(cam)
    sc.camera = cam

    welten, leute, dinge, mengen = {}, {}, {}, {}
    for s in szenen:
        n = s["set"]
        if n not in welten:
            sets.AKT["lichter"] = []
            col, w = _sammlung(sc, "set_" + n, len(welten) * 200.0)
            sets.SET_BAUER[n]()
            welten[n] = {"col": col, "ox": w.location.x, "lichter": sets.AKT["lichter"]}
        for f in s["figuren"]:
            if f["id"] not in leute:
                col, w = _sammlung(sc, "fig_" + f["id"])
                leute[f["id"]] = {"col": col, **figuren.baue_figur(f["id"], w)}
                leute[f["id"]]["halter"] = w
        for r in s["requisiten"]:
            if r not in dinge:
                col, w = _sammlung(sc, "req_" + r)
                sets.REQ_BAUER[r]()
                dinge[r] = {"col": col, "w": w}
        if s["menge"] and n not in mengen:
            mengen[n] = _menge(sc, n)
    # Sockel fuer die Detail-Einstellung
    sockel_col, sockel = _sammlung(sc, "sockel")
    sets.kasten((0, 0, 0.3), (0.95, 0.7, 0.6), "#B5835A", 0.05)
    sets.kasten((0, 0, 0.62), (1.05, 0.8, 0.06), "#D9A86C", 0.02)
    podeste = []
    for n in range(2):
        col, w = _sammlung(sc, f"podest{n}")
        sets.kasten((0, 0, 0.5), (1.0, 0.8, 1.0), "#B5835A", 0.03)
        podeste.append((col, w))
    tisch_col, tisch = _sammlung(sc, "tisch")
    sets.tisch()
    spiegel_col, spiegel = _sammlung(sc, "spiegel")
    sets.spiegelrahmen()
    schriften = {}
    for s in szenen:
        for r, text in s["aufschrift"].items():
            if (r, text) not in schriften:
                col, w = _sammlung(sc, f"schrift{len(schriften)}")
                w.parent = dinge[r]["w"]
                sets.aufschrift(r, text, job.get("font"))
                schriften[(r, text)] = col
    alle = [x["col"] for g in (welten, leute, dinge, mengen) for x in g.values()] + [sockel_col, tisch_col, spiegel_col]
    alle += [c for c, _ in podeste] + list(schriften.values())
    samples = sc.eevee.taa_render_samples
    stand = {"zeit": None, "set": None, "pegel": 0.0}

    def licht_stellen(zeit, welt_set, innen):
        if stand["zeit"] == zeit and stand["set"] == welt_set:
            return
        stand["zeit"], stand["set"] = zeit, welt_set
        h, m, z, amb, (sf, se, neig, gier), (ff, fe), bel = HIMMEL[zeit]
        for el, f in zip(rampe.elements, (h, m, z)):
            el.color = lin(f)
        welt.color = [c * (2.0 ** -bel if wb else 1.0) for c in lin(m)[:3]]   # Workbench: Belichtung nicht auf den Himmel
        sets.stelle_zeit(zeit)
        umgebung.inputs["Color"].default_value = lin("#D8D2E0" if innen and zeit == "tag" else amb[0])
        umgebung.inputs["Strength"].default_value = amb[1] * (0.8 if innen else 1.0)
        sd.color, sd.energy = lin(sf)[:3], se * (0.6 if innen else 1.0)
        so.rotation_euler = (math.radians(neig), 0, math.radians(gier))
        fd.color, fd.energy = lin(ff)[:3], fe
        if welt_set == "cellar":
            sd.energy *= 0.45
            umgebung.inputs["Strength"].default_value = 0.3
        for d, e, ist_innen in welten[welt_set]["lichter"]:
            d.energy = e * ({"tag": 0.4, "abend": 0.75, "nacht": 0.85} if ist_innen else {"tag": 0.0, "abend": 0.6, "nacht": 1.3})[zeit]
        ad.energy = {"tag": 0.0, "abend": 14.0, "nacht": 30.0}[zeit]
        if wb:
            sc.view_settings.exposure = bel

    def handler(szene_bl, *_):
        t = szene_bl.frame_current / fps
        i = index_bei(szenen, t)
        s = szenen[i]
        lt, dauer = t - s["t0"], max(s["t1"] - s["t0"], 0.5)
        anteil = min(1.0, max(0.0, lt / dauer))
        ws = welten[s["set"]]
        ox = ws["ox"]
        licht_stellen(s["zeit"], s["set"], s["set"] in sets.INNEN)
        for c in alle:
            c.hide_render = True
        ws["col"].hide_render = False
        stand["pegel"] = stand["pegel"] * 0.35 + min(1.0, rms(t) * 1.15) * 0.65
        kam = s["kamera"]
        figs = s["figuren"]
        spiegeln = "mirror" in s["requisiten"] and bool(figs)
        fi = fokus_index(s)
        hinten = None if spiegeln else von_hinten(s, i)
        dg, dh = variante(i, kam)
        kam_gier = 0.0 if spiegeln else (KAMERAS[kam][3] + dg) * (0.7 if s["set"] in sets.INNEN else 1.0)
        if not wb and s["set"]:
            sc.eevee.taa_render_samples = min(32, samples + 4) if kam == "detail" else samples   # Raster in der Unschaerfe
        sitz = None if spiegeln or kam == "detail" else sitzer(s)
        plan = anordnung(s)
        if spiegeln:   # nur die Figur, frontal im Rahmen
            plan = [{"u": 0.0, "d": 0.0, "hoch": 0.0}]
            figs = [figs[fi]]
            fi = 0
        lage, hoch = [], []
        for k, (f, p) in enumerate(zip(figs, plan)):
            u, d = p["u"], p["d"]
            gier = kam_gier - 0.12 * max(-1.0, min(1.0, u))
            if f["aktion"] == "walk" and not spiegeln:
                if len(figs) == 1:   # schraeg auf die Kamera zu
                    schraeg = 0.55 if f["platz"] != "rechts" else -0.55
                    weg = 0.55 * min(lt, 4.0) - 1.0
                    u, d = u + math.sin(schraeg) * weg, d - math.cos(schraeg) * weg
                    gier = kam_gier + schraeg
                elif not p["hoch"]:   # nur in der Tiefe, die Nachbarn bleiben frei
                    d += 0.3 * (1.5 - min(lt, 3.0))
            if f["aktion"] == "turn_away" and not spiegeln:
                gier = math.pi + kam_gier - 0.3 * (1 if u <= 0 else -1)
            x, y = welt_xy(u, d, kam_gier)
            lage.append([x, y, gier])
            hoch.append(p["hoch"])
        if kam == "over_shoulder" and lage and not spiegeln:
            if len(lage) == 1:   # allein: halbseitlich von vorn
                lage[0][2] = kam_gier + 0.5
            else:
                if hinten == fi:   # Bruno hoert zu: Schaerfe auf die anderen
                    fi = next(k for k in range(len(lage)) if k != hinten)
                zu = hinten if hinten is not None else next((k for k in range(len(lage)) if k != fi and k != sitz
                                                            and figs[k]["aktion"] not in ("talk", "walk", "hold")), None)
                if zu is not None and len(lage) == 2:   # Zuhoerer vorn, halb mit dem Ruecken zur Kamera
                    lage[zu][0], lage[zu][1] = welt_xy(plan[zu]["u"], plan[zu]["d"] - 0.7, kam_gier)
                    lage[zu][2] = math.pi + kam_gier + (0.6 if plan[zu]["u"] < 0 else -0.6)
        elif hinten is not None:
            lage[hinten][2] = math.pi + kam_gier - 0.4
        for k, f in enumerate(figs):
            if f["id"] == s["sprecher"] and not spiegeln:
                lage[k][2] = blickfeld(lage[k][2], kam_gier, 0.7 if f["aktion"] == "walk" else 0.35)
        nr = 0
        for k, (f, (x, y, gier)) in enumerate(zip(figs, lage)):
            fig = leute[f["id"]]
            fig["col"].hide_render = False
            g = fig["gr"]
            fig["halter"].location = (ox + x, y, hoch[k])
            fig["halter"].rotation_euler = (0, 0, gier)
            fig["halter"].scale = (g, g, g)
            fig["lt"] = lt
            fig["sitzt"] = k == sitz
            fig["spiegel"] = spiegeln
            fig["nick_max"] = 0.2 if kam == "high" else 1.0
            figuren.bewege(fig, t, f["ausdruck"], "idle" if spiegeln else f["aktion"], s["sprecher"] == f["id"], stand["pegel"], k,
                           starr=f["id"] in s["starr"], blinzelt=f["id"] not in s["starr"] or f["id"] == s["blinzelt"])
            if plan[k]["d"] > 1.0 and hoch[k] > 0.05 and kam != "detail":
                col, w = podeste[nr]
                nr += 1
                col.hide_render = False
                w.location, w.rotation_euler = (ox + x, y, 0), (0, 0, kam_gier)
                w.scale = (1.7 * HALB[f["id"]] * g, 1.0, hoch[k])
        if spiegeln:
            g = leute[figs[0]["id"]]["gr"]
            spiegel_col.hide_render = False
            spiegel.location, spiegel.scale = (ox, 0, 0), (g, g, g)
        if s["menge"]:
            me = mengen[s["set"]]
            me["col"].hide_render = spiegeln
            mx, my = welt_xy(0.0, 1.1 if any(p["d"] > 1.0 for p in plan) else 0.0, kam_gier)
            me["w"].location = (ox + mx, my, 0)
            me["w"].rotation_euler = (0, 0, kam_gier)
            for fig, ausdruck, num in me["leute"]:
                figuren.bewege(fig, t, ausdruck, "idle", False, 0.0, num, starr="menge" in s["starr"], blinzelt="menge" not in s["starr"])
        # Ausschnitt
        hoehe_bild, linse, kam_h, _, ziel_f, blende = KAMERAS[kam]
        us = [x * math.cos(kam_gier) + y * math.sin(kam_gier) for x, y, _ in lage]
        if spiegeln:
            g = leute[figs[0]["id"]]["gr"]
            linse, kam_h, ziel_f, blende, dh = 55, 0.15, 0.62, None, 0.0
            ziel, hoehe_bild = [0.0, 0.0, 1.5 * g], 4.6 * max(1.0, 0.85 * g)
        elif fi is not None and kam != "detail" and (len(lage) > 1 or kam in ("wide", "high", "tracking")):
            kam_h += max(0.0, dh) * 0.5
            dh = 0.0
            z_, hoehe_bild, ziel_f = rahmen(kam, figs, [(x, y, h) for (x, y, _), h in zip(lage, hoch)], kam_gier, kam_h)
            ziel = list(z_)
        elif fi is not None:
            fx, fy, _ = lage[fi]
            g = leute[figs[fi]["id"]]["gr"]
            ziel = [fx, fy, {"close": 1.56, "over_shoulder": 1.4}.get(kam, 1.22) * g + hoch[fi]]
            if kam in ("close", "medium", "over_shoulder"):
                hoehe_bild *= max(0.85, g) if kam == "close" else max(1.0, 0.4 + 0.6 * g)
            elif g > 1.0:
                hoehe_bild *= 0.5 + 0.5 * g
            if hoch[fi]:
                hoehe_bild = max(hoehe_bild, 4.6)
        elif s["requisiten"]:
            gross = s["requisiten"][0] in sets.GROSS
            ziel = [0.0, 1.3 if gross else -0.4, 1.2 if gross else 0.45]
            hoehe_bild = min(hoehe_bild, 5.6 if gross else 3.4)
            if "cake" == s["requisiten"][0] and s["set"] in sets.INNEN:
                ziel[2] = 0.95
        else:   # Landschaft
            ziel = [0.0, 3.0, 1.6]
            hoehe_bild = max(hoehe_bild, 7.6)
            ziel_f, blende, kam_h = 0.62, None, max(kam_h, 1.2)
        # Requisiten
        haelt = next((k for k, f in enumerate(figs) if f["aktion"] == "hold"), None)
        detail = kam == "detail" and s["requisiten"]
        motiv = None
        frei = 0
        schilder = []
        for n, r in enumerate(s["requisiten"]):
            if spiegeln:
                break   # nur der Rahmen
            d = dinge[r]
            d["col"].hide_render = False
            text = s["aufschrift"].get(r)
            if text:
                schriften[(r, text)].hide_render = False
            gross = r in sets.GROSS
            d["w"].rotation_euler = (0, 0, 0)
            d["w"].scale = (1, 1, 1)
            if detail and n == 0 and not (s["set"] == "house_front" and r.startswith("door_")):
                if gross:
                    ort = (0.0, -0.6 if r != "sofa" else 0.2, 0.0)
                    motiv = (ort[0], ort[1], 1.2 if r != "sofa" else 0.7)
                else:
                    sockel_col.hide_render = False
                    sockel.location = (ox, -1.7, 0)
                    ort = (0.0, -1.7, 0.65)
                    d["w"].scale = (1.35, 1.35, 1.35)
                    d["w"].rotation_euler = (0, 0, 0.25 * math.sin(t * 0.9))
                    motiv = (0.0, -1.7, 0.95)
            elif r == "sofa" and sitz is not None:
                x, y = welt_xy(plan[sitz]["u"], 0.1, kam_gier)
                ort = (x, y, 0.0)
                d["w"].rotation_euler = (0, 0, kam_gier)
            elif n == 0 and haelt is not None and not gross:
                x, y, gier = lage[haelt]
                g = leute[figs[haelt]["id"]]["gr"]
                lx, ly = 0.47 * g, -0.62 * g
                if text and len(figs) == 1:   # ganz im Bild: vor die Brust
                    lx, ly = 0.12 * g, -0.78 * g
                ort = (x + lx * math.cos(gier) - ly * math.sin(gier), y + lx * math.sin(gier) + ly * math.cos(gier),
                       0.73 * g + hoch[haelt])
                d["w"].rotation_euler = (0, 0, kam_gier if text else gier)
                if text:
                    d["w"].scale = (1.35, 1.35, 1.35)
            elif s["set"] == "house_front" and r.startswith("door_"):   # in die Haustuer setzen
                ort = (-0.43, 2.9, 0.24)
                d["w"].scale = (0.56, 0.6, 0.56)
                if detail and n == 0:
                    motiv = (-0.43, 2.9, 0.95)
            elif r == "sofa":
                ort = (0.0, 1.0, 0.0)
            elif gross:
                ort = (1.15 if figs else 0.0, 1.3, 0.0)
            elif text and figs and kam in ("close", "medium", "over_shoulder") and len(figs) == 1:
                # beschriftetes Requisit gross vor die Brust, damit man es lesen kann
                x, y = welt_xy((us[0] if us else 0.0), -0.95, kam_gier)
                ziel_f = 0.46
                ort = (x, y, max(0.0, ziel[2] - (0.95 if kam == "close" else 1.15)))
                d["w"].rotation_euler = (0, 0, kam_gier)
                d["w"].scale = (1.35, 1.35, 1.35)
            else:
                if not figs:
                    x, y = ((-0.5 + 0.55 * n) if len(s["requisiten"]) > 1 else 0.0), -0.4
                    d["w"].scale = (1.6, 1.6, 1.6)
                else:
                    u = (0.55, -0.55, 1.15, -1.15)[frei % 4]
                    if len(figs) == 2 and frei == 0:
                        u = sum(us) / 2
                    x, y = welt_xy(u, -0.8, kam_gier)
                    d["w"].rotation_euler = (0, 0, kam_gier)
                    if text:
                        d["w"].scale = (1.3, 1.3, 1.3)
                    frei += 1
                ort = (x, y, 0.0)
                if r == "cake" and s["set"] in sets.INNEN:   # nie auf den Fussboden
                    tisch_col.hide_render = False
                    tisch.location = (ox + x, y, 0)
                    ort = (x, y, sets.TISCH_Z)
            d["w"].location = (ox + ort[0], ort[1], ort[2])
            if text:
                schilder.append(schild_ecken(sets.AUFSCHRIFT_ORT[r], text, d["w"].location, d["w"].scale[0], d["w"].rotation_euler[2]))
        # Kamera
        if motiv:
            ziel = list(motiv)
            if s["requisiten"][0] in sets.GROSS:
                hoehe_bild = 2.8 if s["set"] == "house_front" and s["requisiten"][0].startswith("door_") else 4.6
        g_ = kam_gier + 0.022 * math.sin(t * 0.8)
        kam_h += dh * min(1.0, hoehe_bild / 4.5)
        vz = Vector((ox + ziel[0] + (0.05 * math.sin(t * 0.6)), ziel[1], ziel[2]))
        if schilder:   # beschriftete Requisiten immer ganz im Bild
            hoehe_bild = passe_schild((vz.x, vz.y, vz.z), hoehe_bild, ziel_f, linse, kam_h, g_, [p for e in schilder for p in e])
        if s["set"] in sets.INNEN:
            g_ = gier_im_raum(g_, hoehe_bild, linse, vz.x - ox)
        cp = Vector(kamera_ort((vz.x, vz.y, vz.z), hoehe_bild, linse, kam_h + 0.03 * math.sin(t * 0.7), g_, anteil))
        z = vz.z
        cam.location = cp
        cam.rotation_euler = (vz - cp).to_track_quat("-Z", "Y").to_euler()
        cd.lens, cd.shift_y = linse, ziel_f - 0.5
        cd.dof.use_dof = blende is not None
        if blende is not None:
            # Schaerfe auf die Augenebene, etwas vor der Motivmitte
            cd.dof.focus_distance = max(0.5, (vz - cp).length - 0.4)
            cd.dof.aperture_fstop = blende
            if schilder:   # Schaerfe auf dem ersten Schild
                cd.dof.focus_distance = max(0.5, tiefe(tuple(cp), tuple(vz), schilder[0][0]))
                cd.dof.aperture_fstop = max(blende, 0.8 if kam == "detail" else 1.4)
        ao.location = (vz.x - 1.3, ziel[1] - 2.2, z + 1.2)
        ao.rotation_euler = (vz - Vector(ao.location)).to_track_quat("-Z", "Y").to_euler()

    bpy.app.handlers.frame_change_pre.append(handler)
    mg.rendere(job)


if bpy is not None:
    from mathutils import Vector

    import figur
    import stadt_figuren as figuren
    import stadt_sets as sets

if bpy is not None and __name__ == "__main__":
    main()
