#!/usr/bin/env python3
"""Lokal, ohne Blender: ganzer Film, neue Bilder (nur Bereiche --neu, Filmbild von-bis) statt der alten, Tonspur des alten Films unveraendert kopiert.
Liest den alten Film Bild fuer Bild (8 GB Speicher reichen).
python probe/bildton_film.py --bilder <ordner> --drehbuch d.json --zeiten z.json --stimme s.wav --film alt.mp4 --aus neu.mp4 --neu 942-1197 1272-1564"""
import argparse
import json
import subprocess
from pathlib import Path

import bildton_schnitt as schnitt
from autopilot import reel


def bereiche(texte):
    return {i for t in texte for a, b in [map(int, t.split("-"))] for i in range(a, b + 1)}


def main():
    ap = argparse.ArgumentParser()
    for k in ("bilder", "drehbuch", "zeiten", "stimme", "film", "aus"):
        ap.add_argument("--" + k, required=True)
    ap.add_argument("--neu", nargs="+", required=True)
    a = ap.parse_args()
    folge, zeiten = (json.loads(Path(p).read_text(encoding="utf-8")) for p in (a.drehbuch, a.zeiten))
    neu = bereiche(a.neu)
    da = {int(p.stem[2:]) for p in Path(a.bilder).rglob("f_*.jpg")}
    if neu - da:
        raise SystemExit(f"{len(neu - da)} Bilder fehlen, z. B. {sorted(neu - da)[:5]}")
    r, fps = schnitt.renderer(a, folge, zeiten)
    n = reel.W * reel.H * 4
    alt = subprocess.Popen([reel.ffmpeg_exe(), "-v", "error", "-i", a.film, "-map", "0:v", "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "rgba", "-"],
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)
    zahl = 0

    def alle():
        nonlocal zahl
        while True:
            b = alt.stdout.read(n)
            if not b:
                return
            if len(b) != n:
                raise SystemExit("alter Film endet mitten im Bild")
            yield r.frame(zahl / fps).tobytes() if zahl in neu else b
            zahl += 1
    video = [x if x != "20" else "17" for x in schnitt.VIDEO[:10]]
    schnitt.schreibe(["-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{reel.W}x{reel.H}", "-r", str(fps), "-i", "-", "-i", a.film, "-map", "0:v", "-map", "1:a",
                      *video, "-c:a", "copy", "-movflags", "+faststart", a.aus], alle())
    if max(neu) >= zahl:
        raise SystemExit(f"alter Film hat nur {zahl} Bilder")
    print(f"{zahl} Bilder, davon {len(neu)} neu")


if __name__ == "__main__":
    main()
