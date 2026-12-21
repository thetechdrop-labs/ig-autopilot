"""3D-Hintergrund (HG3D_AN): Loop-Leser, Hälfte, Säule->Motiv, Renderer hell/glow mit Loop, Fehler -> normaler Hintergrund, aus = unverändert.
Loop-Fixture tests/fixtures/hg3d_mini.mp4 (ffmpeg testsrc2, 216x384, 15 fps, 2 s)."""
import hashlib
import json
import os
import time
from pathlib import Path

import pytest

from autopilot import erzeugen, run, hintergrund3d, insights, reel, texte
from autopilot.konfig import lade_config
from autopilot.hintergrund3d import HG3D, HG3DFehler

MINI = Path(__file__).parent / "fixtures" / "hg3d_mini.mp4"
CFG = lade_config()


def _segs(stil):
    d = json.loads((texte.ROOT / "tests" / "fixtures" / f"drehbuch_{stil}_4szenen.json").read_text(encoding="utf-8"))
    d.update(kategorie="PROMPTS", serie="Serie", handle="@x")
    segs = reel.segmente_aus(d)
    if stil == "A":
        segs[1]["liste"] = ["one", "two longer item here", "three"]
    for i, sg in enumerate(segs):
        sg.update(start=i * 3.0, dauer=3.0, woerter=[("Hello", i * 3.0 + 0.5, i * 3.0 + 1.0), ("world", i * 3.0 + 1.0, i * 3.0 + 1.5)]
                  if sg["art"] == "inhalt" else [])
    return segs


def _renderer(stil, look="standard", hg3d=None):
    ds = reel.lade_designs(CFG)
    return reel.Renderer(stil, _segs(stil), 15.0, ds[look], hg3d=hg3d)


# ---- Loop-Leser ----
def test_frame_groesse_modulo_und_neue_kopie():
    h = HG3D("x", "dunkel", pfad=MINI)
    a = h.frame(0.1)
    assert a.size == (1080, 1920) and a.mode == "RGBA"
    a.putpixel((0, 0), (1, 2, 3, 4))   # Verändern darf den Cache nicht treffen
    assert h.frame(0.1).getpixel((0, 0)) != (1, 2, 3, 4)
    assert hashlib.md5(h.frame(0.5).tobytes()).digest() == hashlib.md5(HG3D("x", "dunkel", pfad=MINI).frame(0.5 + 2.0).tobytes()).digest()   # modulo Länge 2 s
    assert h.frame(0.1).tobytes() == h.frame(0.1 + 2.0).tobytes()   # Rücksprung: Pipe neu
    h.schliessen()


def test_lesbarkeit_dunkel_dunkler_hell_heller():
    roh = HG3D("x", "dunkel", pfad=MINI)
    hell = HG3D("x", "hell", pfad=MINI)
    s_d, s_h = sum(roh.frame(0.5).convert("L").get_flattened_data()), sum(hell.frame(0.5).convert("L").get_flattened_data())
    assert s_d < s_h
    assert max(roh.frame(0.5).convert("L").get_flattened_data()) <= 255 * (1 - hintergrund3d.STAERKE_DUNKEL) + 1


def test_datei_fehlt(tmp_path):
    with pytest.raises(HG3DFehler, match="fehlt"):
        HG3D("code", "hell", root=tmp_path)


def test_kaputtes_mp4_kein_haengen(tmp_path):
    k = tmp_path / "kaputt.mp4"
    k.write_bytes(os.urandom(5000))
    t0 = time.time()
    with pytest.raises(HG3DFehler):
        HG3D("x", "hell", pfad=k)
    assert time.time() - t0 < 25


def test_kurzfehler_ohne_pfad():
    assert "/" not in hintergrund3d.kurzfehler(HG3DFehler("Loop-Datei fehlt"))
    assert hintergrund3d.kurzfehler(FileNotFoundError("/Users/x/y.mp4")) == "FileNotFoundError"


# ---- Schalter, Motiv, Hälfte ----
def test_schalter_nur_ja():
    assert hintergrund3d.aktiv({"HG3D_AN": "ja"})
    for v in (None, "", "nein", "Ja", "true", "1"):
        assert not hintergrund3d.aktiv({"HG3D_AN": v} if v is not None else {})


@pytest.mark.parametrize("saeule,motiv", [("coding", "code"), ("tools", "code"), ("claude", "licht"), ("prompt", "licht"),
                                          ("karriere", "desk"), ("humor", "desk"), (None, "desk"), ("", "desk")])
def test_saeule_zu_motiv(saeule, motiv):
    assert hintergrund3d.motiv_fuer(saeule, CFG) == motiv
    assert hintergrund3d.motiv_fuer(saeule, {}) == "desk"


def _plan(tag, slot):
    return {"tag": tag, "slot": slot}


def _tag_slots(tag, env):
    b = erzeugen.breitentest
    slots = sorted((set(b._basis(CFG)) | set(b._block(CFG)["zusatz"])) - set(b.dreid_slots(CFG)))
    assert len(slots) == 14
    return slots, {s for s in slots if erzeugen.waehle_hintergrund(CFG, env, _plan(tag, s), "coding", "t1", "Hook") == "code"}


def test_plantag_14_slots_genau_7_und_folgetag_andere_haelfte():
    env = {"HG3D_AN": "ja"}
    _, a = _tag_slots(3, env)
    _, b = _tag_slots(4, env)
    assert len(a) == 7 and len(b) == 7 and a.isdisjoint(b)


def test_aus_keine_wahl_und_alter_vorrat_ohne_feld():
    assert erzeugen.waehle_hintergrund(CFG, {}, _plan(1, "02:10"), "coding", "t", "h") is None
    assert erzeugen.waehle_hintergrund(CFG, {"HG3D_AN": "nein"}, _plan(1, "02:10"), "coding", "t", "h") is None
    # Vorrat ohne Feld `hg3d`, ohne Slot: Hash-Parität, kein Absturz; Vorrat mit Feld gilt
    env = {"HG3D_AN": "ja"}
    r = erzeugen.waehle_hintergrund(CFG, env, None, "coding", "t", "h", vorrat={"drehbuch": {}}, datum="2026-12-22")
    assert r in (None, "code")
    assert erzeugen.waehle_hintergrund(CFG, env, None, "coding", "t", "h", vorrat={"hg3d": "3d"}) == "code"
    assert erzeugen.waehle_hintergrund(CFG, env, None, "coding", "t", "h", vorrat={"hg3d": "standard"}) is None


def test_insights_dim_feld():
    assert "hintergrund" in insights.DIM_FELDER


# ---- Renderer: aus = wie vorher ----
@pytest.mark.parametrize("stil,look", [("A", "standard"), ("B", "standard"), ("B", "glow")])
def test_ohne_loop_bytegleich_zum_alten_pfad(stil, look):
    # hg3d=None ist der Standard: gleiche Bilder wie ein Renderer ohne das Argument (Hash gegen den Stand vor dem Umbau: Bericht)
    a, b = _renderer(stil, look), _renderer(stil, look, hg3d=None)
    for t in (0.1, 4.0, 7.3, 13.0):
        assert hashlib.md5(a.frame(t).tobytes()).digest() == hashlib.md5(b.frame(t).tobytes()).digest()
    assert a.hg3d_fehler is None


# ---- Renderer mit Loop ----
def test_hell_mit_loop_unterscheidet_sich_und_bewegt_sich():
    h = HG3D("x", "hell", pfad=MINI)
    r = _renderer("A", "standard", h)
    n = _renderer("A", "standard")
    f1, f2 = r.frame(1.2), r.frame(1.9)
    assert f1.size == (1080, 1920) and f1.tobytes() != n.frame(1.2).tobytes() and f1.tobytes() != f2.tobytes()
    assert r.hg3d_fehler is None


def test_glow_figur_und_untertitel_ueber_dem_loop():
    h = HG3D("x", "dunkel", pfad=MINI)
    r = _renderer("B", "glow", h)
    f = r.frame(7.0)
    loop = h.frame(7.0)
    sub = f.crop((150, 1250, 930, 1400)).convert("RGB")
    lp = loop.crop((150, 1250, 930, 1400)).convert("RGB")
    assert sum(1 for a, b in zip(sub.get_flattened_data(), lp.get_flattened_data()) if a != b) > 0.2 * 780 * 150   # Untertitel-Box deckt den Loop
    fig = f.crop((100, 100, 980, 1100)).convert("RGB")   # Mockup-Fenster/Titel/Figur: nicht der Loop
    lq = loop.crop((100, 100, 980, 1100)).convert("RGB")
    assert sum(1 for a, b in zip(fig.get_flattened_data(), lq.get_flattened_data()) if a != b) > 0.2 * 880 * 1000
    assert f.tobytes() != r.frame(7.0 + 1.0).tobytes()


@pytest.mark.parametrize("stil,look", [("A", "standard"), ("B", "standard"), ("B", "glow")])
def test_loop_faellt_waehrend_render_aus_normaler_hintergrund(stil, look, monkeypatch):
    h = HG3D("x", "dunkel" if look == "glow" else "hell", pfad=MINI)
    r = _renderer(stil, look, h)
    ref = _renderer(stil, look)
    r.frame(0.5)
    boese = lambda t: (_ for _ in ()).throw(HG3DFehler("ffmpeg Zeitüberschreitung"))
    monkeypatch.setattr(h, "frame", boese)
    monkeypatch.setattr(h, "frame_rgb", boese)
    monkeypatch.setattr(h, "index", lambda t: -1)
    f = r.frame(4.0)
    assert f.tobytes() == ref.frame(4.0).tobytes()      # Fallback = normaler Hintergrund
    assert r.hg3d is None and r.hg3d_fehler == "ffmpeg Zeitüberschreitung"


# ---- erzeuge_reel: Loop fehlt -> Reel mit normalem Hintergrund, Feld gesetzt ----
def test_erzeuge_reel_loop_fehlt_feld_gesetzt(tmp_path, monkeypatch):
    sp = {}
    monkeypatch.setattr(reel, "lade_stimme", lambda *a, **k: None)
    monkeypatch.setattr(reel, "baue_stimme", lambda segs, voice, wav, tempo=1.0: [sg.update(start=i * 3.0, dauer=3.0, woerter=[]) for i, sg in enumerate(segs)] and 12.0)
    monkeypatch.setattr(reel, "waehle_musik", lambda *a, **k: tmp_path / "m.m4a")
    monkeypatch.setattr(reel, "rendere", lambda renderer, *a, **k: sp.update(r=renderer))
    monkeypatch.setattr(reel, "titelbild", lambda *a, **k: tmp_path / "c.jpg")
    monkeypatch.setattr(reel, "pruefe_ausgabe", lambda *a, **k: [])
    d = json.loads((texte.ROOT / "tests" / "fixtures" / "drehbuch_B_4szenen.json").read_text(encoding="utf-8"))
    d.update(kategorie="P", serie="S", handle="@x")
    ds = reel.lade_designs(CFG)
    _, _, info = reel.erzeuge_reel(d, tmp_path, CFG, {}, root=tmp_path, design=ds["standard"], hg3d_motiv="code")   # root ohne assets/hg3d
    assert info["hg3d"] == "standard" and info["hg3d_fehler"] == "Loop-Datei fehlt" and sp["r"].hg3d is None
    assert str(tmp_path) not in info["hg3d_fehler"]
    _, _, info2 = reel.erzeuge_reel(json.loads(json.dumps(d)), tmp_path, CFG, {}, root=tmp_path, design=ds["standard"])
    assert "hg3d" not in info2     # ohne Schalter/Hälfte: info wie bisher


# ---- Logfeld in posts.jsonl (run.py) ----
from .test_testslot import AUS, NEUE_SCHLUESSEL, harness  # noqa: E402,F401  (harness ist eine Fixture)


def _reel_eintrag(harness, monkeypatch, **felder):
    echt = erzeugen.erzeuge_post

    def erzeuge_post(*a, **k):
        post = echt(*a, **k)
        for n, v in felder.items():
            setattr(post, n, v)
        return post
    monkeypatch.setattr(erzeugen, "erzeuge_post", erzeuge_post)
    r = harness.slot(uhr="08:10", env=AUS[0])
    assert r.rc == 0 and len(r.log) == 1
    return r.log[0]


def test_log_ohne_3d_nur_hintergrund_standard_sonst_unveraendert(harness, monkeypatch):
    e = _reel_eintrag(harness, monkeypatch)
    assert e["hintergrund"] == "standard" and "hintergrund_fehler" not in e and not (NEUE_SCHLUESSEL & set(e))
    assert "dreid" not in e   # keine weiteren neuen Felder: nur `hintergrund` kam hinzu


def test_log_mit_3d(harness, monkeypatch):
    e = _reel_eintrag(harness, monkeypatch, hintergrund="3d_code")
    assert e["hintergrund"] == "3d_code" and "hintergrund_fehler" not in e


def test_log_mit_loop_fehler(harness, monkeypatch):
    e = _reel_eintrag(harness, monkeypatch, hintergrund="standard", hintergrund_fehler="Loop-Datei fehlt")
    assert e["hintergrund"] == "standard" and e["hintergrund_fehler"] == "Loop-Datei fehlt"
