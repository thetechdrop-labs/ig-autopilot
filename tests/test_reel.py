import shutil
from pathlib import Path

import pytest

from autopilot import erzeugen, reel, texte
from autopilot.konfig import ROOT, lade_config
from tests.fakes import FakeResp, FakeSession

HAT_ASSETS = (ROOT / "assets/kokoro/kokoro-v1.0.onnx").is_file() and shutil.which("ffmpeg")


def test_tokens_und_sauber():
    assert reel.tokens("Press *Ctrl + T* now") == [("Press", False), ("Ctrl", True), ("+", True), ("T", True), ("now", False)]
    assert reel.sauber("a *b*  c") == "a b c"


def test_wortzeiten_summe_und_reihenfolge():
    w = reel.wortzeiten("Hello there, my friend.", 2.0, 2.0)
    assert [x[0] for x in w] == ["Hello", "there,", "my", "friend."]
    assert w[0][1] == 2.0 and abs(w[-1][2] - 4.0) < 1e-9
    assert all(a[2] == pytest.approx(b[1]) for a, b in zip(w, w[1:]))
    assert reel.silben("table") == 2 and reel.silben("Excel") == 2


def test_gruppen_satzende():
    w = reel.wortzeiten("One two. Three four five six.", 0, 4)
    g = reel.untertitel_gruppen(w)
    assert [len(x) for x in g] == [2, 3, 1]


def test_umbrechen_zeichen():
    z = reel.umbrechen_zeichen("aaa *bbb* ccc", 7)
    assert ["".join(c[0] for c in r) for r in z] == ["aaa bbb", "ccc"]
    assert not z[0][3][1] and z[0][4][1]  # Leerzeichen vor dem Marker nicht markiert


def test_pexels_ohne_schluessel():
    assert reel.hole_pexels_clip("x", {}, "/tmp/nix.mp4") is None


def test_pexels_mock(tmp_path):
    suche = {"videos": [
        {"duration": 5, "video_files": []},
        {"duration": 30, "video_files": [
            {"file_type": "video/mp4", "width": 1080, "height": 1920, "link": "https://x/clip.mp4"},
            {"file_type": "video/mp4", "width": 1920, "height": 1080, "link": "https://x/quer.mp4"}]}]}

    class S(FakeSession):
        def get(self, url, **kw):
            self.calls.append(("GET", url, kw))
            if "search" in url:
                return FakeResp(200, suche)
            r = FakeResp(200)
            r.iter_content = lambda n: [b"VIDEO"]
            return r
    s = S()
    p = reel.hole_pexels_clip("desk", {"PEXELS_API_KEY": "k"}, tmp_path / "c.mp4", session=s, min_dauer=10)
    assert p.read_bytes() == b"VIDEO"
    assert s.calls[0][2]["headers"]["Authorization"] == "k"
    assert s.calls[1][1] == "https://x/clip.mp4"


def test_pexels_fehler_gibt_none(tmp_path):
    s = FakeSession({("GET", "search"): [FakeResp(429, {})]})
    assert reel.hole_pexels_clip("d", {"PEXELS_API_KEY": "k"}, tmp_path / "c.mp4", session=s) is None


def test_stil_rotation_und_thema():
    cfg = lade_config()
    e = lambda n: [{"art": "reel", "thema": "t1"}] * n
    assert [erzeugen.waehle_stil(cfg, e(n)) for n in range(4)] == ["A", "B", "A", "A"]
    themen = [{"id": "t1"}, {"id": "t2"}]
    assert erzeugen.waehle_thema(themen, e(1))["id"] == "t2"
    assert erzeugen.waehle_thema(themen, [])["id"] == "t1"


@pytest.mark.skipif(not HAT_ASSETS, reason="assets/ oder ffmpeg fehlen")
def test_stil_b_render_und_pruefung(tmp_path):
    v, cover, info = reel.erzeuge_reel(texte.beispiel_drehbuch("B"), tmp_path, lade_config(), {}, name="t")
    assert reel.pruefe_ausgabe(v) == [] and cover.read_bytes()[:3] == b"\xff\xd8\xff"


@pytest.mark.skipif(not HAT_ASSETS, reason="assets/ oder ffmpeg fehlen")
def test_pruefe_ausgabe_fehlt(tmp_path):
    assert reel.pruefe_ausgabe(tmp_path / "nix.mp4")


def test_gruppen_laenge_und_zeichen():
    w = reel.wortzeiten("Extraordinarily long words everywhere today", 0, 5)
    assert all(1 <= len(g) <= 3 for g in reel.untertitel_gruppen(w))


@pytest.mark.skipif(not HAT_ASSETS, reason="assets/ oder ffmpeg fehlen")
def test_titelbild_frame1_lesbar():
    d = texte.beispiel_drehbuch("A")
    d.update(kategorie="PROMPTS", serie="Serie")
    segs = reel.segmente_aus(d)
    for i, sg in enumerate(segs):
        sg.update(start=i * 3.0, dauer=3.0, woerter=[])
    r = reel.Renderer("A", segs, 20)
    f0 = r.frame(0.0)
    assert segs[0]["art"] == "intro" and f0.getbbox() and f0.getpixel((540, 300)) != r.hg.getpixel((540, 300))


def test_varianten_entkoppelt():
    cfg = lade_config()
    v = [erzeugen.waehle_varianten(cfg, n) for n in range(12)]
    assert [x[0] for x in v[:3]] == ["A", "B", "A"]
    assert len({(x[0], x[1]) for x in v}) > 4          # Stil und Stimme nicht fest gekoppelt
    assert {x[1] for x in v} == {"am_adam", "am_michael", "bm_george"}
    assert [x[1] for x in v].count("am_adam") == 6
    assert len({x[2] for x in v}) == 4 and set(x[2] for x in v) == set(texte.HOOK_ARTEN)


def test_prompt_enthaelt_hook_art():
    _, user = texte._prompt("A", {"id": "x", "thema": "t", "fakten": "f"}, "n", 5, "fehler")
    assert "mistake hook" in user
