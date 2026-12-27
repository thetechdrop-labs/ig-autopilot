"""Szenenfeld `weit` ohne Blender: Feldpruefung und Einstellungen, in denen das Requisit im Bild bleibt."""
import pytest

from .test_stadt_bildfehler import auftrag
from .test_stadt_nebel import stadt, szene

from autopilot import reel, stadt_stimme, stadt_story  # noqa: E402

WELT = stadt_story.lade_welt()
ZWEI = [{"id": "emma", "ausdruck": "neutral", "aktion": "idle", "platz": "links"},
        {"id": "max", "ausdruck": "neutral", "aktion": "look_right", "platz": "rechts"}]


def bild(**kw):
    return szene(**{"set": "kitchen", "kamera": "medium", "requisiten": ["door_closed"], "figuren": ZWEI, **kw})


def einstellungen(*szenen, sekunden=6.0):
    return stadt.regie(auftrag(list(szenen), sekunden=sekunden))[1]


@pytest.mark.parametrize("kw", [{"weit": False}, {"weit": 1}, {"weit": "ja"}, {"weit": True, "requisiten": []}])
def test_falsches_feld_wird_abgelehnt(kw):
    s = bild(**kw)
    with pytest.raises(ValueError, match="weit"):
        stadt.normalisiere(s)
    assert any(f.startswith("szene 3: weit") for f in stadt_story._pruefe_szene(3, s, WELT))


def test_richtiges_feld():
    assert stadt.normalisiere(bild(weit=True))["weit"] is True
    assert "weit" not in stadt.normalisiere(bild())
    assert not [f for f in stadt_story._pruefe_szene(1, bild(weit=True), WELT) if "weit" in f]


@pytest.mark.parametrize("figuren", [ZWEI, ZWEI[:1]])
@pytest.mark.parametrize("kamera", ["medium", "wide", "high"])
def test_kein_schnitt_auf_ein_gesicht(figuren, kamera):
    e = einstellungen(bild(figuren=figuren, kamera=kamera), bild(figuren=figuren, kamera=kamera, weit=True))
    mit = [x for x in e if x["szene"] == 1]
    assert len(mit) > 1
    assert all(x["art"] == "basis" and x["fokus"] is None and x["gier"] == 0.0 and x["faktor"] >= 1.0 and x["eng"] for x in mit)


def test_ohne_feld_schneidet_die_kamera_aufs_gesicht():
    assert any(x["art"] != "basis" for x in einstellungen(bild(), bild()))


def test_stimme_bleibt_gueltig():
    ohne = {"serie": "town", "szenen": [{"satz": "a b"}]}
    mit = {"serie": "town", "szenen": [{"satz": "a b", "weit": True}]}
    assert stadt_stimme.pruefsumme(mit) == stadt_stimme.pruefsumme(ohne)


def test_feld_kommt_in_die_segmente():
    segs = reel.stadt_segmente({"szenen": [bild(weit=True), bild()]})
    assert segs[0]["szene"]["weit"] is True and "weit" not in segs[1]["szene"]
