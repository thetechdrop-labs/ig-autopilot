"""Szenenfeld `laterne_aus` (die Handlaterne erlischt in der Szene) ohne Blender."""
import json
import re
from unittest.mock import MagicMock

import pytest

from .stadt_attrappe import laufe
from .test_stadt_bildfehler import auftrag
from .test_stadt_figuren_neu import WELT, bild, fig
from .test_stadt_im_bett import stumm
from .test_stadt_nebel import stadt

import stadt_sets  # noqa: E402  (Pfad setzt test_stadt_nebel)

from autopilot import stadt_story  # noqa: E402


def mit(ab=0.5, **kw):
    return bild(**{"figuren": [fig("bruno", aktion="hold")], "set": "kitchen", "zeit": "nacht", "kamera": "medium",
                   "requisiten": ["lantern"], "laterne_aus": ab, **kw})


@pytest.mark.parametrize("kw", [
    {"requisiten": []}, {"requisiten": ["cake"]}, {"requisiten": ["lantern", "cake"]}, {"laterne_aus": 1}, {"laterne_aus": -0.1}, {"laterne_aus": 0.96}, {"laterne_aus": "x"},
    {"laterne_aus": None}, {"laterne_aus": True}, {"alle_laternen": True}, {"set": "cellar", "viele": "lantern"},
    {"set": "school", "leerer_tisch": True}, {"set": "square", "figuren": [], "kamera": "above"}])
def test_abgelehnt(kw):
    s = {**mit(), **kw}
    with pytest.raises(ValueError):
        stadt.normalisiere(s)
    fehler = stadt_story._pruefe_szene(3, s, WELT)
    assert any(f.startswith("szene 3: laterne_aus") for f in fehler), fehler


@pytest.mark.parametrize("kw", [
    {}, {"ab": 0}, {"ab": 0.95}, {"set": "square", "lichter_aus": 0.3}, {"set": "forest_edge"}, {"requisiten": ["lantern", "box"]},
    {"figuren": []}])
def test_erlaubt(kw):
    s = mit(**kw)
    assert stadt.normalisiere(s)["laterne_aus"] == s["laterne_aus"]
    assert stadt_story._pruefe_szene(1, {**s, "satz": "a b"}, WELT) == []


def test_autor_kennt_das_feld_nicht_probe_schon():
    assert "laterne_aus" not in stadt.normalisiere(bild([fig("bruno")]))
    for serie, linie in (("town", "A"), ("emma", "E")):
        prompt = json.dumps(stadt_story._prompt(WELT, stadt_story._plane(linie, [], WELT), []))
        assert not re.search(r"\blaterne_aus\b", prompt + json.dumps(stadt_story.folge_schema(WELT, serie)))
    from probe import bildton_job
    assert "laterne_aus" in bildton_job.SZENE_FELDER


def lauf(monkeypatch, szenen):
    """(Bilder, je Bild die Staerken der Punktlichter in der Reihenfolge lantern, cake); Licht gibt es nur mit optik.licht."""
    watt, alt = [], stadt.glut_watt

    def merke(w, *a):
        watt.append(w)
        return alt(w, *a)
    monkeypatch.setattr(stadt, "glut_watt", merke)
    job = auftrag(szenen, sekunden=4.0)
    job["fps"], job["frames"], job["optik"] = 5, int(job["dauer"] * 5), {"licht": "ohne_linking"}
    del job["tempo"]
    with monkeypatch.context() as m:
        bilder = laufe(stadt, m, job, leute=stumm())
    return bilder, watt


def test_glas_und_licht_gehen_in_einer_viertelsekunde_aus_und_kommen_wieder(monkeypatch):
    normal = mit()
    del normal["laterne_aus"]
    bilder, watt = lauf(monkeypatch, [mit(0.5), normal])   # je 4 s, 5 Bilder je Sekunde: aus ab Bild 10
    glas = [bilder[nr].get("flamme") for nr in sorted(bilder)]
    assert all(len(g) == 1 for g in glas)
    glas, licht = [g[0] for g in glas], watt[-len(bilder):]
    assert glas[:9] == [1.0] * 9 and 0 < glas[9] < 1 and glas[10:20] == [0.0] * 10 and glas[20:] == [1.0] * len(glas[20:])
    assert licht[0] > 0 and licht[10:20] == [0] * 10 and licht[20] > 0
    assert all("req_lantern" in b["orte"] for b in bilder.values())   # bleibt als Gegenstand sichtbar


def test_null_ist_von_anfang_an_aus(monkeypatch):
    bilder, watt = lauf(monkeypatch, [mit(0)])
    assert all(b["flamme"] == [0.0] for b in bilder.values()) and not any(watt)


def test_ohne_feld_wird_das_glas_nie_angefasst(monkeypatch):
    s = mit()
    del s["laterne_aus"]
    bilder, _ = lauf(monkeypatch, [s])
    assert all("flamme" not in b for b in bilder.values())


def test_nur_das_glas_der_laterne_wird_gestellt(monkeypatch):
    gesetzt = []
    monkeypatch.setattr(stadt_sets, "_ZMAT", {"@flamme": MagicMock(), "@laterne": MagicMock()})
    monkeypatch.setattr(stadt_sets, "_stelle_mat", lambda name, nr, milch=False, an=1.0: gesetzt.append((name, an)))
    stadt_sets.stelle_flamme("nacht", 0.0)
    assert gesetzt == [("@flamme", 0.0)]
