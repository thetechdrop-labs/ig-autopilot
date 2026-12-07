"""Lädt Schriften (OFL) und Kokoro-82M (ONNX) nach assets/. Nur diese Quellen:
github.com/google/fonts (raw.githubusercontent.com), offizielles Release thewh1teagle/kokoro-onnx (model-files-v1.0).
Aufruf: python -m autopilot.assets_laden   (idempotent, überspringt vorhandene Dateien)"""
from pathlib import Path

import requests

from .konfig import ROOT

GF = "https://raw.githubusercontent.com/google/fonts/main/ofl"
KOKORO = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0"
DATEIEN = {
    "fonts/Inter.ttf": f"{GF}/inter/Inter%5Bopsz%2Cwght%5D.ttf",
    "fonts/JetBrainsMono.ttf": f"{GF}/jetbrainsmono/JetBrainsMono%5Bwght%5D.ttf",
    "kokoro/kokoro-v1.0.onnx": f"{KOKORO}/kokoro-v1.0.onnx",
    "kokoro/voices-v1.0.bin": f"{KOKORO}/voices-v1.0.bin",
}


def lade(root=ROOT, session=requests):
    for rel, url in DATEIEN.items():
        ziel = Path(root) / "assets" / rel
        if ziel.is_file() and ziel.stat().st_size > 0:
            continue
        ziel.parent.mkdir(parents=True, exist_ok=True)
        r = session.get(url, timeout=300)
        r.raise_for_status()
        ziel.write_bytes(r.content)
        print("geladen:", rel)


if __name__ == "__main__":
    lade()
