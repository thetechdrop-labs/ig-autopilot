#!/usr/bin/env python3
"""Runner: rendert einen Teil von probe/job.json nach probe/plan.json. Ohne --teil: Liste der Teile fuer die Matrix.
python3 probe/bildton_teil.py --blender <bin> --teil 0 --aus aus      (braucht Pillow)"""
import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

HIER = Path(__file__).resolve().parent


def bilder(plan, teil):
    """Bildnummern dieses Teils: zusammenhaengend, alle Teile zusammen lueckenlos bis auf `ohne` (Bildbereiche, die nicht gerendert werden)."""
    alle = [i for i in range(plan["von"], plan["bis"] + 1, plan["schritt"]) if not any(x <= i <= y for x, y in plan.get("ohne", []))]
    laeufe = []
    for i in alle:   # ein Teil geht nie ueber eine Luecke
        if laeufe and i - laeufe[-1][-1] == plan["schritt"]:
            laeufe[-1].append(i)
        else:
            laeufe.append([i])
    rest, teile = plan["teile"], []
    for k, lauf in enumerate(laeufe):
        offen = sum(map(len, laeufe[k:]))
        n = max(1, min(rest - (len(laeufe) - k - 1), round(rest * len(lauf) / offen)))
        teile += [lauf[j * len(lauf) // n:(j + 1) * len(lauf) // n] for j in range(n)]
        rest -= n
    return teile[teil]


def fehler_im_log(text):
    """Blender endet auch nach einem Fehler im Bild-Handler mit 0."""
    return "Traceback" in text


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--blender")
    ap.add_argument("--teil", type=int)
    ap.add_argument("--aus", default="aus")
    a = ap.parse_args()
    plan = json.loads((HIER / "plan.json").read_text(encoding="utf-8"))
    if a.teil is None:
        print(json.dumps(list(range(plan["teile"]))))
        return
<<<<<<< HEAD
    probe, name = None, "job.json"
    if "proben" in plan:   # mehrere Folgen in einem Lauf: ein Teil je Szene
        probe = plan["proben"][a.teil]
        name, plan = probe["job"], {**probe, "teile": 1}
    nummern, aus = bilder(plan, 0 if probe else a.teil), Path(a.aus).resolve()
=======
    nummern, aus = bilder(plan, a.teil), Path(a.aus).resolve()
>>>>>>> d8fe4113e859290c3117a4575adf10564cc1b308
    if not nummern:
        return
    roh = aus.parent / (aus.name + "-roh")
    for o in (aus, roh):
        o.mkdir(parents=True, exist_ok=True)
<<<<<<< HEAD
    job = json.loads((HIER / name).read_text(encoding="utf-8"))
=======
    job = json.loads((HIER / "job.json").read_text(encoding="utf-8"))
>>>>>>> d8fe4113e859290c3117a4575adf10564cc1b308
    job.update(von=nummern[0], bis=nummern[-1], schritt=plan["schritt"], ausgabe=str(roh))
    (roh / "job.json").write_text(json.dumps(job), encoding="utf-8")
    cmd = [a.blender, "-b", "--factory-startup", "--python-exit-code", "1", "--python", str(HIER.parent / "autopilot" / "dreid_blender" / "stadt.py"),
           "--", str(roh / "job.json")]
    if shutil.which("xvfb-run"):
        cmd = ["xvfb-run", "-a", "-s", "-screen 0 1280x1024x24"] + cmd
    logpfad, t0 = aus / f"blender-{a.teil}.log", time.time()
    with open(logpfad, "wb") as lg:
        rc = subprocess.run(cmd, stdout=lg, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL).returncode
    text = logpfad.read_text(encoding="utf-8", errors="replace")
    print("\n".join(z for z in text.splitlines() if "WARNUNG" in z))
    from PIL import Image
    fertig = sorted(roh.glob("f_*.png"))
    for p in fertig:
<<<<<<< HEAD
        Image.open(p).convert("RGB").save(aus / ((probe["name"] + "_" if probe else "") + p.stem + ".jpg"), quality=95, subsampling=0)
=======
        Image.open(p).convert("RGB").save(aus / (p.stem + ".jpg"), quality=95, subsampling=0)
>>>>>>> d8fe4113e859290c3117a4575adf10564cc1b308
    print(f"Teil {a.teil}: {len(fertig)} von {len(nummern)} Bildern, {time.time() - t0:.0f} s, {(time.time() - t0) / max(1, len(fertig)):.1f} s je Bild")
    if rc or fehler_im_log(text) or len(fertig) != len(nummern):
        print(text[-5000:])
        sys.exit(f"Teil {a.teil} fehlgeschlagen (rc {rc})")


if __name__ == "__main__":
    main()
