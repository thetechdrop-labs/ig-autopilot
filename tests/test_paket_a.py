"""Paket A: Insights-Dimensionen, Reel-Mindestalter, Kokoro-Wortzeiten, Beat-Andockpunkt, erzwingen."""
import json
import sys
import types
from types import SimpleNamespace

import pytest

from autopilot import beat, erzeugen, insights, optimierung, reel, texte
from autopilot.konfig import lade_config
from .test_design import _renderer


# ---- 1 Insights / Optimierung ----
class _C:
    def media_insights(self, mid, reel=False):
        return {"reach": 100, "views": 500}

    def account_insights(self):
        return {}


def test_insights_uebernimmt_laenge_tempo(tmp_path):
    p = tmp_path / "posts.jsonl"
    p.write_text(json.dumps({"datum": "2026-12-01", "art": "reel", "media_id": "m1", "laenge": "lang", "tempo": "schnell",
                             "design": "glow"}) + "\n")
    e = insights.sammle(_C(), p, "2026-12-08")[0]
    assert e["laenge"] == "lang" and e["tempo"] == "schnell" and e["design"] == "glow"
    assert e["untertitel"] is None and e["beat"] is None and e["einstieg"] is None


def test_ergaenze_aus_posts_und_waehle_tempo():
    ins, posts = [], []
    for i in range(12):
        tempo = "normal" if i % 2 else "schnell"
        ins.append({"typ": "media", "media_id": f"m{i}", "post_datum": "2026-11-20", "art": "reel",
                    "metriken": {"views": 1000 if tempo == "schnell" else 100}, "tempo": None})
        posts.append({"media_id": f"m{i}", "tempo": tempo})
    cfg = {"optimierung": {"min_posts": 5, "ausnutzen": 1.0, "kennzahl": "views"}}
    assert optimierung.waehle("tempo", ["normal", "schnell"], 0, ins, cfg, "2026-12-08", 0, "reel") == "normal"  # ohne Ergänzung: Zyklus
    neu = optimierung.ergaenze_aus_posts(ins, posts)
    assert ins[0]["tempo"] is None and neu[0]["tempo"] == "schnell"
    assert optimierung.waehle("tempo", ["normal", "schnell"], 0, neu, cfg, "2026-12-08", 0, "reel") == "schnell"
    assert optimierung.waehle("tempo", ["normal", "schnell"], 1, neu, cfg, "2026-12-08", 0, "reel") == "schnell"


def test_mindestalter_reel_2_karussell_7():
    cfg = {"optimierung": {"min_alter_tage_reel": 2, "min_posts": 1, "ausnutzen": 1.0, "kennzahl": "views"}}
    assert optimierung.min_alter_tage(cfg, "reel") == 2
    assert optimierung.min_alter_tage(cfg, "karussell") == 7
    assert optimierung.min_alter_tage({}, "reel") == 7
    e = lambda art: [{"typ": "media", "media_id": "m", "post_datum": "2026-12-06", "art": art, "metriken": {"views": 5}, "design": "glow"}]
    assert optimierung.waehle("design", ["standard", "glow"], 0, e("reel"), {"optimierung": {**cfg["optimierung"], "min_posts": 1}}, "2026-12-08", 0, "reel") == "standard"  # standard hat 0
    sicht = lambda art: optimierung.letzte_je_media(e(art), "views", "2026-12-08", optimierung.min_alter_tage(cfg, art))
    assert len(sicht("reel")) == 1 and sicht("karussell") == []


def test_config_min_alter_reel():
    assert lade_config()["optimierung"]["min_alter_tage_reel"] == 2


# ---- 2 Wortzeiten ----
def _tm(phrase, dauer_je=0.1, start=0.5):
    out, t = [], start
    for ch in phrase:
        out.append(SimpleNamespace(phoneme=ch, start=t, end=t + dauer_je))
        t += dauer_je
    return out


def test_phonem_wortzeiten_satzzeichen():
    z = reel.phonem_wortzeiten(_tm("həlˈoʊ, wˈɜːld."), "Hello, *world*.", versatz=0.3, dauer=2.0)
    assert [w for w, _, _ in z] == ["Hello,", "world."]
    assert z[0][1] == 0.0 and z[0][2] == z[1][1]
    assert all(a <= b for _, a, b in z) and z[-1][2] <= 2.0
    assert z[1][1] == pytest.approx(0.5 + 0.1 * 8 - 0.3)


def test_phonem_wortzeiten_rueckfall():
    assert reel.phonem_wortzeiten([], "Hello world.") is None
    z = reel.phonem_wortzeiten(_tm("tˈuː θˈaʊzənd"), "Use 2000 now")   # andere Wortzahl: keine Silbenschätzung mehr
    assert z is not None and [w for w, _, _ in z] == ["Use", "2000", "now"]


def test_synth_satz_rueckfall_und_phonem(monkeypatch):
    import numpy as np
    sr = 24000
    audio = np.zeros(sr * 2, dtype=np.float32)
    audio[sr // 2:sr] = 0.5

    class K:
        def __init__(self, tm):
            self.tm = tm

        def create_timed(self, text, voice, speed, lang):
            return audio, sr, self.tm
    v = SimpleNamespace(kokoro=K([]), name="am_adam", sprache="en-us")
    a, s, wz = reel.synth_satz(v, "Hello world.", 1.0)
    assert wz is None and s == sr and len(a) > 0
    v.kokoro = K(_tm("həlˈoʊ wˈɜːld.", 0.05, 0.5))
    a, s, wz = reel.synth_satz(v, "Hello world.", 1.0)
    d = len(a) / sr
    assert [w for w, _, _ in wz] == ["Hello", "world."] and 0 <= wz[0][1] <= wz[-1][2] <= d


def test_baue_stimme_nutzt_phonemzeiten(monkeypatch, tmp_path):
    import numpy as np
    a = np.ones(24000, dtype=np.int16)
    folge = iter([(a, 24000, [("A", 0.0, 0.4), ("b", 0.4, 1.0)]), (a, 24000, None)])
    monkeypatch.setattr(reel, "synth_satz", lambda v, s, t: next(folge))
    segs = [{"sprech": "A b. C d."}]
    reel.baue_stimme(segs, None, tmp_path / "v.wav")
    w = segs[0]["woerter"]
    assert w[0][0] == "A" and w[0][2] == pytest.approx(reel.VORLAUF + 0.4) and len(w) == 4 and w[2][0] == "C"


# ---- 3 Beat ----
def test_beat_basis():
    assert beat.ease_out(0) == 0 and beat.ease_out(1) == 1 and beat.ease_out(2) == 1
    assert beat.tween(0, 10, 0.5) == 5 and beat.tween((0, 0), (2, 4), 0.5) == (1, 2)
    assert beat.ease_back(1.0) == pytest.approx(1.0)
    assert beat.hat_beat({"zustand": {"a": 1}}) and beat.hat_beat({"ui": {"a": 1}})
    assert not beat.hat_beat({}) and not beat.hat_beat({"ui": {"a": 1}, "beat_fehler": True})
    for look in ("hell", "glow"):
        e = beat.chip_ebene("Done *now*", reel.lade_designs(lade_config())[look] if look in reel.lade_designs(lade_config()) else None, 40)
        assert e.mode == "RGBA" and e.width > 50


def test_zeichne_fehlend_und_werfend(monkeypatch):
    s = {"zustand": {"x": 1}}
    monkeypatch.setitem(sys.modules, "autopilot.zustand", None)   # Import schlägt fehl
    assert beat.zeichne(None, s, 0, 0, None) is False and s["beat_fehler"] is True
    mod = types.ModuleType("autopilot.zustand")
    mod.zeichne = lambda *a: 1 / 0
    monkeypatch.setitem(sys.modules, "autopilot.zustand", mod)
    s2 = {"zustand": {"x": 1}}
    assert beat.zeichne(None, s2, 0, 0, None) is False and s2["beat_fehler"]
    mod.zeichne = lambda img, s, lt, t, r: True
    assert beat.zeichne(None, {"zustand": {"x": 1}}, 0, 0, None) is True


@pytest.mark.parametrize("glow", [False, True])
def test_renderer_rueckfall_ohne_beat_modul(monkeypatch, glow):
    monkeypatch.setitem(sys.modules, "autopilot.zustand", None)
    monkeypatch.setitem(sys.modules, "autopilot.mockup", None)
    r, n = _renderer("B", reel.lade_designs(lade_config())["glow"] if glow else None)
    ref, _ = _renderer("B", reel.lade_designs(lade_config())["glow"] if glow else None)
    r.segs[1]["zustand"] = {"x": 1}
    t = r.segs[1]["start"] + 1.0
    img = r.frame(t)
    assert r.segs[1]["beat_fehler"] is True
    assert img.size == (reel.W, reel.H)
    assert img.convert("RGB").tobytes() == ref.frame(t).convert("RGB").tobytes()


def test_glow_beat_erfolg(monkeypatch):
    mod = types.ModuleType("autopilot.zustand")
    mod.zeichne = lambda img, s, lt, t, r: True
    monkeypatch.setitem(sys.modules, "autopilot.zustand", mod)
    r, _ = _renderer("B", reel.lade_designs(lade_config())["glow"])
    r.segs[1]["zustand"] = {"x": 1}
    assert r.frame(r.segs[1]["start"] + 1.0).size == (reel.W, reel.H)
    r2, _ = _renderer("B")
    r2.segs[1]["ui"] = {"x": 1}
    mod2 = types.ModuleType("autopilot.mockup")
    mod2.zeichne = lambda img, s, lt, t, r: True
    monkeypatch.setitem(sys.modules, "autopilot.mockup", mod2)
    assert r2.frame(r2.segs[1]["start"] + 1.0).size == (reel.W, reel.H)


def test_segmente_aus_uebernimmt_beat_felder():
    d = texte.beispiel_drehbuch("B")
    d["szenen"][0]["zustand"] = {"a": 1}
    d["szenen"][1]["ui"] = {"b": 2}
    segs = reel.segmente_aus(d)
    assert segs[1]["zustand"] == {"a": 1} and segs[2]["ui"] == {"b": 2} and segs[3]["zustand"] is None


def test_szene_zusatz_und_pruefe_ohne_module(monkeypatch):
    monkeypatch.setitem(sys.modules, "autopilot.zustand", None)
    monkeypatch.setitem(sys.modules, "autopilot.mockup", None)
    assert texte.szene_zusatz("R4", "mockup") == {} and texte.szene_zusatz() == {}
    d = {"szenen": []}
    assert texte.pruefe_zusatz(d, {}) is d
    assert "bildtext" in texte.drehbuch_schema("B", "R4", "mockup")["properties"]["szenen"]["items"]["properties"]


def test_szene_zusatz_mit_modul(monkeypatch):
    mod = types.ModuleType("autopilot.zustand")
    mod.SCHEMA = {"zustand": {"type": "object"}}
    gerufen = []
    mod.pruefe = lambda d, thema: gerufen.append(1)
    monkeypatch.setitem(sys.modules, "autopilot.zustand", mod)
    monkeypatch.setitem(sys.modules, "autopilot.mockup", None)
    assert texte.szene_zusatz("R4", None) == {"zustand": {"type": "object"}}
    assert texte.szene_zusatz("R1", None) == {}
    assert "zustand" in texte.drehbuch_schema("B", "R4")["properties"]["szenen"]["items"]["properties"]
    texte.pruefe_zusatz({"szenen": []}, {})
    assert gerufen


# ---- 4 erzwingen ----
def test_parse_erzwingen(capsys):
    t = "format=R4, beat=mockup,untertitel=wort,design=glow,foo=bar,stil=A;rm,tempo=schnell x"
    assert erzeugen.parse_erzwingen(t, True) == {"format": "R4", "beat": "mockup", "untertitel": "wort", "design": "glow"}
    assert erzeugen.parse_erzwingen(t, False) == {}
    assert "::warning::" in capsys.readouterr().out
    assert erzeugen.parse_erzwingen("", False) == {} and erzeugen.parse_erzwingen(None, True) == {}


def test_erzeuge_post_erzwingen_nur_dry_run(tmp_path, monkeypatch):
    gesehen = {}

    def fake(dreh, out, config, env, name="", datum_index=0, root=None, design=None, laenge=None, tempo=None, untertitel=None, hooktext=None):
        gesehen.update(design=design, laenge=laenge, tempo=tempo)
        return tmp_path / "v.mp4", tmp_path / "c.jpg", {"dauer": 50.0, "hintergrund": "blobs"}
    monkeypatch.setattr(reel, "erzeuge_reel", fake)
    env = {"ERZWINGEN": "design=glow,laenge=lang,tempo=schnell,beat=mockup,untertitel=zeile"}
    p = erzeugen.erzeuge_post("reel", lade_config(), env=env, log_pfade=[], outdir=tmp_path, dry_run=True)
    assert (p.design, p.laenge, p.tempo, p.untertitel) == ("glow", "lang", "schnell", "zeile") and p.beat in (None, "mockup")
    p = erzeugen.erzeuge_post("reel", lade_config(), env=env, log_pfade=[], outdir=tmp_path, dry_run=False)
    assert p.untertitel in erzeugen.UNTERTITEL and p.beat in (None, *erzeugen.BEATS) and p.laenge != "lang"
