"""Drehbuchschreiber: Szenenfelder `schlaeft`, `blinzelt`, `starr`, `sahne` in Pruefung, Schema, Auftrag und neuer Folge."""
import pytest

from autopilot import stadt_story

from .test_stadt_story import WELT, FakeClient, antwort, fixtur, root  # noqa: F401  root ist eine Fixture

FELDER = ("schlaeft", "blinzelt", "starr", "sahne")


def figuren(*ids):
    return [{"id": i, "ausdruck": "neutral", "aktion": "idle", "platz": "mitte"} for i in ids]


def mit(sprecher=None, **felder):
    f = fixtur()
    f["szenen"][1].update(figuren=figuren("bruno", "max"), sprecher=sprecher, **felder)
    return stadt_story.pruefe_folge(f)


def neu(satz, *ids, **felder):
    return stadt_story._sichtbar_fehler([{"satz": satz, "figuren": figuren(*ids), **felder}])


def test_folge_ohne_felder_bleibt_gueltig():
    assert stadt_story.pruefe_folge(fixtur()) == []


@pytest.mark.parametrize("felder", [
    {"schlaeft": []}, {"schlaeft": ["max", "bruno"]}, {"blinzelt": "max"}, {"starr": ["menge"]}, {"starr": ["max", "menge"]},
    {"sahne": "bruno"}])
def test_gueltige_felder(felder):
    assert mit(**felder) == []


@pytest.mark.parametrize("feld, wert", [
    ("schlaeft", ["emma"]), ("schlaeft", "max"), ("schlaeft", [1]), ("schlaeft", [["max"]]), ("schlaeft", [{"id": "max"}]),
    ("schlaeft", None), ("schlaeft", ["menge"]), ("starr", ["emma"]), ("starr", "menge"), ("starr", [None]),
    ("blinzelt", "emma"), ("blinzelt", ["max"]), ("blinzelt", "menge"), ("blinzelt", None),
    ("sahne", "emma"), ("sahne", {"id": "max"}), ("sahne", "menge"), ("sahne", 3)])
def test_falsche_felder(feld, wert):
    f = mit(**{feld: wert})
    assert len(f) == 1 and f[0].startswith(f"szene 2: {feld}"), f


def test_schlafende_figur_spricht_nicht():
    f = mit(sprecher="max", schlaeft=["max"])
    assert len(f) == 1 and "sprecher" in f[0], f
    assert mit(sprecher="bruno", schlaeft=["max"]) == []


def test_kaputte_figuren_kein_absturz():
    for fg in (None, "max", [1], [{"id": ["max"]}]):
        f = fixtur()
        f["szenen"][1].update(figuren=fg, schlaeft=["max"], blinzelt="max", sahne="max", starr=["max"])
        assert stadt_story.pruefe_folge(f)
        stadt_story._sichtbar_fehler([{**f["szenen"][1], "satz": "Max is asleep."}])


@pytest.mark.parametrize("satz, ids, wer", [
    ("Max is asleep on the sofa.", ("max",), "max"),
    ("Max was still fast asleep.", ("max",), "max"),
    ("Then Mum fell asleep.", ("mum", "bruno"), "mum"),
    ("My mother snores by the stove.", ("mum",), "mum"),
    ("The mayor snored all evening.", ("mayor",), "mayor"),
    ("The mayor\u2019s asleep at his desk.", ("mayor",), "mayor"),
    ("My boyfriend is sleeping again.", ("max", "emma"), "max"),
    ("I can hear the shopkeeper snoring.", ("shopkeeper",), "shopkeeper"),
    ("Max is asleep, so I ask Emma.", ("max", "emma"), "max"),
    ("The bell rings and Max is sleeping.", ("max", "bruno"), "max"),
])
def test_schlaf_verlangt_feld(satz, ids, wer):
    f = neu(satz, *ids)
    assert len(f) == 1 and "schlaeft" in f[0] and repr(wer) in f[0], f
    assert neu(satz, *ids, schlaeft=[wer]) == []
    assert neu(satz, *(i for i in ids if i != wer)) == []   # nicht im Bild


def test_mehrere_schlafen():
    f = neu("Max and Emma are asleep.", "max", "emma")
    assert len(f) == 2 and "'max'" in f[0] and "'emma'" in f[1], f
    assert neu("Max and Emma are asleep.", "max", "emma", schlaeft=["emma", "max"]) == []


@pytest.mark.parametrize("satz", ["Max blinked.", "Only Max blinks twice.", "This time, Max blinked.", "I saw Max blinking."])
def test_blinzeln_verlangt_feld(satz):
    f = neu(satz, "max", "emma")
    assert len(f) == 1 and "blinzelt" in f[0] and "'max'" in f[0], f
    assert neu(satz, "max", "emma", blinzelt="max") == []
    assert neu(satz, "max", "emma", blinzelt="emma")
    assert neu(satz, "emma") == []


def test_zwei_blinzeln_ein_feld_reicht():
    for satz in ("Max and Emma blinked.", "Max blinked. Then Emma blinked."):
        assert len(neu(satz, "max", "emma")) == 1
        assert neu(satz, "max", "emma", blinzelt="emma") == []


@pytest.mark.parametrize("satz", [
    "Mum never sleeps.", "Max didn't blink.", "Max is not asleep.", "Max isn\u2019t sleeping.", "Max has never slept here.",
    "Nobody has seen Max sleeping.", "Neither Max nor Emma sleeps.", "Max blinked not once.", "If Max is asleep, we go.",
    "Before Max sleeps, he counts lanterns.", "Is Max asleep?", "I thought Max was asleep.", "Max pretends to be asleep.",
    "The pup next to Max is sleeping.", "The lantern behind Max is blinking.", "Max's blinking lantern is gone.",
    "Max's sleeping cat is gone.", "Max has a sleeping bag.", "He was asleep on the sofa.", "They were all asleep.",
    "Everybody sleeps here, says Max.", "Max wants to sleep."])
def test_im_zweifel_kein_fehler(satz):
    assert neu(satz, "max", "mum", "emma") == []


def test_nur_neue_folgen():
    f = fixtur()
    f["szenen"][1].update(satz="Max is asleep on the sofa.", figuren=figuren("max"), sprecher=None)
    assert stadt_story.pruefe_folge(f) == []
    assert any("schlaeft" in x for x in stadt_story._neu_fehler(f))


def test_schema_und_auftrag():
    schema = stadt_story.folge_schema(WELT, "town")
    szene = schema["properties"]["szenen"]["items"]
    for k in FELDER:
        assert szene["properties"][k]["description"].isascii() and k not in szene["required"]
    assert szene["required"] == list(stadt_story.SZENENFELDER) + ["vortrag"]
    assert "menge" in szene["properties"]["starr"]["items"]["enum"]
    assert "menge" in szene["properties"]["schlaeft"]["items"]["enum"]
    assert "menge" not in szene["properties"]["blinzelt"]["enum"]
    plan = stadt_story._plane("A", [], WELT)
    assert all(k in stadt_story._prompt(WELT, plan, [])[1] for k in FELDER)


def test_leere_felder_fallen_weg(root):  # noqa: F811
    a = antwort()
    a["szenen"][1].update(schlaeft=[], blinzelt="", starr=None, sahne=None)
    d = stadt_story.schreibe_folge(root, "A", [], client=FakeClient([a]))
    assert not set(FELDER) & set(d["szenen"][1])


def test_neue_folge_wird_nachgebessert(root):  # noqa: F811
    schlecht, gut = antwort(), antwort()
    for a in (schlecht, gut):
        a["szenen"][1].update(satz="Max is asleep on the sofa.", figuren=figuren("max"), sprecher=None)
    gut["szenen"][1]["schlaeft"] = ["max"]
    c = FakeClient([schlecht, gut])
    d = stadt_story.schreibe_folge(root, "A", [], client=c)
    assert d["szenen"][1]["schlaeft"] == ["max"] and len(c.aufrufe) == 2
    assert "schlaeft" in c.aufrufe[1]["messages"][0]["content"]
