"""3D-Hintergrund (HG3D_AN): Loop-Leser, Hälfte, Säule->Motiv, Renderer hell/glow mit Loop, Fehler -> normaler Hintergrund, aus = unverändert.
Loop-Fixture tests/fixtures/hg3d_mini.mp4 (ffmpeg testsrc2, 216x384, 15 fps, 2 s)."""
import hashlib
import json
import os
import shutil
import stat
import time
from pathlib import Path

import pytest
import yaml

from autopilot import assets_laden, erzeugen, run, hintergrund3d, insights, reel, texte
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
    assert r in (None, "code")   # ohne Slot und Vorratsfeld entscheidet der Datums-Hash: eine der beiden Hälften
    assert r == ("code" if hintergrund3d.ist_3d_hash("2026-12-22", "t", "h") else None)
    assert erzeugen.waehle_hintergrund(CFG, env, None, "coding", "t", "h", vorrat={"hg3d": "3d"}) == "code"
    assert erzeugen.waehle_hintergrund(CFG, env, None, "coding", "t", "h", vorrat={"hg3d": "standard"}) is None


def test_insights_dim_feld():
    assert "hintergrund" in insights.DIM_FELDER


# ---- Renderer: aus = wie vorher ----
# Frame-md5 (Bilder bei t = 0.1, 4.0, 7.3, 13.0 hintereinander) des Stands VOR dem Umbau (Commit fcaf6ca, ohne hg3d-Argument), gemessen mit
# demselben Ablauf im Git-Worktree von fcaf6ca; gilt für Pillow 13.0.0 und die unten gepinnten Schriften.
GOLDEN = {("A", "standard"): "7fa4a14b24c365cf67f4c5ffd14b24f3",
          ("B", "standard"): "6b1a0d373dcbbea4afe6fc09e6c86118",
          ("B", "glow"): "6c145e2c50896043805fee59268acff4"}
SCHRIFTEN = {"Inter.ttf": "29160a80ff49ddcab2c97711247e08b1fab27a484a329ce8b813d820dc559031",
             "JetBrainsMono.ttf": "48715a42ec242c21e9f02692891e147d022299a52e48d5e413e1a942193ffeda"}


def _umgebung_wie_golden():
    import PIL
    if PIL.__version__ != "13.0.0":
        pytest.skip("Golden-Hash gilt für Pillow 13.0.0")
    for name, sha in SCHRIFTEN.items():
        f = reel.FONT_DIR / name
        if not f.is_file() or hashlib.sha256(f.read_bytes()).hexdigest() != sha:
            pytest.skip(f"Golden-Hash gilt für die gepinnte Schrift {name}")


@pytest.mark.parametrize("stil,look", [("A", "standard"), ("B", "standard"), ("B", "glow")])
def test_ohne_loop_bytegleich_zum_alten_pfad(stil, look):
    _umgebung_wie_golden()
    r = _renderer(stil, look, hg3d=None)
    h = hashlib.md5()
    for t in (0.1, 4.0, 7.3, 13.0):
        h.update(r.frame(t).tobytes())
    assert h.hexdigest() == GOLDEN[(stil, look)]
    assert r.hg3d_fehler is None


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


# ---- ffmpeg bricht mitten im Loop ab / hängt: Fehler statt stillem Kürzen ----
BILD_BYTES = 216 * 384 * 3


@pytest.fixture
def attrappe(tmp_path, monkeypatch):
    """Ersatz-ffmpeg: Prüfung (-i) echt; die Rohvideo-Pipe liefert nur `n` Bilder, danach je nach Art Abbruch (rc 1), Hängen oder sauberes Ende (rc 0)."""
    echt = hintergrund3d._ffmpeg()

    def baue(n_bilder, art, timeout=1):
        ende = {"abbruch": "exit 1", "haengt": "exec sleep 61", "sauber": "exit 0"}[art]
        skript = tmp_path / "ff.sh"
        skript.write_text(f'#!/bin/sh\ncase "$*" in\n  *rawvideo*) \'{echt}\' "$@" | head -c {n_bilder * BILD_BYTES}; {ende};;\n'
                          f'  *) exec \'{echt}\' "$@";;\nesac\n')
        skript.chmod(skript.stat().st_mode | stat.S_IXUSR)
        monkeypatch.setattr(hintergrund3d, "_ffmpeg", lambda: str(skript))
        monkeypatch.setattr(hintergrund3d, "BILD_TIMEOUT_S", timeout)
    return baue


def test_pipe_abbruch_mitten_im_loop_ist_fehler_kein_stilles_kuerzen(attrappe):
    attrappe(10, "abbruch")
    h = HG3D("x", "hell", pfad=MINI)
    n0 = h.n
    assert n0 == 30
    with pytest.raises(HG3DFehler, match="ffmpeg Abbruch"):
        h.frame(1.5)               # Bild 22 von 30, ffmpeg endete nach 10
    assert h.n == n0 and h._p is None


def test_haenger_mitten_im_loop_ist_fehler_im_zeitrahmen(attrappe):
    attrappe(3, "haengt", timeout=1)
    h = HG3D("x", "hell", pfad=MINI)
    t0 = time.time()
    with pytest.raises(HG3DFehler, match="Zeitüberschreitung"):
        h.frame(0.4)
    assert time.time() - t0 < hintergrund3d.BILD_TIMEOUT_S + 2
    assert h.n == 30 and h._p is None


def test_sauberes_ende_mit_weniger_bildern_korrigiert_die_laenge(attrappe):
    attrappe(10, "sauber")
    h = HG3D("x", "hell", pfad=MINI)
    assert h.n == 30
    img = h.frame(1.5)             # Bild 22 gibt es nicht: Länge 10, Bild 22 % 10
    assert img.size == (1080, 1920) and h.n == 10
    assert h.frame(1.5).tobytes() == HG3D.frame(h, 1.5 - 10 / 15).tobytes()   # gleiches Bild wie 10 Bilder früher
    h.schliessen()


def test_nichts_decodierbar_bleibt_fehler(attrappe):
    attrappe(0, "sauber")
    with pytest.raises(HG3DFehler):
        HG3D("x", "hell", pfad=MINI)


def test_reel_mit_loop_ausfall_mitten_im_lauf_wird_neu_mit_normalem_hintergrund_gerendert(tmp_path, monkeypatch, attrappe):
    """Echter Ausfall (ffmpeg endet nach 10 von 30 Bildern) während des Renderns: Reel wird komplett mit normalem Hintergrund neu
    gerendert (kein Wechsel mitten im Bild), hintergrund `standard` und hg3d_fehler gesetzt."""
    (tmp_path / "assets" / "hg3d").mkdir(parents=True)
    shutil.copy(MINI, hintergrund3d.loop_pfad("code", "hell", tmp_path))
    attrappe(10, "abbruch")
    laeufe = []

    def rendere(renderer, dauer, *a, **k):
        laeufe.append((renderer, [renderer.frame(i / 15.0).tobytes() for i in range(0, 60, 6)]))   # t bis 3,9 s: über Bild 10 hinaus
    monkeypatch.setattr(reel, "lade_stimme", lambda *a, **k: None)
    monkeypatch.setattr(reel, "baue_stimme", lambda segs, voice, wav, tempo=1.0: [sg.update(start=i * 3.0, dauer=3.0, woerter=[]) for i, sg in enumerate(segs)] and 12.0)
    monkeypatch.setattr(reel, "waehle_musik", lambda *a, **k: tmp_path / "m.m4a")
    monkeypatch.setattr(reel, "rendere", rendere)
    monkeypatch.setattr(reel, "titelbild", lambda *a, **k: tmp_path / "c.jpg")
    monkeypatch.setattr(reel, "pruefe_ausgabe", lambda *a, **k: [])
    d = json.loads((texte.ROOT / "tests" / "fixtures" / "drehbuch_B_4szenen.json").read_text(encoding="utf-8"))
    d.update(kategorie="P", serie="S", handle="@x")
    ds = reel.lade_designs(CFG)
    _, _, info = reel.erzeuge_reel(d, tmp_path, CFG, {}, root=tmp_path, design=ds["standard"], hg3d_motiv="code")
    assert len(laeufe) == 2
    assert laeufe[0][0].hg3d_fehler == "ffmpeg Abbruch"
    assert laeufe[1][0].hg3d is None and laeufe[1][0].hg3d_fehler == "ffmpeg Abbruch"
    assert info["hg3d"] == "standard" and info["hg3d_fehler"] == "ffmpeg Abbruch" and info["hintergrund"] in ("blobs", "verlauf")


# ---- Assets-Cache in post.yml: nie assets/hg3d (kommt aus git), aber alle Ziele von assets_laden ----
def _cache_pfade(workflow="post.yml"):
    wf = yaml.safe_load((texte.ROOT / ".github" / "workflows" / workflow).read_text(encoding="utf-8"))
    schritt = [s for s in wf["jobs"]["post"]["steps"] if s.get("id") == "assets"][0]
    return [z.strip() for z in schritt["with"]["path"].splitlines() if z.strip()], schritt["with"]["key"]


def _umfasst(pfad, ziel):
    pfad = pfad.rstrip("/")
    return ziel == pfad or ziel.startswith(pfad + "/")


def test_assets_cache_schliesst_hg3d_aus_und_deckt_alle_ladeziele():
    pfade, key = _cache_pfade()
    assert pfade and not any(p.startswith("!") or "*" in p for p in pfade)   # keine Ausschlüsse oder Globs: nur konkrete Pfade
    hg3d_datei = "assets/hg3d/" + hintergrund3d.loop_pfad("code", "hell").name
    assert not any(_umfasst(p, hg3d_datei) or _umfasst(p, "assets/hg3d") or _umfasst(p, "assets") for p in pfade)
    for rel in assets_laden.DATEIEN:
        assert any(_umfasst(p, "assets/" + rel) for p in pfade), rel
    assert key == "assets-v2-${{ hashFiles('autopilot/assets_laden.py') }}"   # Key unverändert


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
