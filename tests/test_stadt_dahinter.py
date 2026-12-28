"""Szenenfeld `dahinter`: eine Figur steht auf dem Boden halb verdeckt hinter einer anderen (ohne Blender)."""
import inspect

import pytest

from .test_stadt_nebel import stadt
from .test_stadt_reihe_zuletzt import HUSTEN, bild, erlaubt, fig, lehnt_ab

from autopilot import stadt_story  # noqa: E402

ZWEI = [fig("emma", "links"), fig("max", "hinten")]
DREI = [fig("emma", "links"), fig("stranger", "rechts"), fig("max", "hinten")]
VERSTECK = {"wer": "max", "hinter": "emma"}


def versteck(figuren=DREI, **kw):
    return bild(figuren, **{"dahinter": dict(VERSTECK), "requisiten": ["bell"], "weit": True, **kw})


@pytest.mark.parametrize("kw", [
    {"dahinter": True}, {"dahinter": None}, {"dahinter": "max"}, {"dahinter": {"wer": "max"}}, {"dahinter": {**VERSTECK, "mehr": 1}},
    {"dahinter": {"wer": "max", "hinter": "max"}}, {"dahinter": {"wer": "max", "hinter": "mum"}}, {"dahinter": {"wer": [], "hinter": "emma"}},
    {"figuren": DREI + [fig("mum")]}, {"figuren": DREI + DREI[:1]}, {"figuren": ZWEI + [fig("giant")]}, {"sprecher": "max"},
    {"figuren": [fig("emma"), fig("max", aktion="walk")]}, {"figuren": [fig("emma"), fig("max", aktion="talk")]},
    {"figuren": [fig("emma", aktion="walk"), fig("max")]}, {"kamera": "close"}, {"kamera": "over_shoulder"}, {"kamera": "detail"},
    {"reihe": True}, {"menge": True}, {"handlungen": HUSTEN}, {"requisiten": ["bell", "mirror"]}, {"requisiten": ["bell", "sofa"]},
    {"weit": False}])
def test_falsch(kw):
    s = versteck(**kw)
    if s["weit"] is False:
        s.pop("weit")
    lehnt_ab(s, "dahinter")


@pytest.mark.parametrize("figuren", [ZWEI, DREI])
@pytest.mark.parametrize("kamera", stadt.DAHINTER_KAMERAS)
def test_richtig(figuren, kamera):
    erlaubt(versteck(figuren, kamera=kamera), "dahinter")
    assert "dahinter" not in stadt.normalisiere(bild(figuren))


@pytest.mark.parametrize("auf", ["8", {"bell": ""}, {"door_closed": "8"}, {"bell": 8}, None])
def test_schild_muss_wirklich_im_bild_sein(auf):
    s = versteck(aufschrift=auf)
    s.pop("weit")
    lehnt_ab(s, "dahinter")


@pytest.mark.parametrize("figuren", ["fehlt", None, 5, "max", [None, {"id": []}], [{"id": []}, *ZWEI]])
def test_kaputte_figuren_geben_eine_meldung(figuren):
    s = versteck()
    s.pop("figuren")
    if figuren != "fehlt":
        s["figuren"] = figuren
    ids = {"emma", "max"}
    for pruefe in (stadt.dahinter_fehler, stadt_story._dahinter_fehler):
        assert isinstance(pruefe(s, ids, ["bell"]), str)


def test_schild_statt_weit():
    s = versteck(set="house_front", requisiten=["door_closed"], aufschrift={"door_closed": "8"})
    s.pop("weit")
    erlaubt(s, "dahinter")


@pytest.mark.parametrize("figuren, seite", [(ZWEI, 1), (DREI, -1), ([fig("stranger", "links"), fig("emma", "rechts"), fig("max", "hinten")], 1),
                                            ([fig("emma", "rechts"), fig("max", "links")], -1)])
def test_steht_auf_dem_boden_halb_verdeckt(figuren, seite):
    s = stadt.normalisiere(versteck(figuren))
    plan = dict(zip((f["id"] for f in s["figuren"]), stadt.anordnung(s)))
    assert all(p["hoch"] == 0.0 for p in plan.values())
    u = (plan["max"]["u"] - plan["emma"]["u"]) * seite
    assert 0.3 <= u <= 0.7 and 0.5 <= plan["max"]["d"] < 1.0 and plan["emma"]["d"] == 0.0   # ab 1.0 gilt eine Figur als Podestfigur
    if "stranger" in plan:   # auf der Seite ohne den anderen
        assert abs(plan["max"]["u"] - plan["stranger"]["u"]) > abs(plan["emma"]["u"] - plan["stranger"]["u"])


def test_beide_pruefungen_haben_dieselben_regeln():
    def rumpf(f):
        return inspect.getsource(f).split('"""', 2)[2]
    assert rumpf(stadt.dahinter_fehler) == rumpf(stadt_story._dahinter_fehler)
    assert (stadt.DAHINTER_KAMERAS, stadt.DAHINTER_OHNE) == (stadt_story.DAHINTER_KAMERAS, stadt_story.DAHINTER_OHNE)
