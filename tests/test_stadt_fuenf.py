"""Wanduhr, ganz graue Klasse, neue Figur man, Stufe im Flur, Turmblick, glattes Blatt."""
import pytest

from .stadt_attrappe import bildort
from .test_stadt_block import Figuren, Teil, bau  # noqa: F401  (bau ist eine Fixture)
from .test_stadt_nebel import stadt, stadt_sets  # noqa: F401
from .test_stadt_schule import e, fig, kugeln, lauf, szene  # noqa: F401  (kugeln ist eine Fixture)

import stadt_bewegung as bew  # noqa: E402
import stadt_schule  # noqa: E402

from autopilot import stadt_story  # noqa: E402


def fehler(s):
    return bew.fehler(s) + bew.szenen_fehler(s)


@pytest.mark.parametrize("zusatz", [{"wanduhr": "13:00"}, {"wanduhr": "acht"}, {"wanduhr": 8}, {"wanduhr": None},
                                    {"wanduhr": "8:00", "set": "square"}, {"wanduhr": "8:00", "stil": None},
                                    {"klasse": True, "klasse_grau": False}, {"klasse": True, "klasse_grau": 1},
                                    {"blatt": True}, {"blatt": 1, "requisiten": ["letter"]},
                                    {"turm_bild": True}, {"turm_bild": True, "turm": True}])
def test_regelfehler(zusatz):
    s = {**szene([fig()], []), **zusatz}
    assert bew.szenen_fehler(s), zusatz


@pytest.mark.parametrize("zusatz", [{"wanduhr": "8:00"}, {"wanduhr": "8:10"}, {"blatt": True, "requisiten": ["letter"]},
                                    {"turm_bild": True, "turm": True, "set": "square"}])
def test_gueltig(zusatz):
    assert not fehler({**szene([fig()], []), **zusatz})


def test_neue_figur_nur_mit_stil_block():
    s = szene([fig("man")], [], stil=None)
    with pytest.raises(ValueError, match="nur mit stil block"):
        stadt.normalisiere(s)
    assert "man" in stadt_story.BLOCK_MENSCHEN and "man" in bew.ALTERBAR
    assert stadt.normalisiere(szene([fig("man")], []))["figuren"][0]["id"] == "man"


@pytest.mark.parametrize("zusatz,set_", [({"platz": "oben"}, "hallway"), ({"platz": "rechts"}, "school"), ({"platz": ["rechts"]}, "hallway")])
def test_sitzplatz_nur_im_flur(zusatz, set_):
    assert any("platz" in f for f in bew.fehler(szene([fig("small_kid")], [e("sitz", "small_kid", **zusatz)], set_=set_)))


def test_sitzplatz_wirkt_nur_mit_feld():
    for zusatz, u in (({}, 0.0), ({"platz": "rechts"}, bew.SITZ_U), ({"platz": "links"}, -bew.SITZ_U)):
        s = {"set": "hallway", "stil": "block", "bewegung": [{**e("sitz", "small_kid", **zusatz), "t0": None}]}
        assert bew.sitz_platz(s, "small_kid", 1.0) == (1.0, u)


def test_auftrag_behaelt_die_neuen_felder():
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).parents[1] / "probe"))
    import bildton_job
    assert {"klasse_grau", "wanduhr", "blatt", "turm_bild"} <= set(bildton_job.SZENE_FELDER)


def test_klasse_grau_macht_alle_acht_grau(monkeypatch, bau):
    stand = []
    monkeypatch.setattr(stadt_schule, "_haare", lambda f, grau: stand.append(grau))
    for art, grau, soll in (("ruhig", True, [1.0] * 8), ("schlaff", False, [1.0, 1.0, 0.0] * 2 + [1.0, 1.0])):
        stand.clear()
        for n in range(8):
            f = {"beine": [], "arme": [], "pfoten": [], "kopf": Teil((0, 0, 0)), "kopf_z": 1.0}
            monkeypatch.setattr(stadt_schule.figuren, "bewege", lambda *a, **k: None)
            stadt_schule._kind(f, Teil((0, 0, 0)), (0.0, 1.0, 0.0), n, art, 1.0, 1.0, 1.0, grau)
        assert stand == soll


@pytest.mark.parametrize("feld,name,set_,req", [({"wanduhr": "8:10"}, "wanduhr", "school", ()),
                                                ({"blatt": True}, "blatt", "school", ("letter",))])
def test_nur_die_szene_mit_feld_zeigt_es(monkeypatch, bau, kugeln, feld, name, set_, req):
    """Die Szene danach ohne Feld zeigt wieder nur das alte Bild."""
    ohne = szene([fig()], [], req=req, set_=set_)
    bilder, _ = lauf(monkeypatch, {**ohne, **feld})
    assert all(name in b["orte"] for b in bilder.values())
    bilder, _ = lauf(monkeypatch, ohne)
    assert not any(name in b["orte"] for b in bilder.values())
    orte = {name: {"col": Teil((0, 0, 0)), "w": Teil((0, 0, 0)), "zeiger": (Teil((0, 0, 0)), Teil((0, 0, 0)))}}
    if name == "wanduhr":
        stadt_schule.stelle_orte(orte, {**ohne, **feld}, 0.0, 0.0, [], [], {})
        assert not orte[name]["col"].hide_render
        stadt_schule.stelle_orte(orte, ohne, 0.0, 0.0, [], [], {})
    else:
        dinge = {"letter": {"col": Teil((0, 0, 0))}}
        dinge["letter"]["col"].hide_render = False
        stadt_schule.stelle_blatt(orte, {**ohne, **feld}, dinge)
        assert not orte[name]["col"].hide_render
        stadt_schule.stelle_blatt(orte, ohne, dinge)
    assert orte[name]["col"].hide_render


def test_turmblick_zifferblatt_ganz_im_bild_und_nicht_verdeckt(monkeypatch, bau, kugeln):
    s = szene([fig("tutor", aktion="look_left")], [], set_="square", turm=True, turm_bild=True, kamera="wide")
    bilder, _ = lauf(monkeypatch, s)
    for b in bilder.values():
        ox, ty, r = b["orte"]["turm"][0][0], stadt_schule.TURM[1] - 0.9, stadt_schule.TURM_R * 1.29
        mitte = (ox + stadt_schule.TURM[0], ty, stadt_schule.TURM_Z)
        px = [bildort(stadt, b, (mitte[0] + d, ty, mitte[2])) for d in (-r, r)]
        py = [bildort(stadt, b, (mitte[0], ty, mitte[2] + d)) for d in (r, -r)]
        assert 0.0 < px[0][0] and px[1][0] < 1.0
        assert 0.33 < py[0][1] < py[1][1] < 0.6
        ort, _, skala = b["orte"]["block_tutor"]
        links = bildort(stadt, b, (ort[0] - 0.64 * skala[0], ort[1], ort[2] + 1.58 * skala[0]))[0]
        assert links > px[1][0] - 0.03
