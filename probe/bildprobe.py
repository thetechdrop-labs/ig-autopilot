#!/usr/bin/env python3
"""Probebilder fuer das Szenenfeld `wetter`. Liegt im Repo unter probe/ neben szenen.json.

Aussen (Runner):  python3 probe/bildprobe.py --blender <bin> --aus <ordner>
Innen (Blender):  blender -b --factory-startup --python probe/bildprobe.py -- job.json

Laeufe: `mit` (alle Szenen in einem Blender-Lauf, jede zweimal; der erste Durchgang baut die Shader und zaehlt nicht),
`ohne` (dieselben Szenen ohne `wetter` = Stand wie bisher), `naht_*` (nur ein Bild, wie ein Rechner mitten im Film)."""
import argparse
import json
import os
import shutil
import struct
import subprocess
import sys
import time
import zlib
from pathlib import Path

HIER = Path(__file__).resolve().parent
SKRIPTE = HIER.parent / "autopilot" / "dreid_blender"
FPS = 30
NAHT = ("03_street_high_nacht_nebel", "09_house_front_close_tag_fenster")


def baue_jobs(szenen, aus):
    """{lauf: job}. Szene k belegt Sekunde k (zweiter Durchgang ab Sekunde n), gerendert wird je Sekunde ein Bild."""
    n = len(szenen)

    def job(lauf, liste, von, bis):
        return {"art": "stadt", "fps": FPS, "aufloesung": [720, 1280], "samples": 12, "engine": "BLENDER_EEVEE_NEXT",
                "dauer": float(len(liste)), "frames": len(liste) * FPS, "von": von, "bis": bis, "schritt": FPS,
                "rms": [0.0], "rms_hz": 60, "design": {}, "ausgabe": str(Path(aus) / "roh" / lauf),
                "segs": [{"start": float(k), "dauer": 1.0, "szene": s} for k, s in enumerate(liste)]}

    mit = [e["szene"] for e in szenen] * 2
    ohne = [{k: v for k, v in s.items() if k != "wetter"} for s in mit]
    jobs = {"mit": job("mit", mit, FPS // 2, bildnummer(2 * n - 1)), "ohne": job("ohne", ohne, FPS // 2, bildnummer(2 * n - 1))}
    for k, e in enumerate(szenen):
        if e["name"] in NAHT:
            jobs["naht_" + e["name"]] = job("naht_" + e["name"], mit, bildnummer(n + k), bildnummer(n + k))
    return jobs


def bildnummer(sekunde):
    return sekunde * FPS + FPS // 2


def png_pixel(pfad):
    """(breite, hoehe, RGB-Bytes) eines 8-Bit-RGB-PNG ohne Interlacing (so schreibt mg.basis)."""
    roh = Path(pfad).read_bytes()
    pos, daten, b, h = 8, b"", 0, 0
    while pos < len(roh):
        laenge, art = struct.unpack(">I4s", roh[pos:pos + 8])
        teil = roh[pos + 8:pos + 8 + laenge]
        if art == b"IHDR":
            b, h, tiefe, farbe, _, _, verschraenkt = struct.unpack(">IIBBBBB", teil)
            if (tiefe, farbe, verschraenkt) != (8, 2, 0):
                raise ValueError(f"{pfad}: unerwartetes PNG-Format")
        elif art == b"IDAT":
            daten += teil
        pos += 12 + laenge
    zeilen, breit = zlib.decompress(daten), b * 3
    out, vor = bytearray(), bytearray(breit)
    for y in range(h):
        filt = zeilen[y * (breit + 1)]
        z = bytearray(zeilen[y * (breit + 1) + 1:(y + 1) * (breit + 1)])
        for i in range(breit if filt else 0):
            links, oben = z[i - 3] if i >= 3 else 0, vor[i]
            if filt == 1:
                d = links
            elif filt == 2:
                d = oben
            elif filt == 3:
                d = (links + oben) // 2
            else:
                ecke = vor[i - 3] if i >= 3 else 0
                p = links + oben - ecke
                pa, pb, pc = abs(p - links), abs(p - oben), abs(p - ecke)
                d = links if pa <= pb and pa <= pc else oben if pb <= pc else ecke
            z[i] = (z[i] + d) & 255
        out += z
        vor = z
    return b, h, bytes(out)


def abweichung(a, b):
    """Mittlere Abweichung je Farbwert (0 bis 255) zweier Bilder."""
    x, y = png_pixel(a), png_pixel(b)
    if x[:2] != y[:2]:
        return 255.0
    return 0.0 if x[2] == y[2] else sum(abs(p - q) for p, q in zip(x[2], y[2])) / len(x[2])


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
    stadt.main()
    Path(job["ausgabe"], "zeiten.json").write_text(json.dumps(zeiten), encoding="utf-8")


def lauf(blender, name, job):
    ordner = Path(job["ausgabe"])
    ordner.mkdir(parents=True, exist_ok=True)
    jobpfad = ordner / "job.json"
    jobpfad.write_text(json.dumps(job), encoding="utf-8")
    cmd = [blender, "-b", "--factory-startup", "--python-exit-code", "1", "--python", str(Path(__file__).resolve()), "--", str(jobpfad)]
    if shutil.which("xvfb-run"):
        cmd = ["xvfb-run", "-a", "-s", "-screen 0 1280x1024x24"] + cmd
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", timeout=900)
    (ordner.parent / f"{name}.log").write_text(p.stdout, encoding="utf-8")
    print(f"--- {name}: rc {p.returncode}")
    print("\n".join(z for z in p.stdout.splitlines() if "WARNUNG" in z))
    # Fehler im Bild-Handler beenden Blender nicht: darum das Log pruefen
    if p.returncode or "Traceback" in p.stdout or not (ordner / "zeiten.json").is_file():
        print(p.stdout[-6000:])
        return False
    return True


def bericht(szenen, jobs, aus):
    n, roh, bilder = len(szenen), Path(aus) / "roh", Path(aus) / "bilder"
    bilder.mkdir(parents=True, exist_ok=True)
    zeit = {k: json.loads((roh / k / "zeiten.json").read_text()) for k in ("mit", "ohne")}
    png = lambda lauf_, nr: roh / lauf_ / f"f_{nr:04d}.png"
    zeilen = ["| Bild | ohne s | mit s | Zeit | Pixelabweichung mit/ohne |", "|---|---|---|---|---|"]
    summe = {"mit": 0.0, "ohne": 0.0}
    for k, e in enumerate(szenen):
        nr, name = bildnummer(n + k), e["name"]
        t = {x: zeit[x][str(nr)] for x in summe}
        wetter = e["szene"].get("wetter")
        for x in summe:
            summe[x] += t[x] if wetter == "nebel" else 0.0
        shutil.copy(png("mit", nr), bilder / f"{name}.png")
        if wetter:
            shutil.copy(png("ohne", nr), bilder / f"{name}_vergleich_ohne_wetter.png")
        zeilen.append(f"| {name} | {t['ohne']} | {t['mit']} | {100 * (t['mit'] / max(t['ohne'], 0.01) - 1):+.0f} % | "
                      f"{abweichung(png('mit', nr), png('ohne', nr)):.2f} |")
    zeilen += ["", f"Nebelbilder zusammen: ohne {summe['ohne']:.1f} s, mit {summe['mit']:.1f} s "
                   f"({100 * (summe['mit'] / max(summe['ohne'], 0.01) - 1):+.0f} %, Ziel hoechstens +15 %).",
               "Klare Bilder: Abweichung nahe 0 heisst, sie sehen aus wie ohne die Neuerung.", ""]
    for name, job in jobs.items():
        if name.startswith("naht_"):
            d = abweichung(png(name, job["von"]), png("mit", job["von"]))
            zeilen.append(f"{name}: Abweichung zum durchgehenden Lauf {d:.2f} (nahe 0 = kein Sprung an der Naht).")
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
    a = ap.parse_args()
    szenen = json.loads((HIER / "szenen.json").read_text(encoding="utf-8"))
    jobs = baue_jobs(szenen, Path(a.aus).resolve())
    for name, job in jobs.items():
        if not lauf(a.blender, name, job):
            sys.exit(f"Lauf {name} fehlgeschlagen")
    bericht(szenen, jobs, Path(a.aus).resolve())


if __name__ == "__main__":
    try:
        import bpy  # noqa: F401
    except ImportError:
        main()
    else:
        in_blender()
