import shutil
import subprocess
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


def test_umbrechen_text_wortgrenzen():
    z = reel.umbrechen_text("one at a time before the next", 12)
    assert z == ["one at a", "time before", "the next"]
    assert reel.umbrechen_text("x supercalifragilistic y", 8) == ["x", "supercal", "ifragili", "stic y"]


def test_umbrechen_text_erhaelt_zeilen_und_leerzeichen():
    z = reel.umbrechen_text("a  b\n  indent x\n\nlang genug zum umbrechen", 10)
    assert z == ["a  b", "  indent x", "", "lang genug", "zum", "umbrechen"]


def test_blob_frame_bewegt_sich():
    g = reel.blob_hintergrund_init()
    a, b = reel.blob_frame(0.0, g), reel.blob_frame(3.0, g)
    assert a.size == (reel.W, reel.H) and a.tobytes() != b.tobytes()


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
    assert set(x[2] for x in v) == {"zahl", "ergebnis", "fehler"}   # config.inhalt.hook_arten ohne frage (08.12.)


def test_prompt_enthaelt_hook_art():
    _, user = texte._prompt("A", {"id": "x", "thema": "t", "fakten": "f"}, "n", 5, "fehler")
    assert "mistake hook" in user


# ---------- Lautheit: loudnorm im Endschritt (Fix 10.12.) ----------
_LN_JSON = """[Parsed_loudnorm_0 @ 0x1] \n{\n\t"input_i" : "-23.10",\n\t"input_tp" : "-6.40",\n\t"input_lra" : "2.00",\n\t"input_thresh" : "-33.5",\n\t"output_i" : "-16.1",\n\t"target_offset" : "0.30"\n}\n"""


def test_messwerte_lesen_und_ungueltig():
    w = reel._messwerte_lesen("irgendwas\n" + _LN_JSON)
    assert w["input_i"] == -23.1 and w["target_offset"] == 0.3
    assert reel._messwerte_lesen("kein json") is None
    assert reel._messwerte_lesen(_LN_JSON.replace("-23.10", "-inf")) is None   # Stille: nicht linear normalisieren


def test_loudnorm_filter_einstufig_und_linear():
    f1 = reel._loudnorm()
    assert "I=-14.0" in f1 and "TP=-1.5" in f1 and "linear" not in f1
    f2 = reel._loudnorm(reel._messwerte_lesen(_LN_JSON))
    assert "measured_I=-23.1" in f2 and "linear=true" in f2 and "offset=0.3" in f2


def test_vorstufe_hebt_auf_ziel_und_begrenzt():
    assert reel._vorstufe(None) == ""
    assert reel._vorstufe(-23.4).startswith("volume=9.40dB,alimiter=")
    assert reel._vorstufe(-80).startswith(f"volume={reel.MAX_ANHEBUNG_DB:.2f}dB")   # Gain gedeckelt


def test_rendere_befehl_enthaelt_loudnorm_nostdin(monkeypatch, tmp_path):
    cmds = []

    class P:
        stdin = type("S", (), {"write": lambda s, b: None, "close": lambda s: None})()
        stderr = type("E", (), {"read": lambda s: b""})()
        def wait(self): return 0

    class R:
        stil = "A"
        def frame(self, t): return type("I", (), {"tobytes": lambda s: b""})()

    monkeypatch.setattr(reel, "messe_lautheit", lambda d, w, m, v="": reel._messwerte_lesen(_LN_JSON))
    monkeypatch.setattr(reel.subprocess, "Popen", lambda cmd, **k: cmds.append(cmd) or P())
    for wav in (tmp_path / "v.wav", None):   # mit und ohne Stimme: gleiche Normalisierung
        reel.rendere(R(), 1.0, wav, tmp_path / "m.m4a", tmp_path / "o.mp4")
    for cmd in cmds:
        fc = cmd[cmd.index("-filter_complex") + 1]
        assert "-nostdin" in cmd and "loudnorm=I=-14.0:TP=-1.5" in fc and "linear=true" in fc and "alimiter" in fc


def test_loudnorm_synthetische_wav_ergibt_minus_14(tmp_path):
    wav, musik = tmp_path / "v.wav", tmp_path / "m.wav"
    sox = [reel.ffmpeg_exe(), "-nostdin", "-y", "-v", "error", "-f", "lavfi", "-i"]
    subprocess.run(sox + ["sine=f=220:d=6", "-af", "volume=-26dB", str(wav)], check=True)     # leise Stimme-Ersatz
    subprocess.run(sox + ["sine=f=440:d=6", "-af", "volume=-40dB", str(musik)], check=True)
    roh = reel.messe_lautheit(6.0, wav, musik)
    assert roh and roh["input_i"] < -20
    vor = reel._vorstufe(roh["input_i"])
    w = reel.messe_lautheit(6.0, wav, musik, vor)
    out = tmp_path / "o.wav"
    fc = reel._audio_graph(6.0, 0, 1) + f";[a0]{vor}{reel._loudnorm(w)}[a]"
    subprocess.run([reel.ffmpeg_exe(), "-nostdin", "-y", "-v", "error", "-i", str(wav), "-stream_loop", "-1", "-i", str(musik),
                    "-filter_complex", fc, "-map", "[a]", "-t", "6", str(out)], check=True)
    r = subprocess.run([reel.ffmpeg_exe(), "-nostdin", "-hide_banner", "-i", str(out), "-af", "loudnorm=print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True)
    gemessen = reel._messwerte_lesen(r.stderr)
    assert abs(gemessen["input_i"] + 14) <= 1 and gemessen["input_tp"] <= -1.5
