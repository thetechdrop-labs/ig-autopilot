"""Barkington-Drehbuch: Pruefung, Umwandlung, Schreiben (gefaelschter client, kein echter API-Aufruf)."""
import copy
import json
import re
import shutil
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from autopilot import reel, stadt_story
from autopilot.dreid import DreidFehler
from autopilot.dreid_story import woerter
from autopilot.stadt_story import StadtFehler

ROOT = Path(__file__).resolve().parents[1]
FIXTUR = json.loads((Path(__file__).parent / "fixtures" / "stadt_folge.json").read_text(encoding="utf-8"))
WELT = stadt_story.lade_welt()


def fixtur():
    return copy.deepcopy(FIXTUR)


def emma():
    saetze = ["Max promised to water my plants.", "He said it twice. Very proudly.", "Now they all face the wall.",
              "Max says plants like the view.", "The soil is dry. His shoes are wet.", "He swears he never went outside.",
              "My spare key smells like the forest.", "The fern just turned around. Slowly.", "Max did not water anything.",
              "So who has been feeding them?"]
    szenen = [{"satz": s, "set": "kitchen", "zeit": "abend", "figuren": [{"id": "emma", "ausdruck": "suspicious", "aktion": "talk",
               "platz": "mitte"}], "menge": False, "requisiten": [], "kamera": "medium", "sprecher": "emma"} for s in saetze]
    szenen[0]["satz"] = "Max promised to water my plants this week."
    szenen[2]["satz"] = "Now every single one of them faces the wall."
    szenen[3]["satz"] = "Max says that plants just like the view."
    return {"id": "e01", "serie": "emma", "linie": "E", "folge": 1, "bogen": None, "teil": 1, "teile": 1, "titel": "He Watered Nothing",
            "stimme": None, "szenen": szenen, "schluss": "none", "caption": "Would you ask him about the plants?",
            "hashtags": ["#barkington", "#boyfriend", "#storytime"]}


def antwort(folge=None, **neu):
    """Modellausgabe: nur die Felder, die das Modell liefert. Szene 1 und Bildunterschrift nach den Regeln fuer neue Folgen."""
    f = copy.deepcopy(folge or fixtur())
    if not f["szenen"][0]["figuren"]:
        f["szenen"][0].update(kamera="medium", figuren=[{"id": "bruno", "ausdruck": "neutral", "aktion": "idle", "platz": "mitte"}])
    if not f["caption"].endswith("?"):
        f["caption"] += " Would you ring it?"
    d = {k: f[k] for k in ("titel", "szenen", "caption", "hashtags")}
    d.update(bogen="sock", hinweise=["a", "b", "c"], wendung="x")
    d.update(neu)
    return d


class FakeClient:
    def __init__(self, antworten):
        self.antworten, self.aufrufe = list(antworten), []
        self.urteil, self.pruefungen = {"ok": "ja", "grund": "ok"}, []
        self.messages = self

    def create(self, **kw):
        if kw["tools"][0]["name"] == "pruefung":
            self.pruefungen.append(kw)
            a = self.urteil
        else:
            self.aufrufe.append(kw)
            a = self.antworten.pop(0) if len(self.antworten) > 1 else self.antworten[0]
        if isinstance(a, Exception):
            raise a
        return NS(content=[NS(type="tool_use", input=copy.deepcopy(a))], usage=NS(input_tokens=100, output_tokens=200),
                  stop_reason="end_turn")


@pytest.fixture
def root(tmp_path):
    (tmp_path / "content").mkdir()
    shutil.copy(ROOT / "content" / "barkington.json", tmp_path / "content" / "barkington.json")
    return tmp_path


def andere_folge(satz="In this town, nobody may whistle once the lanterns glow.", **neu):
    f = fixtur()
    f["szenen"][0]["satz"] = satz
    f.update(neu)
    return f


def neuer_text(folge, dreh=1):
    """Andere Saetze gleicher Laenge: in jedem Satz ab Szene 2 die Woerter umgestellt."""
    for s in folge["szenen"][1:]:
        out = []
        for satz in stadt_story._saetze(s["satz"]):
            w = satz[:-1].split()
            w = w[::-1] if dreh == 1 else w[len(w) // 2:] + w[:len(w) // 2]
            out.append(" ".join(w) + satz[-1])
        s["satz"] = " ".join(out)
    return folge


# ---------- Welt ----------
def test_keime_eigenstaendig_ohne_marken():
    town, em = WELT["keime"]["town"], WELT["keime"]["emma"]
    assert len(town) == 40 and len(em) == 30 and len(set(town + em)) == 70
    assert [k for k in town + em if stadt_story._verbotene(k, WELT["verbotene_namen"])] == []


# ---------- pruefen / laden ----------
def test_fixture_und_emma_gueltig(tmp_path):
    assert stadt_story.pruefe_folge(fixtur()) == []
    assert stadt_story.pruefe_folge(emma()) == []
    p = tmp_path / "a01.json"
    p.write_text(json.dumps(fixtur()), encoding="utf-8")
    assert stadt_story.lade_folge(p) == FIXTUR


def test_unbekanntes_set_und_figur_nennen_szene_und_feld():
    d = fixtur()
    d["szenen"][2]["set"] = "garage"
    d["szenen"][3]["figuren"][0]["id"] = "dragon"
    f = stadt_story.pruefe_folge(d)
    assert any(x.startswith("szene 3: set 'garage'") for x in f), f
    assert any(x.startswith("szene 4: figuren id 'dragon'") for x in f), f


@pytest.mark.parametrize("aendern, feld", [
    (lambda s: s.__setitem__("zeit", "morgen"), "zeit"),
    (lambda s: s.__setitem__("kamera", "drone"), "kamera"),
    (lambda s: s.__setitem__("sprecher", "ghost"), "sprecher"),
    (lambda s: s.__setitem__("requisiten", ["gun"]), "requisiten"),
    (lambda s: s.__setitem__("requisiten", "bell"), "requisiten"),
    (lambda s: s.__setitem__("menge", "ja"), "menge"),
    (lambda s: s["figuren"][0].__setitem__("ausdruck", "angry"), "figuren ausdruck"),
    (lambda s: s["figuren"][0].__setitem__("aktion", "fly"), "figuren aktion"),
    (lambda s: s["figuren"][0].__setitem__("platz", "oben"), "figuren platz"),
    (lambda s: s.__setitem__("figuren", s["figuren"] * 3), "figuren"),
    (lambda s: s.__delitem__("kamera"), "feld 'kamera'"),
    (lambda s: s.__setitem__("satz", 5), "satz"),
])
def test_szenenwerte(aendern, feld):
    d = fixtur()
    aendern(d["szenen"][1])
    assert any(x.startswith("szene 2") and feld in x for x in stadt_story.pruefe_folge(d)), stadt_story.pruefe_folge(d)


@pytest.mark.parametrize("aendern, meldung", [
    (lambda d: d.__delitem__("titel"), "feld 'titel' fehlt"),
    (lambda d: d.__setitem__("serie", "city"), "serie"),
    (lambda d: d.__setitem__("linie", "E"), "linie E passt nicht"),
    (lambda d: d.__setitem__("id", "b01"), "id:"),
    (lambda d: d.__setitem__("folge", 0), "folge:"),
    (lambda d: d.__setitem__("titel", "one two three four five six"), "titel"),
    (lambda d: d.__setitem__("szenen", d["szenen"][:15]), "szenen: 15 Szenen"),
    (lambda d: [s.__setitem__("satz", "Short.") for s in d["szenen"][1:]], "Sprechtext"),
    (lambda d: d["szenen"][1].__setitem__("satz", "very " * 40 + "long."), "Sprechtext"),
    (lambda d: [s.__setitem__("satz", s["satz"].replace(".", " and") if i else s["satz"]) for i, s in enumerate(d["szenen"])],
     "Satzlaenge"),
    (lambda d: d["szenen"][0].__setitem__("satz", "Every house has a bell here."), "'In this town,' beginnen"),
    (lambda d: d["szenen"][0].__setitem__("satz", "In this town, every single house has a small old bell that rings when you lie."),
     "erster Satz ueber 14"),
    (lambda d: d.__setitem__("bogen", None), "bogen"),
    (lambda d: d.update(teile=1, schluss="none"), "teile"),
    (lambda d: d.__setitem__("teil", 4), "teil/teile"),
    (lambda d: d.__setitem__("teil", 3), "part_next nur"),
    (lambda d: d.__setitem__("schluss", "soon"), "schluss"),
    (lambda d: d["szenen"][4].__setitem__("satz", "Then she gave me a Pok\u00e9mon card and kissed me."), "verbotener Name/Marke 'pokemon'"),
    (lambda d: d.__setitem__("titel", "Paw Patrol"), "'paw patrol'"),
    (lambda d: d.__setitem__("hashtags", ["#a", "#b", "#robloxstory"]), "'roblox'"),
    (lambda d: d.__setitem__("caption", "In this town, follow for part two."), "follow for"),
    (lambda d: d.__setitem__("caption", "In this town, see www.example.com now."), "Link"),
    (lambda d: d.__setitem__("caption", "Our bell is quiet."), "caption muss"),
    (lambda d: d.__setitem__("caption", "In this town, hush. #quiet"), "caption: Hashtags"),
    (lambda d: d.__setitem__("hashtags", ["#a", "#b"]), "3 bis 5"),
    (lambda d: d.__setitem__("hashtags", ["#a"] * 6), "3 bis 5"),
])
def test_folgenregeln(aendern, meldung):
    d = fixtur()
    aendern(d)
    f = stadt_story.pruefe_folge(d)
    assert any(meldung in x for x in f), f


@pytest.mark.parametrize("kaputt", [None, [], {}, {"szenen": "x"}, {"szenen": [1], "serie": ["x"], "linie": ["A"], "hashtags": "#a"}])
def test_falsche_typen_kein_absturz(kaputt):
    assert stadt_story.pruefe_folge(kaputt)


def test_lade_folge_fehler(tmp_path):
    (tmp_path / "x.json").write_text("{kaputt", encoding="utf-8")
    d = fixtur()
    d["szenen"][0]["set"] = "garage"
    (tmp_path / "y.json").write_text(json.dumps(d), encoding="utf-8")
    for name, meldung in (("x.json", "nicht lesbar"), ("y.json", "szene 1: set"), ("fehlt.json", "nicht lesbar")):
        with pytest.raises(StadtFehler, match=meldung):
            stadt_story.lade_folge(tmp_path / name)
    assert issubclass(StadtFehler, DreidFehler)


# ---------- Umwandeln ----------
@pytest.mark.parametrize("folge", [fixtur(), emma()])
def test_als_drehbuch_durch_segmente_aus(folge):
    dreh = stadt_story.als_drehbuch(folge)
    segs = reel.segmente_aus(dreh)
    gesprochen = [s["sprech"] for s in segs if s["art"] != "outro"]
    assert gesprochen == [s["satz"] for s in folge["szenen"]]
    assert segs[0]["art"] == "intro" and segs[0]["bild"] == folge["titel"]
    assert dreh["stadt"] is folge and dreh["stil"] == "B" and dreh["nische"] == "barkington"
    assert (reel.outro_aus(dreh) is not None) == (folge["schluss"] == "part_next")


def test_outro_part_next_nur_bei_schluss_part_next():
    assert stadt_story.als_drehbuch(fixtur())["outro"] == {"bild": "Follow for Part *2*", "sprech": "Follow for part two."}
    assert "outro" not in stadt_story.als_drehbuch(emma())
    with pytest.raises(StadtFehler):
        stadt_story.als_drehbuch({"szenen": []})


# ---------- Schreiben ----------
def test_neuer_bogen_teil_1(root):
    c = FakeClient([antwort()])
    d = stadt_story.schreibe_folge(root, "A", [], client=c)
    assert (d["id"], d["folge"], d["bogen"], d["teil"], d["teile"], d["schluss"]) == ("a01", 1, "sock", 1, 3, "part_next")
    assert stadt_story.pruefe_folge(d) == [] and len(c.aufrufe) == 1
    zeile = json.loads((root / "log" / "kosten.jsonl").read_text().splitlines()[0])
    assert zeile["modul"] == "stadt_story" and zeile["versuch"] == 1
    assert c.aufrufe[0]["model"] == "claude-sonnet-5-5"


def test_teil_2_bekommt_vorgaenger_und_titel(root):
    a1 = fixtur()
    b1 = andere_folge(id="b01", linie="B", folge=2, bogen="lantern", titel="Lanterns Stay Silent")
    neu = neuer_text(andere_folge("In this town, a quiet bell means somebody is missing.", titel="The Quiet Bell"))
    c = FakeClient([antwort(neu, bogen="ignored")])
    d = stadt_story.schreibe_folge(root, "A", [a1, b1], client=c)
    assert (d["id"], d["folge"], d["bogen"], d["teil"], d["schluss"]) == ("a02", 3, "sock", 2, "part_next")
    p = c.aufrufe[0]["messages"][0]["content"]
    for k in ("part 2 of 3", a1["szenen"][-1]["satz"], "Lanterns Stay Silent", "3 to 4 small clues", "twist must follow from the clues"):
        assert k in p, k
    assert "In this town," in p and "Starting idea" not in p


def test_letzter_teil_und_danach_einzelfolge(root):
    welt = {k: v for k, v in WELT.items() if k != "einzelfolge_nach_boegen"}   # ohne die Zahl: nach jedem Bogen
    (root / "content" / "barkington.json").write_text(json.dumps(welt), encoding="utf-8")
    a1 = fixtur()
    a2 = andere_folge(id="a02", folge=3, teil=2)
    neu = neuer_text(andere_folge("In this town, a quiet bell means somebody is missing.", titel="Nobody Answers"))
    d = stadt_story.schreibe_folge(root, "A", [a1, a2], client=FakeClient([antwort(neu)]))
    assert (d["teil"], d["teile"], d["schluss"]) == (3, 3, "none")
    neu2 = neuer_text(andere_folge("In this town, every window keeps one candle burning.", titel="Candle Count"), 2)
    e = stadt_story.schreibe_folge(root, "A", [a1, a2, d], client=FakeClient([antwort(neu2)]))
    assert (e["id"], e["bogen"], e["teil"], e["teile"], e["schluss"]) == ("a04", None, 1, 1, "none")


def test_emma_ist_einzelfolge(root):
    d = stadt_story.schreibe_folge(root, "E", [fixtur()], client=FakeClient([antwort(emma())]))
    assert (d["id"], d["folge"], d["bogen"], d["schluss"], d["serie"]) == ("e01", 1, None, "none", "emma")


@pytest.mark.parametrize("linie, vorgaenger", [
    ("A", [andere_folge(id="a02", teil=2)]),                        # Teil 1 fehlt, Teil 3 waere dran
    ("A", [andere_folge(szenen=[])]),                               # Teil 2 ohne Inhalt von Teil 1
    ("A", [andere_folge(bogen=None)]),
    ("X", []),
    ("A", ["a01"]),
])
def test_ohne_vorgaenger_fehler_vor_api(root, linie, vorgaenger):
    c = FakeClient([antwort()])
    with pytest.raises(StadtFehler):
        stadt_story.schreibe_folge(root, linie, vorgaenger, client=c)
    assert c.aufrufe == []


def test_dreimal_ungueltig_dann_fehler_mit_grund(root):
    d = antwort()
    d["szenen"][2]["set"] = "garage"
    c = FakeClient([d])
    with pytest.raises(StadtFehler, match="szene 3: set 'garage'"):
        stadt_story.schreibe_folge(root, "A", [], client=c)
    assert len(c.aufrufe) == stadt_story.VERSUCHE == 3
    assert c.aufrufe[-1]["model"] == "claude-haiku-5-5"
    assert not list(root.rglob("a01.json"))


def test_reparatur_beim_zweiten_versuch_und_standardfelder(root):
    schlecht = antwort(caption="Our bell is quiet.")
    gut = antwort()
    for s in gut["szenen"]:
        for k in ("menge", "requisiten", "sprecher"):
            del s[k]
    c = FakeClient([schlecht, gut])
    d = stadt_story.schreibe_folge(root, "A", [], client=c)
    assert stadt_story.pruefe_folge(d) == []
    assert "caption muss" in c.aufrufe[1]["messages"][0]["content"]


def test_erster_satz_fast_gleich_abgelehnt(root):
    alt = andere_folge("In this town, all barns have a bell that rings when you fib.", id="b01", linie="B", folge=2,
                       teil=3, schluss="none")
    c = FakeClient([antwort()])
    with pytest.raises(StadtFehler, match="erster Satz fast gleich wie in Folge b01"):
        stadt_story.schreibe_folge(root, "A", [alt], client=c)
    assert len(c.aufrufe) == 3
    assert not stadt_story._aehnlich("In this town, every barn has one hatch you never lift.",
                                     "In this town, every barn has one shutter you never shut.")


def test_kommentar_aufruf_abgelehnt(root):
    with pytest.raises(StadtFehler, match="Kommentar-Aufruf"):
        stadt_story.schreibe_folge(root, "A", [], client=FakeClient([antwort(caption="In this town, comment BELL below.")]))


def test_api_fehler_kein_schluessel_keine_welt(root, tmp_path_factory, monkeypatch):
    with pytest.raises(StadtFehler, match="Ueberlast"):
        stadt_story.schreibe_folge(root, "A", [], client=FakeClient([RuntimeError("Ueberlast")]))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(StadtFehler, match="ANTHROPIC_API_KEY"):
        stadt_story.schreibe_folge(root, "A", [])
    with pytest.raises(StadtFehler, match="barkington.json"):
        stadt_story.schreibe_folge(tmp_path_factory.mktemp("leer"), "A", [], client=FakeClient([antwort()]))


# ---------- Inhaltsregeln, Wiederholung, zweiter Check, Keime ----------
@pytest.mark.parametrize("satz", ["Blood ran down the wall. The teacher killed the pup.", "She wore Nike shoes. She drank a cold Pepsi.",
                                  "He hid a gun under the bed. It was loaded.", "Grandpa died in the night. Nobody cried."])
def test_gewalt_und_marken_abgelehnt(root, satz):
    d = antwort()
    d["szenen"][5]["satz"] = satz
    c = FakeClient([d])
    with pytest.raises(StadtFehler, match="verbotene"):
        stadt_story.schreibe_folge(root, "A", [], client=c)
    assert c.pruefungen == []


def test_harmlose_woerter_bleiben_frei():
    for satz in ("My skill makes the flowers bloom.", "The clock is wound by the mayor.", "An apple fell. A fantasy book too."):
        assert not stadt_story._TABU.search(satz), satz
        assert stadt_story._verbotene(satz, WELT["verbotene_namen"]) == [], satz
    assert stadt_story._verbotene("#fantasy", WELT["verbotene_namen"]) == []


def test_fertige_geschichten_bestehen_alle_regeln():
    ordner = ROOT.parents[1] / "stadt-runde" / "geschichten2"
    if not ordner.is_dir():
        pytest.skip("Geschichten nur lokal")
    folgen = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(ordner.glob("*.json"))]
    assert len(folgen) == 12
    for i, f in enumerate(folgen):
        assert stadt_story.pruefe_folge(f) == [], f["id"]
        assert stadt_story._wiederholung(f, folgen[:i] + folgen[i + 1:]) == [], f["id"]


def test_gleicher_titel_und_fast_gleicher_text_abgelehnt(root):
    alt = fixtur()
    alt.update(id="b01", linie="B", folge=2, bogen="lantern", teil=3, schluss="none")
    neu = antwort()
    neu["szenen"][0]["satz"] = "In this town, nobody may whistle on Sundays."
    with pytest.raises(StadtFehler, match="Titel fast gleich"):
        stadt_story.schreibe_folge(root, "A", [alt], client=FakeClient([neu]))
    with pytest.raises(StadtFehler, match="Gesamttext fast gleich"):
        stadt_story.schreibe_folge(root, "A", [alt], client=FakeClient([dict(neu, titel="Something Else Entirely")]))


@pytest.mark.parametrize("urteil", [{"ok": "nein", "grund": "wendung"}, {"ok": "vielleicht"}, "keine Ahnung",
                                    RuntimeError("Ueberlast")])
def test_zweiter_check_nein_oder_unlesbar_ist_fehlversuch(root, urteil):
    c = FakeClient([antwort()])
    c.urteil = urteil
    with pytest.raises(StadtFehler):
        stadt_story.schreibe_folge(root, "A", [], client=c)
    assert len(c.aufrufe) == len(c.pruefungen) == 3
    if isinstance(urteil, dict):
        zeilen = (root / "log" / "kosten.jsonl").read_text().splitlines()
        assert len(zeilen) == 6


def test_alle_keime_verbraucht_neue_regel_statt_wiederholung(root):
    keime = WELT["keime"]["emma"]
    vor = [{"id": f"e{i:02d}", "serie": "emma", "linie": "E", "folge": i, "teil": 1, "teile": 1, "titel": f"T{i}"}
           for i in range(1, len(keime) + 1)]
    c = FakeClient([antwort(emma())])
    assert stadt_story.schreibe_folge(root, "E", vor, client=c)["id"] == f"e{len(keime) + 1}"
    p = c.aufrufe[0]["messages"][0]["content"]
    assert "Invent a brand new" in p and "Starting idea" not in p and not any(k in p for k in keime)
    c2 = FakeClient([antwort(emma())])
    stadt_story.schreibe_folge(root, "E", vor[:3], client=c2)
    assert keime[3] in c2.aufrufe[0]["messages"][0]["content"]


@pytest.mark.parametrize("auf, meldung", [
    ({"bell": "W"}, None),
    ({"bell": "x" * 25}, "aufschrift muss"),
    ({"bell": " "}, "aufschrift muss"),
    ({"bell": 7}, "aufschrift muss"),
    ("W", "aufschrift muss"),
    ({"cake": "W"}, "nicht in der Szene"),
    ({"bell": "Nike"}, "aufschrift: verbotener Name"),
])
def test_aufschrift(auf, meldung):
    d = fixtur()
    d["szenen"][1].update(requisiten=["bell"], aufschrift=auf)
    fehler = stadt_story.pruefe_folge(d)
    assert (not fehler) if meldung is None else any(meldung in f for f in fehler), fehler


def test_aufschrift_im_schema():
    welt = stadt_story.lade_welt()
    szene = stadt_story.folge_schema(welt, "town")["properties"]["szenen"]["items"]
    assert set(szene["properties"]["aufschrift"]["properties"]) == set(welt["werte"]["requisiten"])
    assert "aufschrift" not in szene["required"]


# ---------- Sichtbare Texte: Aufschrift und Hashtags durch alle Pruefungen ----------
def mit_aufschrift(text, figuren=None):
    d = antwort()
    d["szenen"][1].update(requisiten=["letter"], aufschrift={"letter": text})
    if figuren is not None:
        d["szenen"][1]["figuren"] = figuren
    return d


@pytest.mark.parametrize("text, grund", [("\u0418IKE", "verbotener Name"), ("GU\u0418 SHOP", "verbotener Inhalt"),
                                         ("por\u200bn", "nicht druckbar"), ("DO NOT\nOPEN", "nicht druckbar"), ("NI\u041aE", "fremder Buchstabe"),
                                         ("50% discount rabatt", "Sperrwort"), ("comment BELL", "Kommentar-Aufruf")])
def test_aufschrift_wird_geprueft(root, text, grund):
    shutil.copy(ROOT / "config.yaml", root / "config.yaml")
    c = FakeClient([mit_aufschrift(text)])
    with pytest.raises(StadtFehler, match=grund):
        stadt_story.schreibe_folge(root, "A", [], client=c)
    assert c.pruefungen == []


def test_hashtags_und_aufschrift_im_modell_check(root):
    c = FakeClient([mit_aufschrift("Nobody loves you. Go.")])
    d = stadt_story.schreibe_folge(root, "A", [], client=c)
    gesehen = c.pruefungen[0]["messages"][0]["content"]
    assert "Nobody loves you. Go." in gesehen and " ".join(d["hashtags"]) in gesehen


def test_sperrwort_in_hashtags(root):
    shutil.copy(ROOT / "config.yaml", root / "config.yaml")
    with pytest.raises(StadtFehler, match="Sperrwort"):
        stadt_story.schreibe_folge(root, "A", [], client=FakeClient([antwort(hashtags=["#rabatt", "#town", "#story"])]))


@pytest.mark.parametrize("text", ["\u0418EVER SIT DOW\u0418", "~OSKAR"])
def test_spiegel_n_und_eingeritzt_bleiben_erlaubt(root, text):
    d = stadt_story.schreibe_folge(root, "A", [], client=FakeClient([mit_aufschrift(text)]))
    assert d["szenen"][1]["aufschrift"] == {"letter": text}


def test_aufschrift_in_spiegel_szene_mit_figur_abgelehnt():
    f = fixtur()
    s = f["szenen"][1]
    s.update(requisiten=["mirror", "letter"], aufschrift={"letter": "Hello"},
             figuren=[{"id": "bruno", "ausdruck": "neutral", "aktion": "idle", "platz": "mitte"}])
    assert any("Spiegel" in x for x in stadt_story.pruefe_folge(f))
    s["figuren"] = []
    assert stadt_story.pruefe_folge(f) == []


def _klang(szene=2, klang="tuer_zu", wann="anfang"):
    return {"szene": szene, "klang": klang, "wann": wann}


def test_klaenge_gueltig_und_optional():
    d = fixtur()
    wort = d["szenen"][1]["satz"].split()[1]
    for klaenge in ([], [_klang(), _klang(wann=f"wort:{wort}"), _klang(3, "wind", "ende")]):
        assert stadt_story.pruefe_folge({**d, "klaenge": klaenge}) == []


@pytest.mark.parametrize("klaenge, meldung", [
    ([_klang(klang="drache")], "unbekannt"),
    ([_klang(klang="../tuer_zu")], "unbekannt"),
    ([_klang(szene=0)], "gibt es nicht"),
    ([_klang(szene=99)], "gibt es nicht"),
    ([_klang(szene=True)], "gibt es nicht"),
    ([_klang(wann="wort:zzzz")], "steht nicht"),
    ([_klang(wann="wort:")], "steht nicht"),
    ([_klang(wann="mitte")], "wann muss"),
    ([_klang()] * 3, "hoechstens 2"),
    ([_klang(1 + i // 2) for i in range(9)], "hoechstens 8"),
    ([{"szene": 1}], "genau szene"),
    (None, "Liste erwartet"),
])
def test_klaenge_abgelehnt(klaenge, meldung):
    f = stadt_story.pruefe_folge({**fixtur(), "klaenge": klaenge})
    assert any("klaenge" in x and meldung in x for x in f), f


def test_klaenge_im_schema_auftrag_und_neuer_folge(root):
    assert "klaenge" not in stadt_story.folge_schema(WELT, "town")["required"]
    assert stadt_story.folge_schema(WELT, "town")["properties"]["klaenge"]["items"]["properties"]["klang"]["enum"] == list(stadt_story.KLAENGE_AUTOMATIK)
    plan = stadt_story._plane("A", [], WELT)
    assert "klaenge" in stadt_story._prompt(WELT, plan, [])[1]
    ohne = stadt_story._baue_folge(fixtur(), plan, [])
    mit = stadt_story._baue_folge({**fixtur(), "klaenge": [_klang()]}, plan, [])
    assert "klaenge" not in ohne and mit["klaenge"] == [_klang()]


def test_blick_nach_oben_ist_im_schema_und_in_der_pruefung_erlaubt():
    welt = stadt_story.lade_welt()
    assert welt["werte"]["aktion"].count("look_up") == 1
    assert '"look_up"' in json.dumps(stadt_story.folge_schema(welt, "town"))
    figur = {"id": "bruno", "ausdruck": "neutral", "aktion": "look_up", "platz": "mitte"}
    assert not [x for x in stadt_story._pruefe_szene(1, {"figuren": [figur]}, welt) if "aktion" in x]


def test_ohne_tuch_feld():
    assert stadt_story.folge_schema(WELT, "town")["properties"]["szenen"]["items"]["properties"]["ohne_tuch"]["type"] == "boolean"
    f = fixtur()
    sz = f["szenen"][1]
    sz.update(requisiten=["mirror"], aufschrift={}, ohne_tuch=True,
              figuren=[{"id": "bruno", "ausdruck": "neutral", "aktion": "idle", "platz": "mitte"}], sprecher=None)
    assert not [x for x in stadt_story.pruefe_folge(f) if "ohne_tuch" in x]
    for neu in ({"ohne_tuch": "ja"}, {"requisiten": []}, {"figuren": []}):
        kaputt = copy.deepcopy(f)
        kaputt["szenen"][1].update(neu)
        assert [x for x in stadt_story.pruefe_folge(kaputt) if "ohne_tuch" in x], neu
