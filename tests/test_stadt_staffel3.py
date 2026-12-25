"""Schreibregeln Staffel 3: Bauplaene, Bogen-Takt, offenes Ende, Szene 1, Bildunterschrift, Gedaechtnis, zweiter Check."""
import json

import pytest

from autopilot import stadt_story
from autopilot.stadt_story import StadtFehler

from .test_stadt_story import WELT, FakeClient, antwort, emma, fixtur, root  # noqa: F401 (root ist eine Fixtur)

PLAENE = WELT["bauplaene"]["town"]
GEFAHR = {b["id"] for b in PLAENE if b["gefahr"]}


def alt(linie, nr, folge, bogen=None, teil=1, teile=1, erster="In this town, lamps stay dark.", ende="The gate is open. Who did it?", **neu):
    """Frueher gespeicherte Folge, nur mit den Feldern, die die Planung liest."""
    return {"id": f"{linie.lower()}{nr:02d}", "serie": "emma" if linie == "E" else "town", "linie": linie, "folge": folge,
            "bogen": bogen, "teil": teil, "teile": teile, "schluss": "part_next" if teil < teile else "none",
            "titel": f"Story {linie}{nr}", "szenen": [{"satz": erster}, {"satz": ende}], **neu}


def bogen(linie, name, folgen, start=1, **neu):
    return [alt(linie, start + i, f, bogen=name, teil=i + 1, teile=len(folgen), **neu) for i, f in enumerate(folgen)]


def einzel(n, **neu):
    """n Einzelfolgen abwechselnd in A und B, Bauplaene in neu['plaene']."""
    plaene = neu.pop("plaene", [None] * n)
    return [alt("AB"[i % 2], i + 1, i + 1, **({"bauplan": p} if p else {}), **neu) for i, p in enumerate(plaene)]


def welt_ohne(*schluessel):
    return {k: v for k, v in WELT.items() if k not in schluessel}


def pruefauftrag(client):
    return " ".join(b["text"] for b in client.pruefungen[0]["system"])


def schreibe_welt(root, welt):
    (root / "content" / "barkington.json").write_text(json.dumps(welt), encoding="utf-8")


# ---------- Bauplaene ----------
def test_acht_bauplaene_klar_verschieden():
    assert len(PLAENE) == 8 and len({b["id"] for b in PLAENE}) == 8 and 1 <= len(GEFAHR) <= 2
    for feld in ("konflikt", "ausgang"):
        texte = [b[feld] for b in PLAENE]
        assert len(set(texte)) == 8
        for t in texte:
            assert len(stadt_story._saetze(t)) == 1, t
            assert not stadt_story._TABU.search(t) and not stadt_story._verbotene(t, WELT["verbotene_namen"]), t
    assert all(isinstance(b["gefahr"], bool) for b in PLAENE)


@pytest.mark.parametrize("welt", [welt_ohne("bauplaene"), {**WELT, "bauplaene": []}, {**WELT, "bauplaene": {"town": "x"}},
                                  {**WELT, "bauplaene": {"town": [{"id": "leer"}, None]}}])
def test_ohne_bauplaene_wie_heute(root, welt):
    schreibe_welt(root, welt)
    c = FakeClient([antwort()])
    d = stadt_story.schreibe_folge(root, "A", [], client=c)
    assert "bauplan" not in d and "Story plan" not in c.aufrufe[0]["messages"][0]["content"]


def test_bauplan_wird_gespeichert_und_steht_im_prompt(root):
    c = FakeClient([antwort(bauplan="vom_modell")])
    d = stadt_story.schreibe_folge(root, "A", [], client=c)
    b = PLAENE[0]
    p = c.aufrufe[0]["messages"][0]["content"]
    assert d["bauplan"] == b["id"] and b["konflikt"] in p and b["ausgang"] in p
    assert stadt_story.pruefe_folge(d) == []
    assert b["ausgang"] in pruefauftrag(c)


def test_bauplan_deterministisch_und_keiner_der_letzten_vier():
    vor = einzel(4, plaene=[PLAENE[i]["id"] for i in (4, 0, 1, 2)])
    plan = stadt_story._plane("A", vor, WELT)
    assert plan["bauplan"] not in {v["bauplan"] for v in vor}
    assert stadt_story._plane("A", vor[::-1], WELT)["bauplan"] == plan["bauplan"]


def test_nie_zweimal_gefahr_hintereinander():
    vor, spur = [], []
    for i in range(30):
        linie = "AB"[i % 2]
        p = stadt_story._plane(linie, vor, WELT)
        for teil in range(1, p["teile"] + 1):
            p = p if teil == 1 else stadt_story._plane(linie, vor, WELT)
            vor.append(alt(linie, int(p["id"][1:]), p["folge"], bogen=p["bogen"] or (f"arc{i}" if p["teile"] > 1 else None),
                           teil=p["teil"], teile=p["teile"], bauplan=p["bauplan"]))
        spur.append(p["bauplan"])
    assert all(x not in spur[max(0, i - 4):i] for i, x in enumerate(spur))
    assert not any(a in GEFAHR and b in GEFAHR for a, b in zip(spur, spur[1:]))
    assert set(spur) == {b["id"] for b in PLAENE}
    erste, zweite = sorted(GEFAHR)
    assert stadt_story._plane("A", einzel(1, plaene=[erste]), WELT)["bauplan"] not in GEFAHR


def test_alle_bauplaene_benutzt_oder_ohne_feld_trotzdem_einer():
    drei = {**WELT, "bauplaene": {"town": PLAENE[:3]}}
    vor = einzel(4, plaene=[b["id"] for b in (PLAENE[0], PLAENE[1], PLAENE[2], PLAENE[1])])
    assert stadt_story._plane("A", vor, drei)["bauplan"] == PLAENE[0]["id"]
    nur_gefahr = {**WELT, "bauplaene": {"town": [b for b in PLAENE if b["gefahr"]][:1]}}
    g = nur_gefahr["bauplaene"]["town"][0]["id"]
    assert stadt_story._plane("A", einzel(1, plaene=[g]), nur_gefahr)["bauplan"] == g
    assert stadt_story._plane("A", einzel(6), WELT)["bauplan"] == PLAENE[0]["id"]
    assert stadt_story._plane("A", einzel(2, plaene=["gibt_es_nicht"] * 2), WELT)["bauplan"] == PLAENE[0]["id"]


def test_linien_nacheinander_verschiedene_bauplaene():
    a = stadt_story._plane("A", [], WELT)
    vor = [alt("A", 1, 1, bogen="sock", teile=3, bauplan=a["bauplan"])]
    assert stadt_story._plane("B", vor, WELT)["bauplan"] != a["bauplan"]


def test_teil_2_und_3_erben_den_bauplan():
    p, q = PLAENE[5]["id"], PLAENE[6]["id"]
    vor = [alt("A", 1, 1, bogen="sock", teile=3, bauplan=p), alt("B", 1, 2, bogen="fog", teile=3, bauplan=q)]
    zwei = stadt_story._plane("A", vor, WELT)
    assert (zwei["teil"], zwei["bauplan"]) == (2, p)
    vor += [alt("A", 2, 3, bogen="sock", teil=2, teile=3, bauplan=p)]
    assert stadt_story._plane("A", vor, WELT)["bauplan"] == p
    ohne = [alt("A", 1, 1, bogen="sock", teile=3)]
    assert stadt_story._plane("A", ohne, WELT)["bauplan"] is None


def test_emma_ohne_bauplan():
    assert stadt_story._plane("E", [], WELT)["bauplan"] is None


@pytest.mark.parametrize("wert", [None, "", 3, ["x"]])
def test_bauplan_feld_falscher_typ(wert):
    assert any("bauplan" in x for x in stadt_story.pruefe_folge({**fixtur(), "bauplan": wert}))


# ---------- Mehr Mehrteiler ----------
def test_zwei_boegen_dann_einzelfolge_dann_bogen():
    assert WELT["einzelfolge_nach_boegen"] == 2
    vor = bogen("A", "one", [1, 3, 5])
    assert stadt_story._plane("A", vor, WELT)["teile"] == 3
    vor += bogen("A", "two", [7, 9, 11], start=4) + bogen("B", "other", [2, 4, 6])
    assert stadt_story._plane("A", vor, WELT)["teile"] == 1
    assert stadt_story._plane("B", vor, WELT)["teile"] == 3
    vor += [alt("A", 7, 13)]
    assert stadt_story._plane("A", vor, WELT)["teile"] == 3


def test_einzelfolge_zuerst_danach_bogen():
    assert stadt_story._plane("A", [alt("A", 1, 1)], WELT)["teile"] == 3


@pytest.mark.parametrize("welt", [welt_ohne("einzelfolge_nach_boegen"), {**WELT, "einzelfolge_nach_boegen": "2"},
                                  {**WELT, "einzelfolge_nach_boegen": 0}])
def test_ohne_zahl_wie_heute(welt):
    assert stadt_story._plane("A", bogen("A", "one", [1, 3, 5]), welt)["teile"] == 1


# ---------- Prompt: offenes Ende, erster Satz, Gedaechtnis ----------
def prompt(linie, vor, welt=WELT):
    return stadt_story._prompt(welt, stadt_story._plane(linie, vor, welt), vor)


def test_offenes_ende_nur_teil_1_und_2():
    assert "what happens next" in prompt("A", [])[1]
    zwei = [alt("A", 1, 1, bogen="sock", teile=3), alt("A", 2, 2, bogen="sock", teil=2, teile=3)]
    assert "what happens next" in prompt("A", zwei[:1])[1]
    assert "what happens next" not in prompt("A", zwei)[1]


def test_except_nicht_zweimal_nacheinander():
    mit = "In this town, everyone hums, except me."
    frei, verboten = "except me.', but it does not have to", "must not use the word 'except'"
    assert frei in prompt("A", [])[1]
    for vor in ([alt("A", 1, 1, erster=mit)], [alt("A", 1, 1, erster=mit), alt("B", 1, 2)]):
        p = prompt("A", vor)[1]
        assert verboten in p and frei not in p
    drei = [alt("A", 1, 1, erster=mit), alt("B", 1, 2), alt("A", 2, 3)]
    assert verboten not in prompt("B", drei)[1]


def test_szene_1_und_bildunterschrift_im_prompt():
    town = prompt("A", [])[1]
    assert "never detail" in town and "real question" in town


def test_gedaechtnis_letzte_zwei_saetze_hoechstens_acht():
    vor = [alt("AB"[i % 2], i + 1, i + 1, ende=f"First part {i}. Second to last {i}. The very last {i}.") for i in range(10)]
    vor += [alt("A", 20, 20, bogen="open", teile=3, ende="Still open one. Still open two."),
            alt("E", 1, 1, ende="Emma one. Emma two."),
            alt("B", 30, 21, bogen="dead", teil=1, teile=1, schluss="part_next", ende="Dead one. Dead two.")]
    p = prompt("B", vor)[1]
    for i in range(2, 10):
        assert f"Second to last {i}. The very last {i}." in p
    for nicht in ("Second to last 0.", "Second to last 1.", "First part 9", "Still open", "Emma two", "Dead two"):
        assert nicht not in p, nicht
    assert "behave differently" in p


def test_gedaechtnis_hoechstens_2500_zeichen():
    lang = " ".join(["word"] * 90)
    vor = [alt("A", i + 1, i + 1, ende=f"Start {i} {lang}. End {i}.") for i in range(8)]
    block = stadt_story._gedaechtnis_block(stadt_story._plane("B", vor, WELT)["geschichten"])
    assert len(block) <= 2500 and "End 7." in block and "End 0." not in block


# ---------- Szene 1 und Bildunterschrift: harte Pruefung nur beim Schreiben ----------
def szene1(**neu):
    d = antwort()
    d["szenen"][0].update(neu)
    return d


@pytest.mark.parametrize("schlecht, meldung", [
    (szene1(figuren=[]), "szene 1: mindestens eine Figur"),
    (szene1(kamera="detail"), "szene 1: mindestens eine Figur"),
    (szene1(kamera="wide"), "szene 1: mindestens eine Figur"),
    (antwort(caption="In this town, bells talk."), "caption: muss mit einer echten Frage"),
    (antwort(caption="In this town, bells talk. Comment your guess. Who knows?"), "caption: kein Aufruf"),
    (antwort(caption="In this town, bells talk. Would you comment yes?"), "caption: kein Aufruf"),
    (antwort(caption="In this town, bells talk. Can you tag a friend who lies?"), "caption: kein Aufruf"),
    (antwort(caption="In this town, bells talk. Will you tell us in the comments?"), "caption: kein Aufruf"),
])
def test_harte_pruefung_geht_in_den_naechsten_versuch(root, schlecht, meldung):
    c = FakeClient([schlecht, antwort()])
    d = stadt_story.schreibe_folge(root, "A", [], client=c)
    assert meldung in c.aufrufe[1]["messages"][0]["content"] and len(c.aufrufe) == 2 and len(c.pruefungen) == 1
    assert d["caption"].endswith("?")


@pytest.mark.parametrize("cap", ["In this town, nobody may comment on the weather. Would you dare?",
                                 'In this town, bells hear you. Would you still say "maybe?"',
                                 "In this town, name tags stay on. Would you take yours off?"])
def test_harmlose_bildunterschrift_bleibt_frei(root, cap):
    assert stadt_story.schreibe_folge(root, "A", [], client=FakeClient([antwort(caption=cap)]))["caption"] == cap


def test_fertige_folgen_bleiben_gueltig():
    """Alte Form: kein bauplan, Szene 1 weit und ohne Figur, Bildunterschrift ohne Frage."""
    f = fixtur()
    assert "bauplan" not in f and f["szenen"][0]["figuren"] == [] and not f["caption"].endswith("?")
    assert stadt_story.pruefe_folge(f) == []
    f["szenen"][0]["kamera"] = "detail"
    assert stadt_story.pruefe_folge(f) == []


# ---------- Zweite Pruefung ----------
def test_schablone_wird_abgelehnt_und_neu_versucht(root):
    c = FakeClient([antwort()])
    c.urteil = {"ok": "nein", "grund": "schablone"}
    with pytest.raises(StadtFehler, match="Modell-Pruefung abgelehnt: schablone"):
        stadt_story.schreibe_folge(root, "A", [], client=c)
    assert len(c.aufrufe) == len(c.pruefungen) == 3
    assert "schablone" in c.aufrufe[1]["messages"][0]["content"]
    assert "schablone" in c.pruefungen[0]["tools"][0]["input_schema"]["properties"]["grund"]["enum"]


def test_zweiter_check_sieht_fruehere_geschichten_und_offenes_ende(root):
    vor = [alt("B", 1, 1, erster="In this town, doors hum.", ende="Mum smiled. The door kept humming.")]
    c = FakeClient([antwort()])
    stadt_story.schreibe_folge(root, "A", vor, client=c)
    system, text = pruefauftrag(c), c.pruefungen[0]["messages"][0]["content"]
    assert "In this town, doors hum." in text and "Mum smiled. The door kept humming." in text
    assert "schablone" in system and "suffers or is in danger" in system and "open ending is intended" in system
    zwei = [alt("A", 1, 1, bogen="sock", teile=2)]
    c2 = FakeClient([antwort()])
    stadt_story.schreibe_folge(root, "A", zwei, client=c2)
    assert "open ending is intended" not in pruefauftrag(c2)


# ---------- Emma ----------
def test_emma_prompt_unveraendert_durch_stadt_regeln():
    stadt = [alt("A", 1, 1, erster="In this town, all hum, except me.", bauplan=PLAENE[0]["id"])]
    mit = prompt("E", stadt)
    ohne = prompt("E", stadt, welt_ohne("bauplaene", "einzelfolge_nach_boegen"))
    assert mit == ohne
    p = mit[1]
    assert "real question" in p
    assert "never detail" in p   # die harte Regel fuer Szene 1 gilt auch fuer Emma
    for nicht in ("Story plan", "behave differently", "the word 'except'", "except me.'", "what happens next"):
        assert nicht not in p, nicht


def test_emma_wird_geschrieben(root):
    d = stadt_story.schreibe_folge(root, "E", [fixtur()], client=FakeClient([antwort(emma())]))
    assert "bauplan" not in d and stadt_story.pruefe_folge(d) == []


def test_except_im_zweiten_satz_zaehlt_mit():
    vor = [alt("A", 1, 1, erster="In this town, everyone hums. Except me.")]
    assert "must not use the word 'except'" in prompt("A", vor)[1]


def detail(**neu):
    s = {"satz": "It said Rosa.", "set": "cellar", "figuren": [], "requisiten": ["photo", "collar"],
         "aufschrift": {"collar": "ROSA"}, "kamera": "detail"}
    return {**fixtur(), "szenen": [fixtur()["szenen"][0], {**s, **neu}]}


@pytest.mark.parametrize("neu, fehler", [
    ({}, True),
    ({"requisiten": ["collar", "photo"]}, True),
    ({"requisiten": ["collar"]}, False),
    ({"aufschrift": {}}, True),
    ({"requisiten": ["door_open", "key"], "aufschrift": {}}, False),
    ({"kamera": "medium"}, False),
    ({"figuren": [{"id": "bruno"}]}, False),
    ({"requisiten": None}, False),
    ({"requisiten": []}, False),
])
def test_detail_ohne_figuren_nur_ein_requisit(neu, fehler):
    assert any("nur ein Requisit" in x for x in stadt_story._neu_fehler(detail(**neu))) is fehler
