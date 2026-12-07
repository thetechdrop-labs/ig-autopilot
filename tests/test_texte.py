import json
from types import SimpleNamespace

import pytest

from autopilot import texte

CFG = {"modell": "m-klein", "modell_stark": "m-stark", "ziel_hashtags": 5, "sperrwoerter": ["rabatt"], "max_hashtags": 30}
THEMA = {"id": "xlookup", "thema": "XLOOKUP", "fakten": "x"}


class FakeClient:
    def __init__(self, antworten):
        self.antworten, self.modelle = list(antworten), []
        self.messages = self

    def create(self, model, **kw):
        self.modelle.append(model)
        a = self.antworten.pop(0)
        if isinstance(a, Exception):
            raise a
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=a)])


def gut(stil="B"):
    return json.dumps(texte.beispiel_drehbuch(stil))


def test_beispiele_gueltig():
    for s in texte.STILE:
        assert texte.pruefe_drehbuch(texte.beispiel_drehbuch(s), s) == []


def test_schluessel_fehlt_nutzt_beispiel():
    d = texte.erzeuge_drehbuch("A", THEMA, CFG, {})
    assert d["stil"] == "A" and d["szenen"]


def test_json_in_codeblock_und_modell():
    c = FakeClient(["```json\n" + gut() + "\n```"])
    d = texte.erzeuge_drehbuch("B", THEMA, CFG, {}, client=c)
    assert d["thema_id"] == "xlookup" and c.modelle == ["m-klein"]


def test_wiederholung_dann_rueckfallmodell():
    c = FakeClient(["kein json", "{kaputt", gut()])
    texte.erzeuge_drehbuch("B", THEMA, CFG, {}, client=c)
    assert c.modelle == ["m-klein", "m-klein", "m-stark"]


def test_ein_wiederholversuch_reicht():
    c = FakeClient(["nope", gut()])
    texte.erzeuge_drehbuch("B", THEMA, CFG, {}, client=c)
    assert c.modelle == ["m-klein", "m-klein"]


def test_alles_kaputt_fehler():
    c = FakeClient(["x", RuntimeError("api"), "y"])
    with pytest.raises(texte.DrehbuchFehler):
        texte.erzeuge_drehbuch("B", THEMA, CFG, {}, client=c)


def test_schema_fehler():
    d = texte.beispiel_drehbuch("B")
    d["szenen"] = d["szenen"][:2]
    assert texte.pruefe_drehbuch(d, "B")
    d = texte.beispiel_drehbuch("B")
    d["szenen"][0]["sprechertext"] = ""
    assert texte.pruefe_drehbuch(d, "B")
    d = texte.beispiel_drehbuch("B")
    d["caption"] = "Big rabatt today"
    assert any("Sperrwort" in f for f in texte.pruefe_drehbuch(d, "B", ["rabatt"]))
    d["caption"], d["hashtags"] = "ok", ["kein"]
    assert texte.pruefe_drehbuch(d, "B")


def test_themen_datei():
    nische, themen = texte.lade_themen()
    assert len(themen) == 15 and "KI" in nische and len({t["id"] for t in themen}) == 15
    assert {s: sum(t["saeule"] == s for t in themen) for s in ("tools", "claude", "prompt")} == {"tools": 5, "claude": 5, "prompt": 5}
    assert not any("http" in t["fakten"] for t in themen)


def test_sperrwort_und_link_in_szenentexten():
    for feld, wert in (("sprechertext", "Get a rabatt now"), ("bildtext", "Visit example.com"), ("hook", "Big rabatt")):
        d = texte.beispiel_drehbuch("B")
        if feld == "hook":
            d["hook"] = wert
        else:
            d["szenen"][0][feld] = wert
        assert texte.pruefe_drehbuch(d, "B", ["rabatt"]), feld
