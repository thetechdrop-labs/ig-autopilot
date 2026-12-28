"""Bewegte Tueren und Riegel, Flur, Schulfront, neue Figur, Requisiten und Gehen ohne Blender."""
import json
import math
from pathlib import Path

import pytest

from .stadt_attrappe import bildort, laufe  # noqa: F401
from .test_stadt_bewegung import NACHHER, VORHER, WELT, bilder, e, fig, szene  # noqa: F401
from .test_stadt_block import bau  # noqa: F401
from .test_stadt_nebel import stadt, stadt_sets  # noqa: F401

from autopilot import dreid, stadt_story


def tuer(ziel, ab="three", **kw):
    return e("tuer", None, ab, ziel=ziel, **kw)


def riegel(ziel="zu", ab="three", **kw):
    return e("riegel", None, ab, ziel=ziel, **kw)


def pruefe(s):
    """Fehlertexte beider Pruefungen (Story und Renderer)."""
    import stadt_bewegung as bew
    return [x for x in stadt_story._pruefe_szene(1, s, WELT) if "bewegung" in x], bew.fehler(s)


def test_winkel_und_riegel(monkeypatch):
    import stadt_tueren as t
    knall = [{"ziel": "knall", "t0": 1.0}]
    assert t.winkel(knall, False, 0.5, 0)[0] == t.OFFEN
    assert abs(t.winkel(knall, True, 1.15, 0)[0]) < 0.1
    assert t.winkel([{"ziel": "auf", "t0": 1.0}], True, 0.5, 0)[0] == 0.0
    assert t.winkel([{"ziel": "ruetteln", "t0": 1.0}], False, 1.05, 0)[2] < 0.1
    zu = [{"ziel": "zu", "t0": 1.0}]
    assert t.riegel_lage(zu, 0.9) == (False, 0.0)
    assert t.riegel_lage(zu, 1.2) == (True, 1.0)
    assert t.riegel_lage([{"ziel": "auf", "t0": 1.0}], 0.0) == (True, 1.0)
    assert t.riegel_lage([{"ziel": "zu", "t0": None}], 0.0) == (True, 1.0)


@pytest.mark.parametrize("set_", ["kitchen", "house_front"])
def test_tuer_knallt_und_riegel_faellt(monkeypatch, bau, set_):
    s = szene([], ["door_open"], [tuer("knall"), riegel()], set_=set_, kamera="wide")
    assert pruefe(s) == ([], [])
    b = bilder(monkeypatch, s)
    assert "tuer_tuer" in b[VORHER]["orte"] and "req_door_open" not in b[VORHER]["orte"]
    assert "riegel_tuer" not in b[VORHER]["orte"] and "riegel_tuer" in b[NACHHER]["orte"]


def test_ohne_feld_kein_riegel_und_tuer_wie_bisher(monkeypatch, bau):
    b = bilder(monkeypatch, szene([], ["door_closed"], None, set_="kitchen"))
    assert "req_door_closed" in b[NACHHER]["orte"]
    assert not any(n.startswith(("tuer_", "riegel_")) for n in b[NACHHER]["orte"])


@pytest.mark.parametrize("req,bew_,wort", [
    ([], [riegel()], "keine Tuer"),
    ([], [tuer("zu")], "keine Tuer"),
    (["door_open"], [riegel()], "offener Tuer"),
    (["door_open"], [riegel(ab="two"), tuer("knall", "four")], "offener Tuer"),
    (["door_closed"], [riegel(ab="two"), tuer("auf", "four")], "verriegelter"),
    (["door_closed"], [riegel(nr=2)], "nr muss"),
])
def test_fehler_in_beiden_pruefungen(monkeypatch, req, bew_, wort):
    a, b = pruefe(szene([], req, bew_, set_="kitchen"))
    assert any(wort in x for x in a) and any(wort in x for x in b), (a, b)


def test_neue_figur(monkeypatch, bau):
    import stadt_block as block
    from autopilot.dreid_blender import stadt_bewegung
    assert block.MENSCH["woman"]["iris"] == block.MENSCH["kid"]["iris"] != block.MENSCH["mother"]["iris"]
    assert block.MENSCH["woman"]["haar"] != block.MENSCH["mother"]["haar"]
    assert "woman" in stadt_story.BLOCK_MENSCHEN
    for ausdruck in stadt_bewegung.AUSDRUECKE:
        s = szene([fig("woman", aktion="walk", ausdruck=ausdruck), fig("kid", "links")], ["sofa"], [e("sitz", "kid")], sprecher="woman")
        assert "fig_woman" not in bilder(monkeypatch, s)[NACHHER]["orte"] and "block_woman" in bilder(monkeypatch, s)[NACHHER]["orte"]


def test_flur_drei_tueren_einzeln(monkeypatch, bau):
    s = szene([], [], [tuer("auf", nr=1), riegel(nr=3)], set_="hallway", kamera="wide")
    assert pruefe(s) == ([], []) and stadt.normalisiere({k: v for k, v in s.items() if k != "bewegung"})["set"] == "hallway"
    b = bilder(monkeypatch, s)
    assert {"tuer_flur1", "tuer_flur2", "tuer_flur3"} <= set(b[NACHHER]["orte"])
    assert [n for n in b[NACHHER]["orte"] if n.startswith("riegel_")] == ["riegel_flur3"] and "stufe" not in b[NACHHER]["orte"]


def test_flur_sitzen_auf_der_treppe(monkeypatch, bau):
    s = szene([fig("kid", "links"), fig("mother", "rechts")], [], [e("sitz", "kid", None), e("sitz", "mother", None)], set_="hallway")
    assert pruefe(s) == ([], [])
    b = bilder(monkeypatch, s)[NACHHER]["orte"]
    assert "stufe" in b and b["block_kid"][0][2] > 0.2


def test_flur_regeln():
    for roh in ({"set": "hallway"}, {"set": "hallway", "stil": "block", "requisiten": ["door_open"]}):
        with pytest.raises(ValueError):
            stadt.normalisiere(roh)
        assert any("hallway" in x for x in stadt_story._pruefe_szene(1, roh, WELT))


def test_herein_kommt_von_der_schwelle(monkeypatch, bau):
    s = szene([fig("woman")], ["door_open"], [e("gehen", "woman", None, ziel="herein")], set_="house_front", kamera="wide")
    assert pruefe(s) == ([], [])
    b = bilder(monkeypatch, s)
    ys = [b[n]["orte"]["block_woman"][0][1] for n in (0, VORHER, NACHHER)]
    assert ys[0] > 1.8 and ys[0] > ys[1] > ys[2] and ys[2] < 1.0


@pytest.mark.parametrize("set_", ["house_front", "kitchen"])
def test_herein_endet_am_eigenen_platz(monkeypatch, bau, set_):
    """Der Gang zur Tuer (gehen ohne ziel) darf sich nicht einmischen."""
    kw = {"set_": set_, "kamera": "wide"}
    steht = bilder(monkeypatch, szene([fig("woman")], ["door_open"], None, **kw))[NACHHER]["orte"]["block_woman"][0]
    kommt = bilder(monkeypatch, szene([fig("woman")], ["door_open"], [e("gehen", "woman", None, ziel="herein")], **kw))[NACHHER]["orte"]["block_woman"][0]
    assert all(abs(x - y) < 0.06 for x, y in zip(steht, kommt)), (steht, kommt)


def test_hinausgestossen(monkeypatch, bau):
    s = szene([fig("woman")], ["door_open"], [tuer("knall", stoss="woman")], set_="house_front", kamera="wide")
    assert pruefe(s) == ([], [])
    b = bilder(monkeypatch, s)
    vor, nach = (b[n]["orte"]["block_woman"][0] for n in (VORHER, NACHHER))
    assert vor[1] > 1.8 and nach[1] < 1.0
    assert abs(nach[2]) < 0.01   # steht wieder unten, kein Sturz


@pytest.mark.parametrize("set_,req,bew_", [
    ("kitchen", ["door_open"], [tuer("knall", stoss="kid")]),
    ("house_front", ["door_open"], [tuer("knall", stoss="woman")]),
    ("house_front", ["door_closed"], [e("gehen", "kid", ziel="herein")]),
])
def test_gang_fehler(set_, req, bew_):
    a, b = pruefe(szene([fig()], req, bew_, set_=set_))
    assert a and b


@pytest.mark.parametrize("ding", ["coat", "shoe", "poster"])
def test_neue_requisiten_im_detail(monkeypatch, bau, ding):
    auf = {"aufschrift": {"poster": "ABC"}} if ding == "poster" else {}
    s = szene([], [ding], None, set_="cellar", kamera="detail", **auf)
    assert not [x for x in stadt_story._pruefe_szene(1, s, WELT) if "requisiten" in x or "aufschrift:" in x]
    assert f"req_{ding}" in bilder(monkeypatch, s)[NACHHER]["orte"]
    assert stadt.normalisiere({**s, "aufschrift": {ding: "ABCDEFGHIJKLMNOP"}})["aufschrift"] == ({"poster": "ABCDEFGHIJKL"} if ding == "poster" else {})


def test_schulfront_reihe_vor_der_doppeltuer(monkeypatch, bau):
    figs = [fig("kid", "links"), fig("brother_a", "mitte"), fig("brother_b", "rechts")]
    s = szene(figs, [], None, set_="school_front", kamera="wide", reihe=True)
    b = bilder(monkeypatch, s)[NACHHER]["orte"]
    assert {"tuer_schule", "eisen_schule"} <= set(b) and "riegel_schule" not in b
    assert len({round(b[f"block_{f['id']}"][0][0], 1) for f in figs}) == 3
    b = bilder(monkeypatch, szene(figs, [], [riegel()], set_="school_front", reihe=True))
    assert "riegel_schule" in b[NACHHER]["orte"]


def test_probeszenen_laufen_durch(monkeypatch, bau):
    saetze = "eins zwei drei vier fuenf sechs"
    worte = [[w, 0.5 * k, 0.5 * k + 0.4] for k, w in enumerate(saetze.split())]
    probe = json.loads((Path(__file__).resolve().parents[1] / "probe" / "szenen_tuer.json").read_text(encoding="utf-8"))
    assert 12 <= len(probe) <= 21
    for p in probe:
        s = {**p["szene"], "satz": saetze}
        assert not stadt.bew.fehler(s), p["name"]
        aufgeloest = dreid.loese_handlungen(s, worte, 0.0, 3.0)
        job = {"art": "stadt", "fps": 6, "aufloesung": [720, 1280], "samples": 4, "engine": "BLENDER_EEVEE_NEXT", "dauer": 3.0,
               "frames": 18, "rms": [0.0], "rms_hz": 60, "design": {}, "ausgabe": "x", "segs": [{"start": 0.0, "dauer": 3.0, "szene": aufgeloest}]}
        assert len(laufe(stadt, monkeypatch, job)) == 18, p["name"]


def tueren_im_bild(b):
    """Bildorte der Ecken aller drei Flurtueren."""
    out = []
    for n in ("tuer_flur1", "tuer_flur2", "tuer_flur3"):
        (x, y, z), (_, _, g), _ = b["orte"][n]
        x -= b["orte"]["set_hallway"][0][0]
        ox = b["orte"]["set_hallway"][0][0]
        out += [bildort(stadt, b, (ox + x + q * 0.77 * math.cos(g), y + q * 0.77 * math.sin(g), z + h)) for q in (-1, 1) for h in (0.0, 2.67)]
    return out


@pytest.mark.parametrize("kamera", ["wide", "medium", "low", "high"])
def test_flur_alle_tueren_ganz_im_bild(monkeypatch, bau, kamera):
    b = bilder(monkeypatch, szene([], [], [riegel(nr="alle")], set_="hallway", kamera=kamera))[NACHHER]
    ecken_ = tueren_im_bild(b)
    assert all(0.0 <= x <= 1.0 and 0.0 <= y <= 1.0 for x, y in ecken_), ecken_


@pytest.mark.parametrize("fid,platz", [("kid", "mitte"), ("woman", "rechts")])
def test_flur_figur_laesst_die_mittlere_tuer_frei(monkeypatch, bau, fid, platz):
    import stadt_block as block
    b = bilder(monkeypatch, szene([fig(fid, platz)], [], None, set_="hallway", kamera="wide"))[NACHHER]
    ecken_ = tueren_im_bild(b)
    assert all(0.0 <= x <= 1.0 for x, _ in ecken_), ecken_
    ort, _, skala = b["orte"][f"block_{fid}"]
    ox = b["orte"]["set_hallway"][0][0]
    halb = block.MASSE[fid][1] * block.MASSE[fid][0] * 0.64
    rand = [bildort(stadt, b, (ort[0] + q * halb, ort[1], 1.0))[0] for q in (-1, 1)]
    mitte = [x for x, _ in ecken_[4:8]]
    assert min(rand) >= max(mitte) or max(rand) <= min(mitte), (rand, mitte)
    assert 0.0 <= min(rand) and max(rand) <= 1.0 and skala[0] < stadt.GROESSE[fid]


def test_riegel_alle_und_offen_unsichtbar(monkeypatch, bau):
    b = bilder(monkeypatch, szene([], [], [riegel(ab=None, nr="alle")], set_="hallway"))[NACHHER]["orte"]
    assert {"riegel_flur1", "riegel_flur2", "riegel_flur3"} <= set(b)
    a, c = pruefe(szene([], [], [riegel(nr="alle"), riegel(nr=2)], set_="hallway"))
    assert a and c
    b = bilder(monkeypatch, szene([], ["door_closed"], [riegel("auf", "two")], set_="kitchen"))
    assert "riegel_tuer" in b[0]["orte"] and "riegel_tuer" not in b[NACHHER]["orte"]


def test_rahmen_steht_und_geht_hinein(monkeypatch, bau):
    for ab in (None, "three"):
        s = szene([fig("woman")], ["door_open"], [e("gehen", "woman", ab, ziel="rahmen")], set_="house_front", kamera="wide")
        assert pruefe(s) == ([], [])
        b = bilder(monkeypatch, s)
        start, ende = (b[n]["orte"]["block_woman"] for n in (0, NACHHER))
        assert ende[0][1] == pytest.approx(2.35) and abs(ende[1][2]) < 0.01   # im Rahmen, Gesicht zur Kamera
        assert start[0][1] == pytest.approx(2.35 if ab is None else 1.2)
        ox, tuer_ = b[NACHHER]["orte"]["set_house_front"][0][0], b[NACHHER]["orte"]["tuer_tuer"]
        for q, h in ((-1, 0.24), (1, 0.24), (-1, 3.2), (1, 3.2)):
            x, y = bildort(stadt, b[NACHHER], (ox - 0.43 + q * 0.85, 2.4, h))
            assert 0.0 <= x <= 1.0 and 0.0 <= y <= 1.0, (x, y, tuer_)
    a, c = pruefe(szene([fig("woman")], ["door_closed"], [e("gehen", "woman", ziel="rahmen")], set_="house_front"))
    assert a and c
