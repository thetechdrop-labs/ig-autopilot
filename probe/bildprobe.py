#!/usr/bin/env python3
"""Probebilder fuer config.stadt.optik (Stufe 1). Liegt im Repo unter probe/ neben szenen.json.

Aussen (Runner):  python3 probe/bildprobe.py --blender <bin> --aus <ordner>      (braucht Pillow und PyYAML)
Innen (Blender):  blender -b --factory-startup --python probe/bildprobe.py -- job.json

Laeufe: `ohne` (alle Schalter aus = bisher) und `mit` (alle drei an), jede Szene zweimal (der erste Durchgang baut die Shader und
zaehlt nicht); `kante` und `kante_frei` setzen nur das Kantenlicht dazu, mit und ohne Light Linking (Test des Linking).
Mit --profil stattdessen nur die Profilbilder (profil.py, profil.json)."""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

HIER = Path(__file__).resolve().parent
WURZEL = HIER.parent
SKRIPTE = WURZEL / "autopilot" / "dreid_blender"
FPS = 30
LAEUFE = {"ohne": None, "mit": {"tonwert": True, "licht": True, "nah": True},
          "kante": {"licht": True, "nur_kante": True}, "kante_frei": {"licht": "ohne_linking", "nur_kante": True}}


def baue_jobs(szenen, aus):
    """{lauf: job}. Szene k belegt Sekunde k (zweiter Durchgang ab Sekunde n), gerendert wird je Sekunde ein Bild."""
    n = len(szenen)
    liste = [e["szene"] for e in szenen] * 2
    jobs = {}
    for name, optik in LAEUFE.items():
        jobs[name] = {"art": "stadt", "fps": FPS, "aufloesung": [720, 1280], "samples": 12, "engine": "BLENDER_EEVEE_NEXT",
                      "dauer": float(2 * n), "frames": 2 * n * FPS, "schritt": FPS,
                      "von": bildnummer(n) if name.startswith("kante") else FPS // 2, "bis": bildnummer(2 * n - 1),
                      "rms": [0.0], "rms_hz": 60, "design": {}, "ausgabe": str(Path(aus) / "roh" / name),
                      "segs": [{"start": float(k), "dauer": 1.0, "szene": s} for k, s in enumerate(liste)]}
        if optik:
            jobs[name]["optik"] = optik
    return jobs


def bildnummer(sekunde):
    return sekunde * FPS + FPS // 2


def fertig(bild, zeit, nach_zeit):
    """Rohbild wie im fertigen Video: Tonwert und Saettigung aus reel.py (ohne Zoom und Text)."""
    from PIL import ImageEnhance
    from autopilot import reel
    hell, anteil, satt = reel.stadt_look(zeit, nach_zeit)
    im = bild.convert("RGB")
    return ImageEnhance.Color(im.point(reel.stadt_tonwert(im.resize((90, 160)), hell, anteil) * 3)).enhance(satt)


def geaendert(a, b, schwelle=6):
    """Anteil der Bildpunkte (0-1), die sich in mindestens einem Farbkanal um mehr als `schwelle` unterscheiden."""
    from PIL import ImageChops
    r, g, bl = ImageChops.difference(a.convert("RGB"), b.convert("RGB")).split()
    h = ImageChops.lighter(ImageChops.lighter(r, g), bl).histogram()
    return sum(h[schwelle + 1:]) / sum(h)


def urteil(verbunden, frei):
    """Wirkt Light Linking? Verbunden darf nur Figuren und Requisiten treffen, also deutlich weniger Flaeche als ohne Linking."""
    if frei < 0.01:
        return "nicht beurteilbar (ohne Linking kaum Aenderung)"
    return "Light Linking wirkt" if verbunden < 0.6 * frei else "Light Linking wirkt NICHT: Schalter licht auf ohne_linking"


def in_blender():
    import bpy
    sys.path.insert(0, str(SKRIPTE))
    import stadt
    zeiten, stand = {}, {}

    @bpy.app.handlers.persistent   # ueberlebt read_factory_settings in mg.basis
    def start(*_):
        stand["t"] = time.monotonic()

    @bpy.app.handlers.persistent
    def bild(sc, *_):
        jetzt = time.monotonic()
        zeiten[sc.frame_current] = round(jetzt - stand["t"], 2)
        stand["t"] = jetzt

    bpy.app.handlers.render_init.append(start)
    bpy.app.handlers.render_write.append(bild)
    job = stadt.mg.lade_job()
    if job.get("profil"):
        import bmesh
        sys.path.insert(0, str(HIER))
        import profil
        profil.haenge_ein(stadt, bpy, bmesh)
    stadt.main()
    Path(job["ausgabe"], "zeiten.json").write_text(json.dumps(zeiten), encoding="utf-8")


def lauf(blender, name, job, timeout=900):
    ordner = Path(job["ausgabe"])
    ordner.mkdir(parents=True, exist_ok=True)
    jobpfad = ordner / "job.json"
    jobpfad.write_text(json.dumps(job), encoding="utf-8")
    cmd = [blender, "-b", "--factory-startup", "--python-exit-code", "1", "--python", str(Path(__file__).resolve()), "--", str(jobpfad)]
    if shutil.which("xvfb-run"):
        cmd = ["xvfb-run", "-a", "-s", "-screen 0 1280x1024x24"] + cmd
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", timeout=timeout)
    (ordner.parent / f"{name}.log").write_text(p.stdout, encoding="utf-8")
    print(f"--- {name}: rc {p.returncode}")
    print("\n".join(z for z in p.stdout.splitlines() if "WARNUNG" in z))
    # Fehler im Bild-Handler beenden Blender nicht: darum das Log pruefen
    if p.returncode or "Traceback" in p.stdout or not (ordner / "zeiten.json").is_file():
        print(p.stdout[-6000:])
        return False
    return True


def bericht(szenen, aus):
    from PIL import Image, ImageStat
    n, roh, bilder = len(szenen), Path(aus) / "roh", Path(aus) / "bilder"
    (bilder / "roh").mkdir(parents=True, exist_ok=True)
    zeit = {k: json.loads((roh / k / "zeiten.json").read_text()) for k in ("ohne", "mit")}
    zeilen = ["| Bild | ohne s | mit s | Zeit | Helligkeit ohne | Helligkeit mit | Kante: geaendert | ohne Linking | Linking |",
              "|---|---|---|---|---|---|---|---|---|"]
    summe, anteile = {"ohne": 0.0, "mit": 0.0}, {"kante": 0.0, "kante_frei": 0.0}
    for k, e in enumerate(szenen):
        nr, name = bildnummer(n + k), e["name"]
        t = {x: zeit[x][str(nr)] for x in summe}
        hell, im = {}, {}
        for x, optik in LAEUFE.items():
            quelle = roh / x / f"f_{nr:04d}.png"
            shutil.copy(quelle, bilder / "roh" / f"{name}_{x}.png")
            im[x] = Image.open(quelle).convert("RGB")
            end = fertig(im[x], e["szene"]["zeit"], bool(optik and optik.get("tonwert")))
            end.save(bilder / f"{name}_{x}.png")
            hell[x] = ImageStat.Stat(end.convert("L")).mean[0]
        d = {x: geaendert(im[x], im["ohne"]) for x in anteile}
        for x in summe:
            summe[x] += t[x]
        for x in anteile:
            anteile[x] += d[x] / n
        zeilen.append(f"| {name} | {t['ohne']} | {t['mit']} | {100 * (t['mit'] / max(t['ohne'], 0.01) - 1):+.0f} % | "
                      f"{hell['ohne']:.0f} | {hell['mit']:.0f} | {d['kante']:.0%} | {d['kante_frei']:.0%} | "
                      f"{urteil(d['kante'], d['kante_frei'])} |")
    zeilen += ["", f"Zusammen: ohne {summe['ohne']:.1f} s, mit {summe['mit']:.1f} s "
                   f"({100 * (summe['mit'] / max(summe['ohne'], 0.01) - 1):+.0f} %, Ziel hoechstens +25 %).",
               f"Ueber alle Bilder: {urteil(anteile['kante'], anteile['kante_frei'])} (Faustregel, Bilder ansehen)."]
    text = "\n".join(zeilen) + "\n"
    (bilder / "zeiten.md").write_text(text, encoding="utf-8")
    print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(text)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--blender", required=True)
    ap.add_argument("--aus", required=True)
    ap.add_argument("--profil", action="store_true")
    a = ap.parse_args()
    sys.path.insert(0, str(WURZEL))
    from autopilot import reel  # noqa: F401  fehlt ein Paket, dann vor dem Rendern abbrechen
    if a.profil:
        sys.path.insert(0, str(HIER))
        import profil
        aus = Path(a.aus).resolve()
        job = profil.baue_job(json.loads((HIER / "profil.json").read_text(encoding="utf-8")), aus)
        if not lauf(a.blender, "profil", job, 1500):   # 64 Samples auf der CPU
            sys.exit("Lauf profil fehlgeschlagen")
        profil.bericht(job, aus, fertig)
        return
    szenen = json.loads((HIER / "szenen.json").read_text(encoding="utf-8"))
    jobs = baue_jobs(szenen, Path(a.aus).resolve())
    for name, job in jobs.items():
        if not lauf(a.blender, name, job):
            sys.exit(f"Lauf {name} fehlgeschlagen")
    bericht(szenen, Path(a.aus).resolve())


if __name__ == "__main__":
    try:
        import bpy  # noqa: F401
    except ImportError:
        main()
    else:
        in_blender()
