"""Bewegte Tueren und Riegel, Flur, Schulfront, neue Figur, Requisiten und Gehen ohne Blender."""
import json
import math
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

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
    assert 12 <= len(probe) <= 27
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


def aufgeloest(bew_, ende, set_="kitchen", req=("door_closed",), worte=(("one", 2.0), ("two", 2.5))):
    """Wie der echte Weg: Woerter aufloesen (mit Klemmen ans Szenenende), dann die Pruefung im Renderer."""
    satz = " ".join(w for w, _ in worte)
    s = szene([fig()] if any(x["art"] == "gehen" for x in bew_) else [], list(req), bew_, set_=set_, satz=satz)
    s["satz"] = satz
    out = dreid.loese_handlungen(s, [[w, t, t + 0.2] for w, t in worte], 0.0, ende)
    stadt.normalisiere(out)
    return out["bewegung"]


@pytest.mark.parametrize("ende", [3.0, 2.6, 2.4, 2.3])
@pytest.mark.parametrize("paar", [(("riegel", "auf"), ("tuer", "auf")), (("tuer", "zu"), ("riegel", "zu")), (("tuer", "knall"), ("riegel", "zu"))])
def test_klemmen_behaelt_die_reihenfolge(ende, paar):
    req = ["door_closed"] if paar[0][1] == "auf" else ["door_open"]
    a, b = aufgeloest([e(art, None, w, ziel=z) for (art, z), w in zip(paar, ("one", "two"))], ende, req=req)
    assert a["t0"] < b["t0"]


def test_klemmen_alle_und_getrennte_tueren():
    a, b = aufgeloest([riegel("auf", "one", nr="alle"), tuer("auf", "two", nr=3)], 2.3, "hallway", ())
    assert a["t0"] < b["t0"]
    a, b = aufgeloest([riegel("auf", "one", nr=1), tuer("auf", "two", nr=2)], 2.3, "hallway", ())
    assert a["t0"] == b["t0"]
    aufgeloest([tuer("auf", "one"), e("gehen", "kid", "two", ziel="herein"), tuer("zu", "three")], 2.4, "hallway", (),
               (("one", 1.0), ("two", 2.0), ("three", 2.5)))


def test_tuer_ohne_wer():
    s = szene([], ["door_closed"], [{"art": "riegel", "ziel": "zu", "ab": None}], set_="kitchen")
    assert pruefe(s) == ([], [])
    assert stadt.normalisiere(dreid.loese_handlungen(s, [["one", 0.0, 1.0]], 0.0, 3.0))["bewegung"][0]["wer"] is None


@pytest.mark.parametrize("ziel,vorher,nachher", [("knall", False, True), ("zu", False, True), ("auf", True, False)])
def test_eisenbalken_nur_an_der_geschlossenen_tuer(monkeypatch, bau, ziel, vorher, nachher):
    b = bilder(monkeypatch, szene([], [], [tuer(ziel)], set_="school_front"))
    assert ("eisen_schule" in b[0]["orte"]) is vorher and ("eisen_schule" in b[NACHHER]["orte"]) is nachher


@pytest.mark.parametrize("set_,req", [("house_front", ["door_closed"]), ("kitchen", ["door_closed"]), ("school_front", [])])
def test_herein_vor_dem_wort_nicht_zu_sehen(monkeypatch, bau, set_, req):
    b = bilder(monkeypatch, szene([fig("woman")], req, [tuer("auf"), e("gehen", "woman", ziel="herein")], set_=set_))
    assert "block_woman" not in b[0]["orte"] and "block_woman" in b[NACHHER]["orte"]


@pytest.mark.parametrize("bew_", [
    [tuer("auf", "two", nr=1), e("gehen", "kid", "three", ziel="herein")],
    [e("gehen", "kid", "two", ziel="herein"), tuer("auf", "four")],
    [tuer("auf", "one"), tuer("zu", "two"), e("gehen", "kid", "four", ziel="herein")],
])
def test_herein_braucht_die_richtige_tuer_zur_richtigen_zeit(bew_):
    a, b = pruefe(szene([fig()], [], bew_, set_="hallway"))
    assert any("herein" in x for x in a) and any("herein" in x for x in b)


def flur_auf(monkeypatch):
    """Flur mit allen Tueren offen: (Kamera, Einheiten mit ihrem letzten Stand)."""
    einheiten, echt = {}, stadt.tueren_.baue
    monkeypatch.setattr(stadt.tueren_, "baue", lambda *a: einheiten.update(echt(*a)) or einheiten)
    b = bilder(monkeypatch, szene([], [], [tuer("auf", nr="alle")], set_="hallway", kamera="wide"))[NACHHER]
    return b["kamera"], einheiten


def lokal(u, p):
    """Weltpunkt im System der Tuereinheit."""
    w, g = u["w"].location, u["w"].rotation_euler[2]
    x, y = p[0] - w[0], p[1] - w[1]
    return x * math.cos(g) + y * math.sin(g), y * math.cos(g) - x * math.sin(g), p[2] - w[2]


def test_flur_oeffnungen_frei_zu_sehen(monkeypatch, bau):
    kamera, einheiten = flur_auf(monkeypatch)
    for ziel in ("flur1", "flur2", "flur3"):
        u = einheiten[ziel]
        w, g = u["w"].location, u["w"].rotation_euler[2]
        for q in (-0.4, 0.0, 0.4):
            punkt = (w[0] + q * math.cos(g), w[1] + q * math.sin(g), 1.2)
            for name in ("flur1", "flur2", "flur3"):
                for blatt, seite, _ in einheiten[name]["blaetter"]:
                    dreh, ort = blatt.rotation_euler[2], blatt.location
                    ecken_ = []
                    for p in (kamera, punkt):
                        x, y, z = lokal(einheiten[name], p)
                        x, y = x - ort[0], y - ort[1]
                        ecken_.append((x * math.cos(dreh) + y * math.sin(dreh), y * math.cos(dreh) - x * math.sin(dreh), z))
                    a, b = ecken_
                    if (a[1] < 0) != (b[1] < 0):   # Sehstrahl kreuzt die Blattebene
                        x, _, z = (i + (j - i) * a[1] / (a[1] - b[1]) for i, j in zip(a, b))
                        assert not (0.0 < seite * x < 1.18 and 0.0 < z < 2.45), (ziel, q, name)


def test_flur_dunkle_oeffnung_vor_der_wand(monkeypatch):
    import stadt_tueren as t
    waende = []
    for name in ("kasten", "kegel", "kugel", "punktlicht"):
        monkeypatch.setattr(stadt_sets, name, (lambda *a, **k: waende.append((a, k)) or SimpleNamespace()) if name == "kasten" else lambda *a, **k: None)
    stadt_sets.set_hallway()
    schraeg = [(a[0], a[1], k["rot"][2]) for a, k in waende if k.get("rot")]
    assert len(schraeg) == 2
    for art, (ort, groesse, rot) in zip(("flur1", "flur3"), schraeg):
        x, y, _, gier = t.ORTE[art]
        hinten = (x - 0.11 * math.sin(gier), y + 0.11 * math.cos(gier))   # Vorderseite der dunklen Flaeche (lokal y = 0.11)
        rueck = (x - 0.13 * math.sin(gier), y + 0.13 * math.cos(gier))
        normal = (math.sin(gier), -math.cos(gier))
        for p in (hinten, rueck):
            assert (p[0] - ort[0]) * normal[0] + (p[1] - ort[1]) * normal[1] >= groesse[0] / 2 + 0.005, art


@pytest.mark.parametrize("text,zeile", [("ABC", 3), ("ABCDEF 12345", 6), ("MMMMMMMMMMMM", 12)])
def test_roboter_schrift_laesst_rand(monkeypatch, text, zeile):
    class O:
        bound_box = [(x, y, 0) for x in (-0.3 * zeile, 0.3 * zeile) for y in (-0.5, 0.5)]
        location = scale = None
    alle = []

    def obj(*a, **k):
        o = O()
        if len(a) > 3:
            o.scale = a[3]
        alle.append(o)
        return o
    monkeypatch.setattr(stadt_sets, "_obj", obj)
    monkeypatch.setattr(stadt_sets, "_textkurve", lambda *a: None)
    monkeypatch.setattr(stadt_sets, "bpy", MagicMock(), raising=False)
    stadt_sets.aufschrift("robot", text)
    breite = 0.6 * zeile * alle[0].scale[0] + 0.024 * alle[0].scale[1]   # samt Versatz der fetten Kopien
    assert breite <= 0.92 * (1 - 2 * 0.07)


# ---------- Innenraum: kein Himmel im Bild ----------
def kulisse(monkeypatch, name):
    """Die Quader eines Sets als (Ort, Masse, Drehung um z, Objekt)."""
    quader = []

    def kasten(pos, groesse, farbe, bevel=0.05, eltern=None, rot=None):
        quader.append((pos, groesse, rot[2] if rot else 0.0, SimpleNamespace(visible_shadow=True)))
        return quader[-1][3]
    with monkeypatch.context() as m:
        for n in ("kegel", "kugel", "bogen", "strang", "kette", "punktlicht", "_zimmerfenster", "_mesh", "_obj", "leer"):
            if hasattr(stadt_sets, n):
                m.setattr(stadt_sets, n, MagicMock())
        m.setattr(stadt_sets, "kasten", kasten)
        stadt_sets.SET_BAUER.get(name, getattr(stadt_sets, "set_" + name, None))()
    return quader


def trifft(q, start, richtung):
    (mx, my, mz), groesse, dreh, _ = q
    c, s = math.cos(dreh), math.sin(dreh)
    ab, weg = 0.0, math.inf
    ort = (start[0] - mx, start[1] - my, start[2] - mz)
    for o, d, g in zip((c * ort[0] + s * ort[1], c * ort[1] - s * ort[0], ort[2]),
                       (c * richtung[0] + s * richtung[1], c * richtung[1] - s * richtung[0], richtung[2]), groesse):
        if abs(d) < 1e-9:
            if abs(o) > g / 2:
                return False
            continue
        a, b = sorted(((-g / 2 - o) / d, (g / 2 - o) / d))
        ab, weg = max(ab, a), min(weg, b)
    return ab <= weg


def loecher(bild, quader):
    """Bildpunkte (x, y), deren Sehstrahl keinen Quader trifft: dort steht Himmel. Raster mit den vier Ecken."""
    cp, linse, ziel_f = bild["kamera"], bild["linse"], bild["ziel_f"]
    f = [v / math.hypot(*bild["blick"]) for v in bild["blick"]]
    q = math.hypot(f[0], f[1])
    r = (f[1] / q, -f[0] / q, 0.0)
    o = (r[1] * f[2], -r[0] * f[2], r[0] * f[1] - r[1] * f[0])
    out = []
    for x in (i / 8 for i in range(9)):
        for y in (j / 16 for j in range(17)):
            d = [a + ((x - 0.5) * stadt.BREITE * b + (ziel_f - y) * c) * 36.0 / linse for a, b, c in zip(f, r, o)]
            if not any(trifft(k, cp, d) for k in quader):
                out.append((x, y))
    return out


FLUR = {"leer": ([], None), "kind": ([fig("kid")], None), "zwei": ([fig("kid", "links"), fig("mother", "rechts")], None),
        "herein": ([fig("kid")], [tuer("auf", "two"), e("gehen", "kid", "four", ziel="herein")]),
        "treppe": ([fig("kid")], [e("sitz", "kid", "two")])}


@pytest.mark.parametrize("kamera", ["wide", "medium", "high", "low", "close"])
@pytest.mark.parametrize("fall", FLUR)
def test_flur_ohne_himmel(monkeypatch, bau, kamera, fall):
    quader, schlimm = kulisse(monkeypatch, "hallway"), []
    figs, bewegung = FLUR[fall]
    echt = stadt.variante
    for k in range(len(stadt.VARIANTEN)):
        monkeypatch.setattr(stadt, "variante", lambda i, kam, k=k: echt(k, kam))
        for zeit in ("tag", "abend"):
            b = bilder(monkeypatch, {**szene(figs, [], bewegung, set_="hallway", kamera=kamera), "zeit": zeit})
            for n in b:
                schlimm += [(k, zeit, n, p) for p in loecher(b[n], quader)][:1]
    assert not schlimm, (len(schlimm), schlimm[:4])


@pytest.mark.parametrize("kamera", ["wide", "medium", "high", "low", "close"])
def test_flur_ohne_himmel_auch_bei_fahrten(monkeypatch, kamera):
    """Weiter herum als GIER_MAX steht keine Kamera; dazu Ausschnitte bis 40 % weiter und verschieden hohe Blickziele."""
    quader = kulisse(monkeypatch, "hallway")
    hoehe, linse, kam_h, _, ziel_f, _ = stadt.KAMERAS[kamera]
    for gier in (-stadt.GIER_MAX, -0.4, 0.0, 0.4, stadt.GIER_MAX):
        for weit, x, y, z in ((1.0, 0.0, 0.0, 1.2), (1.4, -1.5, 1.5, 2.6), (1.4, 1.5, 0.0, 0.6)):
            cp = stadt.kamera_ort((x, y, z), hoehe * weit, linse, kam_h, gier)
            bild = {"kamera": cp, "blick": [a - b for a, b in zip((x, y, z), cp)], "linse": linse, "ziel_f": ziel_f}
            assert not loecher(bild, quader), (gier, weit, x, y, z, loecher(bild, quader)[:4])


def test_flur_waende_ueber_der_alten_hoehe_werfen_keinen_schatten(monkeypatch):
    quader = kulisse(monkeypatch, "hallway")
    for (x, _, z), (_, _, hoch), _, obj in quader:
        assert obj.visible_shadow == (abs(x) < 6.7 and z - hoch / 2 < 7.9)
    assert sum(not q[3].visible_shadow for q in quader) == 5
