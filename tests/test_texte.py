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
        self.kw = getattr(self, "kw", []) + [kw]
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
    c = FakeClient(["kein json", "{kaputt", "x", gut()])
    texte.erzeuge_drehbuch("B", THEMA, CFG, {}, client=c)
    assert c.modelle == ["m-klein"] * 3 + ["m-stark"]


def test_ein_wiederholversuch_reicht():
    c = FakeClient(["nope", gut()])
    texte.erzeuge_drehbuch("B", THEMA, CFG, {}, client=c)
    assert c.modelle == ["m-klein", "m-klein"]


def test_alles_kaputt_fehler():
    c = FakeClient(["x", RuntimeError("api"), "y"] * 2)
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
    assert len(themen) >= 15 and "KI" in nische and len({t["id"] for t in themen}) == len(themen)
    assert {t["saeule"] for t in themen} == {"tools", "claude", "prompt"}
    assert not any("http" in t["fakten"] for t in themen)


def test_sperrwort_und_link_in_szenentexten():
    for feld, wert in (("sprechertext", "Get a rabatt now"), ("bildtext", "Visit example.com"), ("hook", "Big rabatt")):
        d = texte.beispiel_drehbuch("B")
        if feld == "hook":
            d["hook"] = wert
        else:
            d["szenen"][0][feld] = wert
        assert texte.pruefe_drehbuch(d, "B", ["rabatt"]), feld


class ToolClient(FakeClient):
    def create(self, model, **kw):
        self.kw = kw
        a = self.antworten.pop(0)
        return SimpleNamespace(content=[SimpleNamespace(type="tool_use", name="drehbuch", input=a)])


def test_tool_antwort():
    c = ToolClient([texte.beispiel_drehbuch("A")])
    d = texte.erzeuge_drehbuch("A", THEMA, CFG, {}, client=c)
    assert d["thema_id"] == "xlookup" and c.kw["tool_choice"] == {"type": "tool", "name": "drehbuch"}
    assert c.kw["tools"][0]["input_schema"]["properties"]["szenen"]["maxItems"] == 5


def test_text_fallback_codeblock_und_prosa():
    c = FakeClient(["Here you go:\n```json\n" + gut() + "\n```\nHope it helps {x}"])
    assert texte.erzeuge_drehbuch("B", THEMA, CFG, {}, client=c)["stil"] == "B"


def test_text_fallback_anfuehrungszeichen_und_zeilenumbruch():
    d = texte.beispiel_drehbuch("B")
    d["caption"] = 'Say “hi” and "run" it\nnow ' + d["caption"]
    raw = json.dumps(d).replace("\\n", "\n")  # roher Zeilenumbruch im String
    assert texte._json_aus_text("Text {oops} " + raw + " Ende")["caption"].startswith("Say")



def _zu_lang():
    d = texte.beispiel_drehbuch("B")
    d["szenen"][0]["sprechertext"] = " ".join(["wort"] * 20)
    return json.dumps(d)


def test_reparatur_runde_gleiches_modell():
    c = FakeClient([_zu_lang(), gut()])
    texte.erzeuge_drehbuch("B", THEMA, CFG, {}, client=c)
    assert c.modelle == ["m-klein", "m-klein"]
    msg = c.kw[1]["messages"][0]["content"]
    assert "sprechertext über 14 Wörter" in msg and "wortwort"[:4] in msg and "Fix only these points" in msg


def test_reparatur_max_sechs_aufrufe():
    c = FakeClient([_zu_lang()] * 10)
    with pytest.raises(texte.DrehbuchFehler):
        texte.erzeuge_drehbuch("B", THEMA, CFG, {}, client=c)
    assert c.modelle == ["m-klein"] * 3 + ["m-stark"] * 3


def test_prompt_und_schema_nennen_grenzen():
    _, user = texte._prompt("B", THEMA, "n", 5)
    assert "at most 14 words" in user and "40-66" in user
    assert "14" in texte.drehbuch_schema("B")["properties"]["szenen"]["items"]["properties"]["sprechertext"]["description"]


class Fehler400(Exception):
    status_code = 400


def test_tool_choice_400_fallback_und_gemerkt():
    texte._OHNE_TOOL_CHOICE.clear()
    class C(FakeClient):
        def create(self, model, **kw):
            if kw["tool_choice"]["type"] == "tool":
                self.modelle.append(model)
                self.kw = getattr(self, "kw", []) + [kw]
                raise Fehler400('400 tool_choice: type "tool" and "any" are not supported for this model.')
            return super().create(model, **kw)
    c = C([gut(), gut()])
    texte.erzeuge_drehbuch("B", THEMA, CFG, {}, client=c)
    assert [k["tool_choice"]["type"] for k in c.kw] == ["tool", "auto"]
    assert "ausschließlich mit einem Aufruf des Tools drehbuch" in c.kw[1]["system"]
    n = len(c.kw)
    texte.erzeuge_drehbuch("B", THEMA, CFG, {}, client=c)   # gemerkt: kein erneuter 400
    assert [k["tool_choice"]["type"] for k in c.kw[n:]] == ["auto"]
    texte._OHNE_TOOL_CHOICE.clear()
