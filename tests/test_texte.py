import json
from types import SimpleNamespace

import pytest

from autopilot import texte
from .fakes import FakeClaude, gate_antwort, noten, system_text

CFG = {"modell": "m-klein", "modell_stark": "m-stark", "ziel_hashtags": 5, "sperrwoerter": ["rabatt"], "max_hashtags": 5}
THEMA = {"id": "xlookup", "thema": "XLOOKUP", "fakten": "x"}


class FakeClient:
    def __init__(self, antworten):
        self.antworten, self.modelle = list(antworten), []
        self.messages = self

    def create(self, model, **kw):
        g = gate_antwort(self, kw)
        if g is not None:
            return g
        self.modelle.append(model)
        self.kw = getattr(self, "kw", []) + [kw]
        a = self.antworten.pop(0)
        if isinstance(a, Exception):
            raise a
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=a)])


def v2(stil="B"):
    """Beispiel-Drehbuch mit den v2-Pflichtfeldern (5 Hook-Kandidaten)."""
    d = texte.beispiel_drehbuch(stil)
    d["hook_kandidaten"] = [d["hook"], "Hook two here", "Hook three here", "Hook four here", "Hook five here"]
    return d


def gut(stil="B"):
    return json.dumps(v2(stil))


def test_beispiele_gueltig():
    for s in texte.STILE:
        assert texte.pruefe_drehbuch(texte.beispiel_drehbuch(s), s) == []
        assert texte.pruefe_drehbuch(v2(s), s, thema=THEMA) == []


def test_schluessel_fehlt_nutzt_beispiel():
    d = texte.erzeuge_drehbuch("A", THEMA, CFG, {})
    assert d["stil"] == "A" and d["szenen"]


def test_json_in_codeblock_und_modell():
    c = FakeClient(["```json\n" + gut() + "\n```"])
    d = texte.erzeuge_drehbuch("B", THEMA, CFG, {}, client=c)
    assert d["thema_id"] == "xlookup" and c.modelle == ["m-stark"] and d["qualitaet"] == 9.0


def test_json_fehler_bleibt_beim_erstmodell_kein_rueckfall():
    c = FakeClient(["kein json", "{kaputt", "x", gut()])
    with pytest.raises(texte.DrehbuchFehler):
        texte.erzeuge_drehbuch("B", THEMA, CFG, {}, client=c)
    assert c.modelle == ["m-stark"] * 3   # kein Haiku bei JSON-Fehlern (Phase 1, Punkt 3)


def test_api_ausfall_dann_rueckfallmodell():
    c = FakeClient([RuntimeError("overloaded"), RuntimeError("overloaded"), RuntimeError("overloaded"), gut()])
    texte.erzeuge_drehbuch("B", THEMA, CFG, {}, client=c)
    assert c.modelle == ["m-stark"] * 3 + ["m-klein"]


def test_ein_wiederholversuch_reicht():
    c = FakeClient(["nope", gut()])
    texte.erzeuge_drehbuch("B", THEMA, CFG, {}, client=c)
    assert c.modelle == ["m-stark", "m-stark"]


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
    saeulen = {t["saeule"] for t in themen}
    assert {"tools", "claude", "prompt"} <= saeulen <= set(texte.KATEGORIE)   # 14.12.: themen_auffuellen ergänzt auch karriere/humor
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
        g = gate_antwort(self, kw)
        if g is not None:
            return g
        self.kw = kw
        a = self.antworten.pop(0)
        return SimpleNamespace(content=[SimpleNamespace(type="tool_use", name="drehbuch", input=a)])


def test_tool_antwort():
    c = ToolClient([v2("A")])
    d = texte.erzeuge_drehbuch("A", THEMA, CFG, {}, client=c)
    assert d["thema_id"] == "xlookup" and c.kw["tool_choice"] == {"type": "auto"}
    assert c.kw["tools"][0]["input_schema"]["properties"]["szenen"]["maxItems"] == texte.MAX_SZENEN == 12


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
    d["szenen"][0]["sprechertext"] = " ".join(["wort"] * 25)
    return json.dumps(d)


def test_reparatur_runde_gleiches_modell():
    c = FakeClient([_zu_lang(), gut()])
    texte.erzeuge_drehbuch("B", THEMA, CFG, {}, client=c)
    assert c.modelle == ["m-stark", "m-stark"]
    msg = c.kw[1]["messages"][0]["content"]
    assert "sprechertext über 16 Wörter" in msg and "wortwort"[:4] in msg and "Fix only these points" in msg


def test_validator_fehler_nur_sonnet_reparatur_kein_haiku():
    c = FakeClient([_zu_lang()] * 10)
    with pytest.raises(texte.DrehbuchFehler):
        texte.erzeuge_drehbuch("B", THEMA, CFG, {}, client=c)
    assert c.modelle == ["m-stark"] * 3
    assert "It failed these checks" in c.kw[1]["messages"][0]["content"]   # Fehlerliste in jeder Reparatur


def test_prompt_und_schema_nennen_grenzen():
    _, user = texte._prompt("B", THEMA, "n", 5)
    assert "at most 16 words" in user and "90-105" in user and "hook_kandidaten" in user and "curiosity gap" in user
    assert "16" in texte.drehbuch_schema("B")["properties"]["szenen"]["items"]["properties"]["sprechertext"]["description"]


class Fehler400(Exception):
    status_code = 400


def test_kein_tool_choice_tool_kein_400_fehlversuch():
    c = FakeClient([gut()])
    c_kw = []
    orig = c.create
    def create(model, **kw):
        c_kw.append(kw)
        return orig(model, **kw)
    c.create = create
    texte.erzeuge_drehbuch("B", THEMA, CFG, {}, client=c)
    assert c_kw and all(k["tool_choice"] == {"type": "auto"} for k in c_kw)
    assert "ausschließlich mit einem Aufruf des Tools drehbuch" in system_text(c_kw[0]["system"])


def test_gate_noten_und_kritik_ungekuerzt_im_log(caplog):
    import logging
    caplog.set_level(logging.INFO)
    texte.erzeuge_drehbuch("B", THEMA, CFG, {}, client=FakeClient([gut()]))
    log_text = "\n".join(r.getMessage() for r in caplog.records)
    assert "::group::Gate-Bewertung" in log_text and "neuheit=" in log_text and "faktentreue=" in log_text
    assert "Kritik:" in log_text and "::endgroup::" in log_text


def test_logge_drehbuch_vollstaendig(caplog):
    import logging
    from autopilot import erzeugen
    caplog.set_level(logging.INFO)
    d = {"hook": "Ä" * 500, "szenen": [{"sprechertext": "x" * 900}]}
    erzeugen.logge_drehbuch(d, "reel")
    t = "\n".join(r.getMessage() for r in caplog.records)
    assert t.startswith("::group::Drehbuch reel") and t.rstrip().endswith("::endgroup::")
    assert "Ä" * 500 in t and "x" * 900 in t
