#!/usr/bin/env python3
"""Lokal, ohne Blender: setzt die Probebilder mit Untertiteln und Kopfzeile wie im fertigen Film zusammen (reel.StadtRenderer) und legt den
Ton des fertigen Films fuer genau diesen Ausschnitt darunter (nur geschnitten, nicht neu gemischt).

python probe/bildton_schnitt.py --bilder <ordner> --drehbuch d.json --zeiten z.json --stimme s.wav --film alt.mp4 --aus <ordner> [--bogen]
Fehlende Bilder (grober Lauf) werden durch das letzte davor ersetzt. --bogen: nur Bilderboegen, zehn Bilder je Szene mit Filmzeit."""
import argparse
import json
import subprocess
import sys
from bisect import bisect_right
from pathlib import Path

HIER = Path(__file__).resolve().parent
sys.path[:0] = [str(HIER.parent), str(HIER)]
import bildton_job  # noqa: E402

from autopilot import dreid, reel  # noqa: E402
from autopilot.konfig import lade_config  # noqa: E402


def bildliste(ordner, frames):
    """Je Filmbild der Pfad: das Bild selbst, sonst das letzte davor, sonst das erste."""
    da = {int(p.stem[2:]): p for p in sorted(Path(ordner).rglob("f_*.*")) if p.suffix in (".jpg", ".png")}
    if not da:
        raise SystemExit(f"keine Bilder in {ordner}")
    nummern = sorted(da)
    return [da[nummern[max(0, bisect_right(nummern, i) - 1)]] for i in range(frames)]


def renderer(a, folge, zeiten):
    cfg = dreid.stadt_config(lade_config())
    auftrag = json.loads((HIER / "job.json").read_text(encoding="utf-8"))
    fps, dauer = int(cfg["render_fps"]), bildton_job.wav_dauer(a.stimme)
    liste = bildliste(a.bilder, max(1, int(round(dauer * fps))))

    class Probe(reel.StadtRenderer):
        """Bildliste statt Ordner voller PNG, sonst alles wie im Film."""
        def __init__(self, *args, **kw):
            glob, Path.glob = Path.glob, lambda self, muster: iter(liste)
            try:
                super().__init__(*args, **kw)
            finally:
                Path.glob = glob
            self.pngs = liste
    return Probe(bildton_job.segmente(folge, zeiten), dauer, a.bilder, fps, folge, {"stadt_nach_zeit": True} if auftrag.get("optik", {}).get("tonwert") else None, tempo=cfg.get("tempo")), fps


def ton_filter(von, bis, fps):
    return f"atrim=start={von / fps:.6f}:end={(bis + 1) / fps:.6f},asetpts=PTS-STARTPTS"


def schreibe(cmd, bilder=()):
    p = subprocess.Popen([reel.ffmpeg_exe(), "-y", "-v", "error", *cmd], stdin=subprocess.PIPE)
    for b in bilder:
        p.stdin.write(b)
    p.stdin.close()
    if p.wait():
        raise SystemExit("ffmpeg fehlgeschlagen")


VIDEO = ["-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", "-profile:v", "high", "-c:a", "aac", "-b:a", "256k",
         "-movflags", "+faststart"]


def filmbilder(film, a, b):
    """Bild a bis b des fertigen Films als rgba (schon mit Untertiteln)."""
    cmd = [reel.ffmpeg_exe(), "-v", "error", "-i", film, "-vf", f"trim=start_frame={a}:end_frame={b + 1},setpts=PTS-STARTPTS", "-fps_mode", "passthrough",
           "-f", "rawvideo", "-pix_fmt", "rgba", "-"]
    roh = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, check=True).stdout
    n = reel.W * reel.H * 4
    if len(roh) != n * (b - a + 1):
        raise SystemExit(f"Film liefert {len(roh) / n:.2f} statt {b - a + 1} Bilder")
    return {a + k: roh[k * n:(k + 1) * n] for k in range(b - a + 1)}


def boegen(r, zeiten, von, bis, fps, aus):
    from PIL import Image, ImageDraw
    b, h = 324, 576
    for z in zeiten:
        a, e = max(von / fps, z["start"]), min((bis + 1) / fps, z["start"] + z["dauer"])
        if e - a < 0.2:
            continue
        bogen = Image.new("RGB", (5 * b, 2 * (h + 26)), "white")
        for k in range(10):
            t = int((a + (e - a) * (k + 0.5) / 10) * fps) / fps
            x, y = k % 5 * b, k // 5 * (h + 26)
            bogen.paste(r.frame(t).convert("RGB").resize((b, h)), (x, y + 26))
            ImageDraw.Draw(bogen).text((x + 8, y + 4), f"{t:.2f} s", font=reel.font("Inter", 18, 700), fill="black")
        bogen.save(aus / f"bogen_{z['nummer']:02d}.jpg", quality=88)


def main():
    ap = argparse.ArgumentParser()
    for k in ("bilder", "drehbuch", "zeiten", "stimme", "film", "aus"):
        ap.add_argument("--" + k, required=True)
    ap.add_argument("--von-s", type=float, default=31.38)
    ap.add_argument("--bis-s", type=float, default=51.84)
    ap.add_argument("--name", default="a03")
    ap.add_argument("--bogen", action="store_true")
    ap.add_argument("--ohne", type=int, nargs="*", default=[], help="Szenen (Nummer ab 1) unveraendert aus dem fertigen Film")
    a = ap.parse_args()
    aus = Path(a.aus)
    aus.mkdir(parents=True, exist_ok=True)
    folge, zeiten = (json.loads(Path(p).read_text(encoding="utf-8")) for p in (a.drehbuch, a.zeiten))
    r, fps = renderer(a, folge, zeiten)
    von, bis = bildton_job.bildbereich(a.von_s, a.bis_s, fps)
    if a.bogen:
        boegen(r, [z for z in zeiten if z["nummer"] not in a.ohne], von, bis, fps, aus)
        return
    alt = {}
    for n in a.ohne:
        alt.update(filmbilder(a.film, *bildton_job.szenenbilder(zeiten[n - 1], fps)))
    ton = ["-filter_complex", f"[1:a]{ton_filter(von, bis, fps)}[a]", "-map", "0:v", "-map", "[a]"]
    schreibe(["-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{reel.W}x{reel.H}", "-r", str(fps), "-i", "-", "-i", a.film, *ton, *VIDEO,
              str(aus / f"{a.name}_neu.mp4")], (alt[i] if i in alt else r.frame(i / fps).tobytes() for i in range(von, bis + 1)))
    schreibe(["-i", a.film, "-filter_complex", f"[0:v]trim=start_frame={von}:end_frame={bis + 1},setpts=PTS-STARTPTS[v];[0:a]{ton_filter(von, bis, fps)}[a]",
              "-map", "[v]", "-map", "[a]", *VIDEO, str(aus / f"{a.name}_alt.mp4")])
    print(f"{bis - von + 1} Bilder, {(bis - von + 1) / fps:.3f} s")


if __name__ == "__main__":
    main()
