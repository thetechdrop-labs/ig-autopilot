"""Neue Folgen erzaehlen nichts als sichtbar, was stadt_sets nicht baut (Dinge, Wetter, Nebel ohne `wetter`)."""
import copy
import json
from pathlib import Path

import pytest

from autopilot import stadt_story

WELT = stadt_story.lade_welt()
FIXTUR = json.loads((Path(__file__).parent / "fixtures" / "stadt_folge.json").read_text(encoding="utf-8"))


def szene(satz="The road is quiet.", **kw):
    return {"satz": satz, "set": "house_front", "requisiten": [], "kamera": "medium",
            "figuren": [{"id": "bruno"}], **kw}


def fehler(*szenen):
    return stadt_story._neu_fehler({"szenen": [szene(), *szenen], "caption": "Would you stay?"})


@pytest.mark.parametrize("satz, wort", [
    ("A blanket lies there.", "blanket"), ("Two BLANKETS lie there.", "blankets"), ("I see paw prints.", "paw prints"),
    ("One pawprint is left.", "pawprint"), ("The paw-prints stop.", "paw-prints"), ("Small footprints lead away.", "footprints"),
    ("It rains all day.", "rains"), ("The rain stops.", "rain"), ("It is raining.", "raining"), ("Snow covers the roof.", "snow"),
    ("Snowflakes fall.", "snowflakes"), ("A snowman waits.", "snowman"), ("I jump in a puddle.", "puddle"),
    ("She holds an umbrella.", "umbrella"), ("One chair is empty.", "chair"), ("He sits on the bench.", "bench"),
    ("I climb the ladder.", "ladder"), ("A red balloon floats.", "balloon"), ("My cup is full.", "cup"),
    ("Two mugs stand there.", "mugs"), ("I find a gold ring.", "gold ring"), ("His pocket watch stopped.", "pocket watch")])
def test_unsichtbares_wird_abgelehnt(satz, wort):
    f = fehler(szene(satz))
    assert len(f) == 1 and f[0].startswith("szene 2:") and f"'{wort}'" in f[0]


@pytest.mark.parametrize("satz", [
    "Let the bell ring.", "Then the bell rang.", "I ring the bell twice.", "My raincoat is new.", "The training starts.",
    "I pull the string.", "Watch the door.", "The clock strikes nine.", "I keep it in the cupboard.", "She bakes a cupcake.",
    "Snowden is not here.", "He carries a mugshot.",
    "She cups her ear."])
def test_mehrdeutiges_und_wortteile_sind_erlaubt(satz):
    assert fehler(szene(satz)) == []


def test_tasse_steht_in_der_kueche():
    assert fehler(szene("My cup is full.", set="kitchen")) == []


@pytest.mark.parametrize("satz", ["The fog is back.", "It is a foggy night.", "Mist fills the street."])
def test_nebel_braucht_wetter(satz):
    f = fehler(szene(satz))
    assert len(f) == 1 and f[0].startswith("szene 2:") and "wetter" in f[0]


@pytest.mark.parametrize("wetter", ["nebel", "fenster"])
def test_nebel_mit_wetter_in_irgendeiner_szene(wetter):
    assert fehler(szene("The fog is back."), szene(wetter=wetter)) == []


def test_klar_ist_kein_nebel_und_missed_kein_mist():
    assert fehler(szene("The fog is back.", wetter="klar"))
    assert fehler(szene("I missed the foghorn.")) == []


def test_fertige_folge_bleibt_gueltig():
    folge = copy.deepcopy(FIXTUR)
    folge["szenen"][1]["satz"] = "There is a blanket and fog."
    assert stadt_story.pruefe_folge(folge) == []
    assert any("'blanket'" in x for x in stadt_story._neu_fehler(folge))


def test_fehlender_oder_leerer_satz():
    ohne = szene()
    del ohne["satz"]
    assert fehler(ohne, szene(""), szene(None), szene(7), "keine Szene", None) == []
    for sz in (None, [], "x"):
        stadt_story._neu_fehler({"szenen": sz})


def test_schreibanweisung_nennt_verbotenes():
    _, user = stadt_story._prompt(WELT, stadt_story._plane("E", [], WELT), [])
    for wort in ("blanket", "paw prints", "footprints", "rain", "snow", "wetter"):
        assert wort in user
