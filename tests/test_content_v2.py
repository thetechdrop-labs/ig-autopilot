"""Content v2: Qualitäts-Gate, Themen-Schema v2, Score-Wahl, Reel-Dauer 40 s, Karussell mit 40 Wörtern je Folie."""
import copy
from datetime import date

import pytest

from autopilot import erzeugen, karussell, pruefen, reel, texte, themen_auffuellen
from .fakes import FakeClaude, noten
from .test_autonomie import thema as v2_thema
from .test_texte import CFG, THEMA, v2

T = {"id": "xlookup", "thema": "XLOOKUP", "fakten": "x"}


def noten_gemischt(werte, kritik="k"):
    return dict(zip(texte.GATE_KRITERIEN, werte)) | {"kritik": kritik}


# --- Gate ---
def test_gate_sechs_kriterien_schnitt():
    assert len(texte.GATE_KRITERIEN) == 6 and texte.GATE_ZIEL == 7.5
    c = FakeClaude([], bewertungen=[noten_gemischt([10, 8, 7, 6, 8, 6], "schwach")])
    assert texte.bewerte(c, CFG, T, v2(), "reel") == (7.5, "schwach")
    kw = c.gate_aufrufe[0]
    assert set(kw["tools"][0]["input_schema"]["required"]) == set(texte.GATE_KRITERIEN) | {"kritik"}


def test_gate_ungueltige_note_ist_kein_gate():
    c = FakeClaude([], bewertungen=[noten(11)])
    assert texte.bewerte(c, CFG, T, v2(), "reel") is None


def test_gate_schwelle_7_5_genau_reicht():
    c = FakeClaude([v2()], bewertungen=[noten_gemischt([8, 7, 8, 7, 8, 7])])   # 7.5
    d = texte.erzeuge_drehbuch("B", T, CFG, {}, client=c)
    assert d["qualitaet"] == 7.5 and len(c.aufrufe) == 1


def test_gate_unter_schwelle_schreibt_mit_kritik_neu():
    c = FakeClaude([v2(), v2()], bewertungen=[noten(7, "Make the hook sharper"), noten(9)])   # 7.0 < 7.5
    d = texte.erzeuge_drehbuch("B", T, CFG, {}, client=c)
    assert d["qualitaet"] == 9.0 and len(c.aufrufe) == 2
    assert "Make the hook sharper" in str(c.aufrufe[1]["messages"])


def test_gate_rueckfall_bester_entwurf_nach_zwei_runden():
    c = FakeClaude([v2(), v2(), v2()], bewertungen=[noten(5), noten(6), noten(4)])
    d = texte.erzeuge_drehbuch("B", T, CFG, {}, client=c)
    assert d["qualitaet"] == 6.0 and len(c.aufrufe) == 3   # 1 + höchstens 2 Neufassungen


def test_gate_wechsel_zum_naechsten_thema():
    themen = [dict(T, id="a"), dict(T, id="b")]
    gerufen = []

    def schreibe(t):
        gerufen.append(t["id"])
        return {"qualitaet": 5.0 if t["id"] == "a" else 8.0}
    dreh, t = erzeugen._mit_themenwechsel(schreibe, themen[0], themen, [], 6.0)
    assert gerufen == ["a", "b"] and t["id"] == "b" and dreh["qualitaet"] == 8.0


def test_gate_kein_wechsel_ab_minimum_oder_ohne_note():
    themen = [dict(T, id="a"), dict(T, id="b")]
    for q in (6.0, None):
        gerufen = []
        erzeugen._mit_themenwechsel(lambda t: gerufen.append(t["id"]) or {"qualitaet": q}, themen[0], themen, [], 6.0)
        assert gerufen == ["a"]


# --- Themen-Validierung Schema v2 ---
def _pruefe(t, **kw):
    ref = themen_auffuellen
    ort = ref.quelle_erreichbar, ref.quelle_nennt_namen
    ref.quelle_erreichbar, ref.quelle_nennt_namen = (lambda *a, **k: True), (lambda *a, **k: True)
    try:
        return ref.pruefe_thema(t, kw.get("ids", set()), kw.get("titel", []), ["rabatt"])
    finally:
        ref.quelle_erreichbar, ref.quelle_nennt_namen = ort


def test_themen_v2_gueltig():
    assert _pruefe(v2_thema("neu", "Brand new tool")) == []


@pytest.mark.parametrize("aendern,teil", [
    ({"viral_score": 5}, "viral_score"),
    ({"viral_score": "8"}, "viral_score"),
    ({"nutzen": ""}, "nutzen"),
    ({"teilgrund": None}, "teilgrund"),
    ({"fakten": "- eins\n- zwei\n- drei"}, "Punkte"),
    ({"fakten": "- " + "wort " * 300 + "\n- b\n- c\n- d"}, "1200"),
    ({"aktuell_bis": "morgen"}, "aktuell_bis"),
    ({"quelle": "http://x.example"}, "https"),
])
def test_themen_v2_ungueltig(aendern, teil):
    f = _pruefe(v2_thema("neu", "Brand new tool") | aendern)
    assert f and any(teil in x for x in f)


# --- Score-Wahl ---
def test_wahl_hoechster_score_dann_saeule_dann_v1():
    def th(i, s, saeule="tools", **kw):
        return {"id": i, "saeule": saeule, "viral_score": s, "version": 2, "thema": i, "fakten": "x"} | kw
    heute = date(2026, 12, 7)
    themen = [th("a", 7), th("b", 9, "claude"), th("c", 8), {"id": "alt", "saeule": "tools", "thema": "alt", "fakten": "x"}]
    assert erzeugen.waehle_thema(themen, [], heute)["id"] == "b"
    assert erzeugen.waehle_thema(themen, [{"thema": "x", "saeule": "claude"}], heute)["id"] == "c"   # nicht zweimal dieselbe Säule
    assert erzeugen.waehle_thema(themen, [{"thema": "b"}, {"thema": "c"}, {"thema": "a"}], heute)["id"] == "alt"
    abgelaufen = [th("n", 10, aktuell_bis="2026-12-01")] + themen
    assert erzeugen.waehle_thema(abgelaufen, [], heute)["id"] == "b"


# --- Reel 40 s ---
def test_reel_max_dauer_45(monkeypatch):   # 11.12. Viral-Umbau: 45 s (vorher 40)
    assert reel.MAX_DAUER == 45.0 and reel.MIN_DAUER == 18.0
    st = [{"codec_type": "video", "codec_name": "h264", "width": reel.W, "height": reel.H, "r_frame_rate": f"{reel.FPS}/1"},
          {"codec_type": "audio", "codec_name": "aac"}]
    monkeypatch.setattr(pruefen, "pruefe_video", lambda p: [])
    res = {}
    for dauer in ("45.0", "45.5", "17.9", "18.0"):
        monkeypatch.setattr(reel, "ffprobe", lambda p, d=dauer: {"streams": st, "format": {"duration": d}})
        res[dauer] = reel.pruefe_ausgabe("x.mp4")
    assert res["45.0"] == [] and res["18.0"] == []
    assert any("Dauer" in x for x in res["45.5"]) and any("Dauer" in x for x in res["17.9"])


# --- Karussell: 40 Wörter je Folie in allen Layouts ---
@pytest.mark.parametrize("layout", reel.LAYOUTS)
def test_karussell_40_woerter_alle_layouts(tmp_path, layout):
    d = copy.deepcopy(texte.beispiel_karussell())
    for f in d["folien"][1:-1]:
        f["text"] = "x"
        rest = 40 - texte.folie_woerter(f)
        f["text"] = " ".join(f"word{i}" for i in range(rest + 1))   # "x" ersetzt: genau 40 Wörter je Folie
        assert texte.folie_woerter(f) == 40
    assert texte.pruefe_karussell(d, ["rabatt"]) == []
    pfade, alts = karussell.erzeuge_karussell(d, tmp_path, "t", {"layout_karussell": layout})
    assert len(pfade) == len(d["folien"]) and pruefen.pruefe_bilder(pfade, karussell=True) == []
