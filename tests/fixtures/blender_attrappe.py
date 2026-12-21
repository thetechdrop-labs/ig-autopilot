#!/usr/bin/env python3
"""Blender-Attrappe fuer Tests (BLENDER_BIN): liest die Job-Datei hinter `--` und schreibt einfarbige PNGs f_0000.png ...
Umgebung: ATTRAPPE_MODUS = ok | rc | haengt | fehlend | falsch, ATTRAPPE_VERZ = Sekunden je Bild."""
import json
import os
import struct
import sys
import time
import zlib


def png(pfad, b, h, farbe):
    def chunk(typ, daten):
        c = struct.pack(">I", len(daten)) + typ + daten
        return c + struct.pack(">I", zlib.crc32(typ + daten) & 0xFFFFFFFF)
    zeile = b"\x00" + bytes(farbe) * b
    roh = zeile * h
    with open(pfad, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", b, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(roh)) + chunk(b"IEND", b""))


def main():
    job = json.load(open(sys.argv[sys.argv.index("--") + 1], encoding="utf-8"))
    modus = os.environ.get("ATTRAPPE_MODUS", "ok")
    verz = float(os.environ.get("ATTRAPPE_VERZ", "0"))
    b, h = job["aufloesung"]
    n = job["frames"]
    if modus == "rc":
        print("attrappe: Fehler", file=sys.stderr)
        sys.exit(3)
    if modus == "gl_fehlt" and job.get("engine") != "CYCLES":   # GL-Engine ohne Kontext: Abbruch, CYCLES laeuft durch
        print("attrappe: kein GL-Kontext", file=sys.stderr)
        sys.exit(2)
    if modus == "haengt":
        time.sleep(600)
    if modus == "falsch":
        b, h = b + 2, h
    for i in range(n - (3 if modus == "fehlend" else 0)):
        png(os.path.join(job["ausgabe"], f"f_{i:04d}.png"), b, h, ((i * 7) % 256, 80, 160))
        if verz:
            time.sleep(verz)
    with open(os.path.join(job["ausgabe"], "info.json"), "w") as f:
        json.dump({"engine": "ATTRAPPE-" + job.get("engine", "?")} if modus == "gl_fehlt" else {"engine": "ATTRAPPE"}, f)


main()
