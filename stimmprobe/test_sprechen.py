"""Failure cases from the brief; model, whisper and gh are fakes."""
import contextlib, io, json, tempfile, unittest, wave, zipfile
from pathlib import Path
import numpy as np
import sprechen as s

SATZ = "Mum opened the secret blue door."
FOLGE = {"id": "a01", "serie": "town", "szenen": [{"satz": SATZ, "vortrag": {"ton": "fluestern", "tempo": "langsam", "betont": ["door"]}}]}


def ton(sek=2.0, hz=150):
    t = np.arange(int(s.SR * sek)) / s.SR
    return np.concatenate([np.zeros(s.SR), 0.3 * np.sin(2 * np.pi * hz * t), np.zeros(s.SR)]).astype(np.float32)


def hoert(text):
    return lambda w: (text, 0.0)


class Gh:
    def __init__(self, draft=True, lesbar=True):
        self.draft, self.lesbar, self.files, self.calls = draft, lesbar, {}, []

    def __call__(self, args):
        self.calls.append(args)
        if not self.lesbar:
            return 1, "", "release not found"
        if args[0] == "view":
            return 0, json.dumps({"isDraft": self.draft}), ""
        if args[0] == "upload":
            assert "--clobber" in args
            self.files[Path(args[2]).name] = Path(args[2]).read_bytes()
        if args[0] == "download":
            with zipfile.ZipFile(Path(args[args.index("--dir") + 1]) / args[args.index("--pattern") + 1], "w") as z:
                z.writestr("a01.json", json.dumps(FOLGE))
                z.writestr("a01_04.json", json.dumps({**FOLGE["szenen"][0], "serie": "town", "muss": "blue door"}))
        return 0, "", ""


def lauf(gh, sprich, hoer=hoert(SATZ), fid="a01"):
    out = io.StringIO()
    with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        rc = s.lauf(fid, Path(d), gh, lambda: (sprich, hoer))
    return rc, out.getvalue()


class Tests(unittest.TestCase):
    def test_draft_unreadable(self):
        gh = Gh(lesbar=False)
        rc, log = lauf(gh, None)
        self.assertEqual(rc, 1)
        self.assertIn("Entwurf", log)
        self.assertEqual([c[0] for c in gh.calls], ["view"])

    def test_published_release_refused(self):
        gh = Gh(draft=False)
        self.assertEqual(lauf(gh, None)[0], 1)
        self.assertEqual(gh.files, {})

    def test_exception_retried(self):
        n = []
        def sprich(*a):
            n.append(1)
            if len(n) == 1:
                raise RuntimeError(SATZ)
            return ton(), s.SR
        gh = Gh()
        rc, log = lauf(gh, sprich)
        self.assertEqual((rc, len(n)), (0, 4))
        self.assertNotIn("blue door", log)

    def test_always_empty_means_no_zip(self):
        gh = Gh()
        rc, log = lauf(gh, lambda *a: (np.zeros(0, np.float32), s.SR))
        self.assertEqual(rc, 1)
        self.assertEqual(gh.files, {})
        self.assertIn("unvollstaendig", log)

    def test_spelling_is_no_error(self):
        self.assertEqual(s.fehler("Mum, the colour is grey.", "Mom the color is gray"), 0)
        self.assertEqual(s.fehler("I can't go any more!", "I can’t go anymore."), 0)
        self.assertEqual(s.fehler("Mum went in.", "Um, Mum went in."), 1)
        self.assertEqual(s.fehler("He had three cats.", "He had 3 cats"), 0)

    def test_double_run_replaces(self):
        gh = Gh()
        for _ in range(2):
            rc, log = lauf(gh, lambda *a: (ton(), s.SR))
        self.assertEqual(list(gh.files), ["stimme-a01.zip"])
        self.assertNotIn("blue door", log)
        z = zipfile.ZipFile(io.BytesIO(gh.files["stimme-a01.zip"]))
        self.assertEqual(sorted(z.namelist()), ["a01_01.wav", "werte.json"])
        with wave.open(io.BytesIO(z.read("a01_01.wav"))) as w:
            self.assertEqual((w.getnchannels(), w.getframerate(), w.getsampwidth()), (1, 24000, 2))
            self.assertAlmostEqual(w.getnframes() / 24000, 2.06, delta=0.03)
        e = json.loads(z.read("werte.json"))[0]
        self.assertEqual((e["szene"], e["wortfehler"], e["markierung"]), (1, 0, ""))

    def test_bad_words_marked_after_six(self):
        n, gh = [], Gh()
        def sprich(*a):
            n.append(1); return ton(), s.SR
        lauf(gh, sprich, hoert("something else"))
        self.assertEqual(len(n), 6)
        z = zipfile.ZipFile(io.BytesIO(gh.files["stimme-a01.zip"]))
        self.assertEqual(json.loads(z.read("werte.json"))[0]["markierung"], "pruefen")

    def test_redo_prefers_heard_words(self):
        heard, seeds, gh = iter(["Mum opened the secret blew door."] * 5 + [SATZ]), [], Gh()
        rc, log = lauf(gh, lambda *a: (seeds.append(a[3]), (ton(), s.SR))[1], lambda w: (next(heard), 0.0), "a01_04")
        self.assertEqual((rc, len(seeds), min(seeds)), (0, 6, 1400))
        self.assertEqual(list(gh.files), ["stimme-nach-a01_04.zip"])
        self.assertNotIn("blue door", log)
        z = zipfile.ZipFile(io.BytesIO(gh.files["stimme-nach-a01_04.zip"]))
        self.assertEqual(sorted(z.namelist()), ["a01_04.wav", "werte.json"])
        self.assertTrue(json.loads(z.read("werte.json"))["wort_erkannt"])

    def test_redo_without_words_is_marked(self):
        gh = Gh()
        lauf(gh, lambda *a: (ton(), s.SR), hoert("no"), "a01_04")
        w = json.loads(zipfile.ZipFile(io.BytesIO(gh.files["stimme-nach-a01_04.zip"])).read("werte.json"))
        self.assertEqual((w["wort_erkannt"], w["markierung"]), (False, "pruefen"))

    def test_selection(self):
        k = lambda f, tempo, st, v=0.0: {"fehler": f, "wps": tempo, "streuung": st, "vorlauf": v}
        a, b, c, d = k(0, 3, 4), k(0, 3, 6.5), k(0, 3, 9), k(1, 3, 6.9)
        self.assertIs(s.waehle([a, b, c, d], "normal"), b)
        self.assertFalse(s.gueltig(k(0, 2.0, 4), "normal"))
        self.assertTrue(s.gueltig(k(0, 2.0, 4), "langsam"))
        self.assertFalse(s.gueltig(k(0, 3, 4, 1.0), "normal"))
        self.assertIs(s.waehle([d, k(2, 3, 5)], "normal"), d)

    def test_pitch(self):
        self.assertLess(s.streuung(ton(1.0)), 0.3)

    def test_every_tone_has_instruction(self):
        for t in "neutral geheimnisvoll fluestern aengstlich froh traurig genervt trocken dringend".split():
            for serie in ("town", "emma"):
                self.assertIn("door", s.anweisung(serie, {"ton": t, "tempo": "schnell", "betont": ["door"]}))


if __name__ == "__main__":
    unittest.main()
