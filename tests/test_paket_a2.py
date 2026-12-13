"""Paket A2: Wortzeiten-Verteilung, Beat-Fehler, Zusatz-Logging, Dimensionsfelder, Untertitel `zeile`, A/B-Wahl."""
import itertools
import logging
import sys
import types
from types import SimpleNamespace

import pytest
from PIL import Image

from autopilot import beat, erzeugen, insights, optimierung, reel, texte
from autopilot.konfig import lade_config
from .test_design import _renderer


def _tm(phrase, dauer_je=0.1, start=0.5):
    out, t = [], start
    for ch in phrase:
        out.append(SimpleNamespace(phoneme=ch, start=t, end=t + dauer_je))
        t += dauer_je
    return out


# ---- Wortzeiten ----
def test_zusammenziehung_verteilt_nach_laenge():
    # "this one" -> ein Phonem-Wort; 3 Textwörter, 2 Phonem-Wörter
    ph = {"of": "ʌv", "this": "ðˈɪs", "one": "wˌʌn"}.get
    z = reel.phonem_wortzeiten(_tm("ʌv ðˈɪswˌʌn"), "of this one", versatz=0.0, dauer=3.0, phonemize=lambda w: ph(w, w))
    assert [w for w, _, _ in z] == ["of", "this", "one"]
    starts = [a for _, a, _ in z]
    assert starts[0] == 0.0 and starts == sorted(starts) and z[-1][2] <= 3.0
    assert z[0][2] == pytest.approx(z[1][1]) and z[1][2] == pytest.approx(z[2][1])
    # "of" endet an der Phonem-Wortgrenze (nach 2 von 11 Phonemen: Start von "this" ca. bei 0.5 + 0.3)
    assert z[1][1] == pytest.approx(0.8)
    assert 0.8 < z[2][1] < z[-1][2]


def test_teilung_mehr_phonemwoerter_als_textwoerter():
    z = reel.phonem_wortzeiten(_tm("fˈaɪv ˈɛks fˈæstɚ."), "5x faster.", dauer=5.0,
                               phonemize=lambda w: {"5x": "fˈaɪvˈɛks", "faster.": "fˈæstɚ."}[w])
    assert [w for w, _, _ in z] == ["5x", "faster."]
    assert z[1][1] == pytest.approx(1.6)   # an einer Phonem-Wortgrenze eingerastet
    assert 0 <= z[0][1] <= z[0][2] <= z[1][1] <= z[1][2] <= 5.0


def test_rueckfall_buchstabenzahl_und_leer():
    z = reel.phonem_wortzeiten(_tm("abcdefgh"), "ab cdef", dauer=5.0)   # kein Phonemizer: Buchstabenzahl
    assert z is not None and z[1][1] == pytest.approx(0.5 + 0.1 * 2, abs=0.11)
    assert reel.phonem_wortzeiten([], "a b") is None
    assert reel.phonem_wortzeiten(_tm("  ,. "), "a b") is None


def test_phonemizer_fehler_faellt_auf_buchstaben():
    def kaputt(w):
        raise RuntimeError("x")
    z = reel.phonem_wortzeiten(_tm("abcdefgh ijk"), "a bb cc", phonemize=kaputt, dauer=9.0)
    assert [w for w, _, _ in z] == ["a", "bb", "cc"]


# ---- beat_fehler / Import-Trennung ----
def test_beat_false_setzt_beat_fehler(monkeypatch):
    mod = types.ModuleType("autopilot.zustand")
    mod.zeichne = lambda img, s, lt, t, r: False
    monkeypatch.setitem(sys.modules, "autopilot.zustand", mod)
    s = {"zustand": {"x": 1}}
    assert beat.zeichne(Image.new("RGBA", (4, 4)), s, 0.0, 0.0, None) is False
    assert s["beat_fehler"] is True and not beat.hat_beat(s)


def test_beat_importerror_info_sonst_warning(monkeypatch, caplog):
    monkeypatch.setitem(sys.modules, "autopilot.zustand", None)
    s = {"zustand": {"x": 1}}
    with caplog.at_level(logging.INFO, logger="autopilot.beat"):
        assert beat.zeichne(None, s, 0, 0, None) is False
    assert s["beat_fehler"] and all(r.levelno == logging.INFO for r in caplog.records) and caplog.records
    mod = types.ModuleType("autopilot.zustand")

    def boese(*a):
        raise ValueError("kaputt")
    mod.zeichne = boese
    monkeypatch.setitem(sys.modules, "autopilot.zustand", mod)
    caplog.clear()
    s = {"zustand": {"x": 1}}
    with caplog.at_level(logging.INFO, logger="autopilot.beat"):
        assert beat.zeichne(None, s, 0, 0, None) is False
    assert any(r.levelno == logging.WARNING and "kaputt" in r.getMessage() for r in caplog.records)


def test_zusatz_importerror_info_sonst_warning(monkeypatch, caplog):
    monkeypatch.setitem(sys.modules, "autopilot.mockup", None)
    with caplog.at_level(logging.INFO, logger="autopilot.texte"):
        assert texte.szene_zusatz("R1", "mockup") == {}
    assert caplog.records and all(r.levelno == logging.INFO for r in caplog.records)
    mod = types.ModuleType("autopilot.mockup")

    def boese(dreh, thema):
        raise ValueError("kaputt")
    mod.pruefe = boese
    monkeypatch.setitem(sys.modules, "autopilot.mockup", mod)
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="autopilot.texte"):
        texte.pruefe_zusatz({"szenen": []}, {})
    assert any(r.levelno == logging.WARNING and "mockup" in r.getMessage() for r in caplog.records)


# ---- Dimensionsfelder ----
def test_dim_felder_eine_liste_und_heilung():
    for f in ("saeule", "format", "struktur", "hook_formel", "laenge", "tempo", "untertitel", "beat", "einstieg", "design",
              "stil", "stimme", "hook_art"):
        assert f in optimierung.DIM_FELDER
    assert set(optimierung.DIM_FELDER) <= set(insights.DIM_FELDER)
    neu = optimierung.ergaenze_aus_posts([{"media_id": "m", "saeule": None}], [{"media_id": "m", "saeule": "S1", "format": "R2"}])
    assert neu[0]["saeule"] == "S1" and neu[0]["format"] == "R2"


# ---- Untertitel zeile ----
def _glow_design():
    return reel.lade_designs(lade_config())["glow"]


@pytest.mark.parametrize("glow", [False, True])
def test_untertitel_zeile_rendert_und_unterscheidet_sich(glow):
    d = _glow_design() if glow else None
    r1, _ = _renderer("B", d)
    r2, _ = _renderer("B", d)
    r2.__init__("B", r2.segs, r2.gesamt, d, untertitel="zeile")
    assert r2.untertitel == "zeile" and r1.untertitel == "gruppe"
    t = r1.segs[1]["start"] + 0.6
    a, b = r1.frame(t).convert("RGB"), r2.frame(t).convert("RGB")
    assert a.size == b.size == (reel.W, reel.H) and a.tobytes() != b.tobytes()


def test_zeile_gruppen_breite_satzende_und_markierung():
    ws = [(w, i * 0.3, i * 0.3 + 0.3) for i, w in enumerate("Your Claude chat is slow because of this one setting.".split())]
    gr = reel.untertitel_gruppen_zeile(ws)
    assert all(len(g) <= 5 and reel.zeile_breite(g) <= reel.ZEILE_MAX_B for g in gr)
    assert [w for g in gr for w in g] == ws
    lang = [("Extraordinarily", 0, 1), ("misunderstanding", 1, 2), ("communications", 2, 3)]
    assert all(reel.zeile_breite(g) <= reel.ZEILE_MAX_B or len(g) == 1 for g in reel.untertitel_gruppen_zeile(lang))
    assert len(reel.untertitel_gruppen_zeile(lang)) >= 2
    assert [len(g) for g in reel.untertitel_gruppen_zeile([("a.", 0, 1), ("b", 1, 2)])] == [1, 1]
    assert reel.markierte_woerter({"bild": "Use *Claude* now", "sprech": "the *big, win*"}) == {"claude", "big", "win"}


def test_zeile_key_wort_akzent_pixel():
    e = reel.untertitel_zeile([("aa", False), ("bb", True), ("cc", False)], 0, None, None)
    acc = reel.rgb(reel.DESIGN_STANDARD["akzent"])
    px = [p[:3] for p in e.getdata() if p[3] > 250]
    assert acc in px and (255, 255, 255) in px   # aktive Box Akzent mit weißer Schrift, Key-Wort in Akzent
    g = reel.untertitel_zeile([("aa", False), ("bb", False)], 0, None, _glow_design())
    assert (255, 255, 255) in [p[:3] for p in g.getdata() if p[3] > 250] and (160, 160, 160) in [p[:3] for p in g.getdata() if p[3] > 250]


# ---- A/B-Wahl ----
def test_wahl_orthogonal_ueber_12_reels():
    cfg = lade_config()
    reihe = [(erzeugen.waehle_tempo(cfg, n), erzeugen.waehle_untertitel(cfg, n), erzeugen.waehle_beat(cfg, n)) for n in range(12)]
    assert {r[0] for r in reihe} == {"fix"}   # Tempo fest (11.12.)
    assert len({(r[1], r[2]) for r in reihe}) == 4
    assert {r[1] for r in reihe[:2]} == {"gruppe", "zeile"} and {r[2] for r in reihe[:2]} == {"text", "mockup"}


def test_wahl_unbekannt_und_ausnutzen():
    assert erzeugen.waehle_untertitel({"untertitel": ["wort"]}, 3) == "gruppe"
    assert erzeugen.waehle_beat({"beats": ["x"]}, 3) == "text"
    ins = [{"typ": "media", "media_id": f"m{i}", "post_datum": "2026-11-01", "art": "reel", "metriken": {"views": 900 if i % 2 else 10},
            "untertitel": "zeile" if i % 2 else "gruppe"} for i in range(12)]
    cfg = {"optimierung": {"min_posts": 3, "ausnutzen": 1.0}, "untertitel": ["gruppe", "zeile"]}
    assert erzeugen.waehle_untertitel(cfg, 0, ins, "2026-12-08") == "zeile"


def _post(tmp_path, monkeypatch, env, dry=True, fmt=None, n_log=0, feld=None, art="reel"):
    gesehen = {}

    def fake(dreh, out, config, env_, name="", datum_index=0, root=None, design=None, laenge=None, tempo=None, untertitel=None, hooktext=None, kuerzen=None):
        gesehen.update(laenge=laenge, untertitel=untertitel)
        return tmp_path / "v.mp4", tmp_path / "c.jpg", {"dauer": 30.0, "hintergrund": "blobs"}
    monkeypatch.setattr(reel, "erzeuge_reel", fake)
    drehs = {}
    orig = texte.erzeuge_drehbuch

    def spion(*a, **k):
        drehs.update(laenge=k.get("laenge"), beat=k.get("beat"))
        d, t = orig(*a, **k), None
        if feld == "leer":
            for sz in d["szenen"]:
                sz.pop("zustand", None), sz.pop("ui", None)
        elif feld:
            d["szenen"][0][feld] = {"x": 1}
        return d
    monkeypatch.setattr(texte, "erzeuge_drehbuch", spion)
    p = erzeugen.erzeuge_post("reel", lade_config(), env=env, log_pfade=[], outdir=tmp_path, dry_run=dry)
    return p, gesehen, drehs


def test_untertitel_beat_log_und_durchreichen(tmp_path, monkeypatch):
    p, g, d = _post(tmp_path, monkeypatch, {"ERZWINGEN": "format=R1,untertitel=zeile,beat=mockup"}, feld="ui")
    assert (p.untertitel, p.beat, g["untertitel"], d["beat"]) == ("zeile", "mockup", "zeile", "mockup")
    p, g, d = _post(tmp_path, monkeypatch, {"ERZWINGEN": "format=R1"})
    assert p.untertitel == "gruppe" and p.beat == "text" or p.beat in erzeugen.BEATS


def test_r4_laenge_none_beat_none(tmp_path, monkeypatch):
    p, g, d = _post(tmp_path, monkeypatch, {"ERZWINGEN": "format=R4,laenge=lang,beat=mockup"})
    assert p.laenge is None and p.beat is None and g["laenge"] == "kurz" and d["laenge"] == "kurz" and d["beat"] is None
    assert p.untertitel in erzeugen.UNTERTITEL


def test_beats_ok_r4_und_mockup(tmp_path, monkeypatch, caplog):
    p, g, d = _post(tmp_path, monkeypatch, {"ERZWINGEN": "format=R4"}, feld="zustand")
    assert p.format == "R4" and p.beats_ok == 1
    with caplog.at_level("WARNING"):
        p, g, d = _post(tmp_path, monkeypatch, {"ERZWINGEN": "format=R4"}, feld="leer")
    assert p.format == "R4" and p.beats_ok == 0 and "zustand" in caplog.text
    caplog.clear()
    with caplog.at_level("WARNING"):
        p, g, d = _post(tmp_path, monkeypatch, {"ERZWINGEN": "format=R1,beat=mockup"}, feld="leer")
    assert p.beat is None and p.beats_ok == 0 and "ui" in caplog.text
    p, g, d = _post(tmp_path, monkeypatch, {"ERZWINGEN": "format=R1,beat=text"})
    assert p.beats_ok is None


def test_erzwungenes_format_art_passend(tmp_path, monkeypatch):
    p, g, d = _post(tmp_path, monkeypatch, {"ERZWINGEN": "format=C1"})
    assert p.format.startswith("R")


def test_wochen_prompt_nennt_alle_formate():
    from autopilot import strategie
    t = strategie.SYSTEM.format(n=3, m=2, formate=strategie.FORMATE_TEXT)
    assert "R1,R2,R3,R4" in t
    assert "R4" in strategie.SCHEMA["properties"]["format_anteile"]["properties"]["reel"]["properties"]
