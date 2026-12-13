import hashlib
import json

import pytest

from autopilot import erzeugen, insights, optimierung, reel, takt, texte
from autopilot.konfig import ROOT, lade_config
from .fakes import FakeClaude

# Frame-Hashes des Renderers VOR dem Design-Refactor (Stil A mit Liste/Terminal, Stil B; je Segment 2 Zeitpunkte).
# Nur die ersten zwei (Intro) wurden am 10.12.2026 neu gesetzt (Titelbild-Layout: Serien-Zeile oben, Karte rückt hoch); Inhaltsszenen unverändert.
# A[9] neu 11.12.: Satzzeichen nach markiertem Wort ("*emails*,") klebt am Wort (kein Leerzeichen davor), sonst pixelgleich
HASHES_VOR_REFACTOR = {
    "A": ["9fd6970f4e76", "6f4a8d18d6d8", "4a04119ca77a", "00bdfad1bbff", "2b25acdcde55", "741f32fd9da0",
          "b925e9dce23f", "cb913edcca71", "b87a7a164a78", "42027210e466", "be71f3fa1e89", "afd4a1562c63"],
    "B": ["b06a6cfce35c", "72fecb2ca4e0", "01ca34947684", "5f0c1e8f70b1", "8f0ca0c59b64", "bfd93783cb47",
          "7a3684a0ff49", "eeababc014f8", "cbf7767fb054", "935588366ef4", "85f7073f7176", "6e5bced0c43c"]}


def _renderer(stil, design=None):
    d = json.loads((texte.ROOT / "tests" / "fixtures" / f"drehbuch_{stil}_4szenen.json").read_text(encoding="utf-8"))   # alte 4-Szenen-Fassung: Hashes gelten dafür
    d.update(kategorie="PROMPTS", serie="Serie", handle="@x")
    segs = reel.segmente_aus(d)
    if stil == "A":
        segs[1]["liste"] = ["one", "two longer item here", "three"]
    for i, sg in enumerate(segs):
        sg.update(start=i * 3.0, dauer=3.0, woerter=[("Hello", i * 3.0 + 0.5, i * 3.0 + 1.0), ("world", i * 3.0 + 1.0, i * 3.0 + 1.5)]
                  if sg["art"] == "inhalt" else [])
    return reel.Renderer(stil, segs, 3.0 * len(segs), design), len(segs)


def _hashes(stil, design=None):
    r, n = _renderer(stil, design)
    return [hashlib.md5(r.frame(i * 3.0 + dt).tobytes()).hexdigest()[:12] for i in range(n) for dt in (0.1, 1.4)]


@pytest.mark.parametrize("stil", ["A", "B"])
def test_reel_pixelgleich_mit_design_standard(stil):
    assert _hashes(stil) == HASHES_VOR_REFACTOR[stil]
    assert _hashes(stil, reel.DESIGN_STANDARD) == HASHES_VOR_REFACTOR[stil]


def test_kontrast_sieht_anders_aus():
    kontrast = reel.lade_designs(lade_config())["kontrast"]
    assert _hashes("B", kontrast) != HASHES_VOR_REFACTOR["B"]


def test_design_voll_fuellt_und_verwirft():
    d = reel.design_voll({"akzent": "#ff0000", "schrift_titel": 999, "milch": 0.5, "layout_karussell": "quatsch",
                          "ink": "rot", "unbekannt": 1})
    assert d["akzent"] == "#FF0000" and d["milch"] == 0.5
    assert d["schrift_titel"] == 108 and d["layout_karussell"] == "liste" and d["ink"] == "#1D1D1F"
    assert "unbekannt" not in d and reel.design_voll(None) == reel.DESIGN_STANDARD and reel.design_voll("x") == reel.DESIGN_STANDARD


def test_standard_immer_vorhanden_und_nicht_ueberschreibbar():
    assert list(reel.lade_designs({})) == ["standard"]
    d = reel.lade_designs({"designs": {"standard": {"akzent": "#000000"}, "x": {"milch": 0.3}}})
    assert d["standard"] == reel.DESIGN_STANDARD and d["x"]["milch"] == 0.3 and d["x"]["akzent"] == "#0071E3"


def test_config_designs_entsprechen_vertrag():
    roh = lade_config()["designs"]
    assert roh["standard"] == reel.DESIGN_STANDARD
    for name, d in roh.items():
        assert reel.design_voll(d) == {k: (v.upper() if isinstance(v, str) and v.startswith("#") else v) for k, v in d.items()}, name
        assert set(d) == set(reel.DESIGN_STANDARD)


def _ins(art, design, wert, i, datum="2026-12-01"):
    return {"typ": "media", "media_id": f"{art}{design}{i}", "post_datum": datum, "art": art, "design": design,
            "metriken": {"views": wert}}


CFG = {"optimierung": {"min_posts": 2, "ausnutzen": 1.0, "kennzahl": "views"}}


def test_waehle_design_nach_art_gefiltert():
    ins = [_ins("karussell", d, w, i) for d, w in (("standard", 10), ("kontrast", 99)) for i in range(2)]
    ins += [_ins("reel", d, w, i) for d, w in (("standard", 500), ("kontrast", 1)) for i in range(2)]
    args = ("design", ["standard", "kontrast"], 0, ins, CFG, "2026-12-20", "x")
    assert optimierung.waehle(*args, art="karussell") == "kontrast"
    assert optimierung.waehle(*args, art="reel") == "standard"


def test_waehle_alte_eintraege_ohne_art_und_design_zaehlen_als_reel_standard():
    alt = [{"typ": "media", "media_id": f"a{i}", "post_datum": "2026-12-01", "metriken": {"views": 5}} for i in range(2)]
    neu = [_ins("reel", "kontrast", 50, i) for i in range(2)]
    # Reels: Design nie leistungsabhängig (fest, 11.12.) -> nur Zyklus
    assert optimierung.waehle("design", ["standard", "kontrast"], 0, alt + neu, CFG, "2026-12-20", "x", art="reel") == "standard"
    # Karussell hat keine Daten: zyklisch
    assert optimierung.waehle("design", ["standard", "kontrast"], 1, alt + neu, CFG, "2026-12-20", "x", art="karussell") == "kontrast"


def test_insights_kopiert_art_und_design():
    class C:
        def media_insights(self, mid, reel=False):
            return {"views": 1}

        def account_insights(self):
            return {}
    posts = ROOT / "out" / "_test_posts.jsonl"
    posts.parent.mkdir(exist_ok=True)
    posts.write_text(json.dumps({"datum": "2026-12-01", "media_id": "m1", "art": "karussell", "design": "kontrast"}) + "\n")
    try:
        e = insights.sammle(C(), posts, "2026-12-05")[0]
    finally:
        posts.unlink()
    assert e["art"] == "karussell" and e["design"] == "kontrast"


def test_takt_median_und_slots_nur_reels():
    cfg = {"slots_utc": ["08:10", "11:10"], "takt": {"start": 3, "min": 2, "max": 6}}
    posts = [{"media_id": "k1", "datum": "2026-12-01", "slot": "08:10", "art": "karussell"}]
    ins = [{"typ": "media", "media_id": "k1", "art": "karussell", "post_datum": "2026-12-01", "metriken": {"views": 7}}]
    assert takt.slot_mediane(cfg, ins, posts, "views")["08:10"] == []
    posts[0]["art"] = "reel"
    ins[0]["art"] = "reel"
    assert takt.slot_mediane(cfg, ins, posts, "views")["08:10"] == [7]


def test_waehle_slots_ohne_karussell_slot():
    cfg = lade_config()
    for t in range(14):
        tag = f"2026-12-{8 + t:02d}"
        s = takt.waehle_slots(cfg, [], [], tag, 5, ohne=("20:10",))
        assert "20:10" not in s and len(s) == 5


# --- erzeuge_post: Design-Rückfall, Rotation je Art ---
def _post_log(tmp_path, art, n):
    p = tmp_path / "posts.jsonl"
    p.write_text("".join(json.dumps({"datum": "2026-12-01", "art": art, "hook": f"h{i}", "thema": f"x{i}"}) + "\n"
                         for i in range(n)))
    return p


def test_render_fehler_mit_variante_faellt_auf_standard(tmp_path, monkeypatch):
    gesehen = []

    def fake(dreh, out, config, env, name="", datum_index=0, root=None, design=None, laenge=None, tempo=None, untertitel=None, hooktext=None, kuerzen=None):
        gesehen.append(design)
        if design != reel.DESIGN_STANDARD:
            raise RuntimeError("kaputtes Design")
        return tmp_path / "v.mp4", tmp_path / "c.jpg", {"dauer": 20.0, "hintergrund": "blobs"}
    monkeypatch.setattr(reel, "erzeuge_reel", fake)
    cfg = lade_config()
    # Reels laufen fest auf glow; ein anderes Design nur per ERZWINGEN (Dry-Run): hier kontrast
    post = erzeugen.erzeuge_post("reel", cfg, env={"ERZWINGEN": "design=kontrast"}, log_pfade=[_post_log(tmp_path, "reel", 1)],
                                 outdir=tmp_path, dry_run=True)
    assert len(gesehen) == 2 and gesehen[0]["akzent"] == "#D6246E" and gesehen[1] == reel.DESIGN_STANDARD
    assert post.design == "standard" and post.art == "reel"


def test_rotation_je_art(tmp_path, feste_themen):
    cfg = lade_config()
    log = _post_log(tmp_path, "reel", 3)    # 3 Reels, kein Karussell
    c = FakeClaude([texte.beispiel_karussell()])
    post = erzeugen.erzeuge_post("karussell", cfg, env={}, log_pfade=[log], outdir=tmp_path / "k", client=c)
    assert post.design == "standard"        # n=0 für Karussell -> erstes Design


# --- Design glow (look=glow): Maskottchen, Untertitel-Box, Fortschritt ---
def _glow_frames():
    r, n = _renderer("B", reel.lade_designs(lade_config())["glow"])
    assert r.glow is not None
    return r, n, [r.frame(i * 3.0 + dt) for i in range(n) for dt in (0.1, 1.4)]


def test_glow_design_in_config_und_look_validiert():
    d = reel.lade_designs(lade_config())
    assert d["glow"]["look"] == "glow" and d["standard"]["look"] == "hell" and "glow" in d
    assert reel.design_voll({"look": "quatsch"})["look"] == "hell"
    from autopilot import strategie
    assert strategie.bereinige({"designs": {"glow": {"look": "glow", "akzent": "#ff8a3d"}}}, {})[0]["designs"]["glow"]["look"] == "glow"
    assert strategie.bereinige({"designs": {"g": {"look": "x"}}}, {})[0] == {}


def test_glow_frames_format_und_sicherer_rand():
    r, n, fr = _glow_frames()
    assert all(f.size == (reel.W, reel.H) and f.mode == "RGBA" for f in fr)
    for f in fr:   # unterer IG-Rand (ab y=1560) bleibt leer: nur Hintergrund (dunkel, Sterne max 190), keine Textfarbe/Box
        assert f.crop((0, 1560, reel.W, reel.H)).convert("L").getextrema()[1] < 200
    assert len({hashlib.md5(f.tobytes()).hexdigest() for f in fr}) == len(fr)


def test_glow_clawd_animiert_und_untertitel_aktives_wort():
    r, n, _ = _glow_frames()
    a, b = r.frame(0.1), r.frame(0.35)   # Intro: Clawd läuft -> Bild ändert sich
    assert a.tobytes() != b.tobytes()
    i1 = r.frame(3.0 + 0.6)               # erstes Wort aktiv
    i2 = r.frame(3.0 + 1.2)               # zweites Wort aktiv
    box = (0, 1230, reel.W, 1370)
    assert i1.crop(box).tobytes() != i2.crop(box).tobytes()
    assert i1.crop(box).convert("L").getextrema()[1] == 255   # weiße Box des aktiven Worts


def test_glow_rueckfall_auf_standard_bei_renderfehler(tmp_path, monkeypatch):
    designs = reel.lade_designs(lade_config())
    aufrufe = []

    def rendern(d):
        aufrufe.append(d["look"])
        if d["look"] == "glow":
            raise RuntimeError("kaputt")
        return "ok"
    assert erzeugen._mit_design_rueckfall(rendern, designs, "glow") == ("ok", "standard") and aufrufe == ["glow", "hell"]
