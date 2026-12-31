"""kurz.py with fake model, whisper and draft."""
import contextlib, io, json, tempfile, unittest, zipfile
from pathlib import Path
from unittest import mock
import numpy as np
import kurz as k
from test_sprechen import SATZ, hoert, ton

FOLGE = {"id": "c05", "serie": "town", "szenen": [{"satz": SATZ, "vortrag": {"ton": "trocken", "tempo": "schnell"}}] * 2}
KURZ = ["szenen: 2 Szenen, erwartet 16-22", "Sprechtext 12 Woerter, erwartet 130-210", "szene 1: satz muss mit 'x' beginnen"]


class Gh:
    def __init__(self):
        self.files, self.geladen = {}, []

    def liste(self):
        return {}

    def lade(self, namen, ordner):
        self.geladen += namen
        (Path(ordner) / namen[0]).write_text(json.dumps(FOLGE), encoding="utf-8")

    def hoch(self, pfad):
        self.files[Path(pfad).name] = Path(pfad).read_bytes()


def lauf(gh, befunde=KURZ, fid="c05", sprich=lambda *a: (ton(), k.s.SR)):
    out = io.StringIO()
    with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(out), mock.patch.object(k.stadt_story, "pruefe_folge", lambda f: befunde):
        rc = k.lauf(fid, Path(d), gh, lambda: (sprich, hoert(SATZ)))
    return rc, out.getvalue()


class Tests(unittest.TestCase):
    def test_own_names_and_no_text_in_log(self):
        gh = Gh()
        rc, log = lauf(gh)
        self.assertEqual(rc, 0)
        self.assertEqual(gh.geladen, ["kurzprobe-c05.json"])
        self.assertEqual(list(gh.files), ["kurzprobe-c05.zip"])
        self.assertNotIn("blue door", log)
        z = zipfile.ZipFile(io.BytesIO(gh.files["kurzprobe-c05.zip"]))
        self.assertEqual(sorted(z.namelist()), ["c05_01.wav", "c05_02.wav", "stimme.json", "werte.json"])
        self.assertEqual(json.loads(z.read("werte.json"))[0]["gehoert"], SATZ)

    def test_other_finding_stops(self):
        gh = Gh()
        rc, log = lauf(gh, KURZ + [f"szene 2: satz: {SATZ}"])
        self.assertEqual((rc, gh.files), (1, {}))
        self.assertNotIn("blue door", log)

    def test_bad_id(self):
        gh = Gh()
        self.assertEqual(lauf(gh, fid="a01")[0], 1)
        self.assertEqual(gh.geladen, [])

    def test_silence_means_no_zip(self):
        gh = Gh()
        self.assertEqual(lauf(gh, sprich=lambda *a: (np.zeros(0, np.float32), k.s.SR))[0], 1)
        self.assertEqual(gh.files, {})


if __name__ == "__main__":
    unittest.main()
