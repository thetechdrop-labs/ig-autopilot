#!/usr/bin/env python3
"""Probebilder aus probe/szenen.json. Liegt im Repo unter probe/.

Aussen (Runner):  python3 probe/bildprobe.py --blender <bin> --aus <ordner>      (braucht Pillow und PyYAML)
Innen (Blender):  blender -b --factory-startup --python probe/bildprobe.py -- job.json

Ein Lauf mit der Optik der Serie (config.yaml stadt.optik und stadt.tempo): der Auftrag entsteht wie beim echten Rendern
(reel.stadt_segmente, dreid.job_aus), nur ohne Ton. Je Szene drei Bilder (nach 1/6, 1/2 und 5/6 der Dauer) wie im fertigen Film
und ein Bogen mit den dreien nebeneinander. baue_jobs/bericht: frueherer Vergleich ohne/mit Optik.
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


def baue_film_job(szenen, aus, config):
    """(job, {name: [3 Bildnummern]}): alle Szenen als eine Folge. Alle Szenen dauern gleich lang, damit die Bilder
    (von, schritt, bis) in gleichem Abstand liegen: je Szene bei 1/6, 1/2 und 5/6."""
    from autopilot import dreid, reel
    cfg = dreid.stadt_config(config)
    dauern = {e["dauer"] for e in szenen}
    if len(dauern) != 1:
        raise ValueError("szenen.json: alle Szenen brauchen dieselbe dauer")
    dauer, fps = float(dauern.pop()), int(cfg["render_fps"])
    je = round(dauer * fps)
    if je % 6 or abs(je - dauer * fps) > 1e-6:
        raise ValueError("szenen.json: dauer * render_fps muss eine durch 6 teilbare ganze Zahl sein")
    segs = reel.stadt_segmente({"szenen": [e["szene"] for e in szenen]})
    for k, seg in enumerate(segs):   # Platzhalterwoerter: die Schnitte liegen wie im Film an Wortgrenzen
        seg.update(start=k * dauer, dauer=dauer, woerter=reel.wortzeiten("eins zwei drei vier fuenf sechs sieben acht", k * dauer, dauer))
    job = dreid.job_aus("stadt", segs, len(segs) * dauer, None, None, cfg, str(Path(aus) / "roh" / "film"),
                        dreid.waehle_engine("stadt", cfg))
    job.update(von=je // 6, schritt=je // 3, bis=len(segs) * je - je // 6)
    bilder = {e["name"]: [k * je + je // 6 + n * (je // 3) for n in range(3)] for k, e in enumerate(szenen)}
    return job, bilder


def nur_teil(job, bilder, szenen, teil, teile):
    """Schneidet den Job auf den zusammenhaengenden Teil `teil` (ab 0) von `teile` zu. Szenennummern und Bildnummern bleiben gleich."""
    grenzen = [round(k * len(szenen) / teile) for k in range(teile + 1)]
    auswahl = szenen[grenzen[teil]:grenzen[teil + 1]]
    if not auswahl:
        raise ValueError("bildprobe: mehr Teile als Szenen")
    nummern = [n for e in auswahl for n in bilder[e["name"]]]
    job.update(von=nummern[0], bis=nummern[-1])
    return job, auswahl


def nur_probe(job, datei):
    """Optionale Datei, die nur in diesem Klon liegt: "aufloesung" [breite, hoehe]; "tempo": null = je Szene nur die Szenenkamera."""
    if datei.is_file():
        werte = json.loads(datei.read_text(encoding="utf-8"))
        if "aufloesung" in werte:
            job["aufloesung"] = [int(x) for x in werte["aufloesung"]]
        if "tempo" in werte and werte["tempo"] is None:
            job.pop("tempo", None)
    return job


def bogen(bilder, abstand=12):
    """Bilder gleicher Groesse nebeneinander."""
    from PIL import Image
    b, h = bilder[0].size
    blatt = Image.new("RGB", (len(bilder) * b + (len(bilder) - 1) * abstand, h), (255, 255, 255))
    for k, im in enumerate(bilder):
        blatt.paste(im, (k * (b + abstand), 0))
    return blatt


def film_bericht(job, bilder, szenen, aus):
    """Einzelbilder wie im fertigen Film, je Szene ein Bogen und die Sekunden je Bild."""
    from PIL import Image
    roh, ziel = Path(job["ausgabe"]), Path(aus) / "bilder"
    ziel.mkdir(parents=True, exist_ok=True)
    zeiten = json.loads((roh / "zeiten.json").read_text())
    nach_zeit = bool((job.get("optik") or {}).get("tonwert"))
    zeilen, summe = ["| Bild | Sekunden je Bild (Anfang, Mitte, Ende) |", "|---|---|"], 0.0
    for e in szenen:
        name, fertige = e["name"], []
        for n, nr in enumerate(bilder[name], 1):
            im = fertig(Image.open(roh / f"f_{nr:04d}.png"), e["szene"]["zeit"], nach_zeit)
            im.save(ziel / f"{name}_{n}.jpg", quality=92)
            fertige.append(im)
        blatt = bogen(fertige)
        blatt.resize((blatt.width // 3, blatt.height // 3)).save(ziel / f"{name}_bogen.jpg", quality=88)
        t = [zeiten[str(nr)] for nr in bilder[name]]
        summe += sum(t)
        zeilen.append(f"| {name} | {', '.join(str(x) for x in t)} |")
    zeilen += ["", f"{3 * len(szenen)} Bilder, zusammen {summe:.0f} s (das erste enthaelt den Shader-Bau)."]
    text = "\n".join(zeilen) + "\n"
    (ziel / "zeiten.md").write_text(text, encoding="utf-8")
    print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(text)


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


def anfang(blender, aus, nummer):
    """Filmanfang: probe/anfang/<nummer>.json (fertiger Auftrag), je halbe Sekunde ein Bild bis 2,5 s."""
    from PIL import Image
    from autopilot import dreid
    job = json.loads((HIER / "anfang" / f"{nummer}.json").read_text(encoding="utf-8"))
    schriften = dreid.ROOT / "assets" / "fonts"
    if os.environ.get("ANFANG_TEIL"):   # alle Bilder von Szene 1, auf mehrere Rechner verteilt; roh, ohne Tonwerte
        teil, teile = (int(x) for x in os.environ["ANFANG_TEIL"].split("/"))
        letztes = int(job["segs"][1]["start"] * job["fps"]) + 1
        job.update(ausgabe=str(aus / "roh" / "film"), font=str(schriften / "Inter.ttf"), font_mono=str(schriften / "JetBrainsMono.ttf"),
                   von=teil, schritt=teile, bis=letztes)
        if not lauf(blender, "film", job, 2400):
            sys.exit("Lauf film fehlgeschlagen")
        ziel = aus / "bilder"
        ziel.mkdir(parents=True, exist_ok=True)
        for p in sorted((aus / "roh" / "film").glob("f_*.png")):
            Image.open(p).convert("RGB").save(ziel / f"v{nummer}_{p.stem[2:]}.jpg", quality=97, subsampling=0)
        return
    schritt = job["fps"] // 2
    job.update(ausgabe=str(aus / "roh" / "film"), font=str(schriften / "Inter.ttf"), font_mono=str(schriften / "JetBrainsMono.ttf"),
               von=0, schritt=schritt, bis=5 * schritt)
    if not lauf(blender, "film", job, 2400):
        sys.exit("Lauf film fehlgeschlagen")
    ziel = aus / "bilder"
    ziel.mkdir(parents=True, exist_ok=True)
    nach_zeit = bool((job.get("optik") or {}).get("tonwert"))
    for n in range(6):
        t = n * schritt / job["fps"]
        szene = [s["szene"] for s in job["segs"] if s["start"] <= t + 1e-6][-1]
        fertig(Image.open(aus / "roh" / "film" / f"f_{n * schritt:04d}.png"), szene["zeit"], nach_zeit).save(ziel / f"a{nummer}_{n}.jpg", quality=92)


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
    if os.environ.get("ANFANG"):
        anfang(a.blender, Path(a.aus).resolve(), os.environ["ANFANG"])
        return
    from autopilot.konfig import lade_config
    szenen = json.loads((HIER / "szenen.json").read_text(encoding="utf-8"))
    aus = Path(a.aus).resolve()
    job, bilder = baue_film_job(szenen, aus, lade_config(WURZEL / "config.yaml"))
    nur_probe(job, HIER / "nur_probe.json")
    job, szenen = nur_teil(job, bilder, szenen, int(os.environ.get("TEIL") or 0), int(os.environ.get("TEILE") or 1))
    if not lauf(a.blender, "film", job, 2400):
        sys.exit("Lauf film fehlgeschlagen")
    film_bericht(job, bilder, szenen, aus)


if __name__ == "__main__":
    try:
        import bpy  # noqa: F401
    except ImportError:
        main()
    else:
        in_blender()
