"""Phase 1 Effizienz (15.12.2026): Prompt-Caching, genaues Kostenlog, Rückfall-Logik, Themen-Batch/Schwelle. Keine API-Aufrufe."""
import json
from types import SimpleNamespace

from autopilot import texte, themen_auffuellen
from .fakes import FakeClaude, noten, system_text
from .test_texte import CFG, THEMA, FakeClient, gut, _zu_lang


class Protokoll(FakeClaude):
    """FakeClaude, der zusätzlich Gate-Aufrufe in `alle` (mit Modell) sammelt und usage mit Cache-Feldern liefert."""
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.alle = []

    def create(self, model, **kw):
        self.alle.append((model, kw))
        return super().create(model, **kw)


def usage(ein=100, aus=50, lesen=800, schreiben=0):
    return SimpleNamespace(input_tokens=ein, output_tokens=aus, cache_read_input_tokens=lesen,
                           cache_creation_input_tokens=schreiben)


def kosten(root):
    return [json.loads(z) for z in (root / "log" / "kosten.jsonl").read_text().splitlines()]


def test_system_ist_cache_block_mit_unveraendertem_text():
    b = texte.system_bloecke("SYS", "drehbuch")
    assert len(b) == 1 and b[0]["type"] == "text" and b[0]["cache_control"] == {"type": "ephemeral"}
    assert b[0]["text"] == ("SYS\nAntworte ausschließlich mit einem Aufruf des Tools drehbuch. "
                            "Schreibe keinen Text vor dem Aufruf: keine Analyse, kein Wörterzählen, keine Erklärung.")


def test_praefix_identisch_ueber_drehbuch_gate_und_reparatur(tmp_path):
    c = Protokoll([_zu_lang(), json.loads(gut())], bewertungen=[noten(5), noten(9)])
    texte.erzeuge_drehbuch("B", THEMA, CFG, {}, client=c, root=tmp_path)
    dreh = [kw for m, kw in c.alle if kw["tools"][0]["name"] == "drehbuch"]
    gate = [kw for m, kw in c.alle if kw["tools"][0]["name"] == "bewertung"]
    assert len(dreh) >= 2 and len(gate) >= 1
    for gruppe in (dreh, gate):   # system und tools byte-gleich -> Cache-Treffer innerhalb des Slots
        assert len({json.dumps(k["system"], sort_keys=True) for k in gruppe}) == 1
        assert len({json.dumps(k["tools"], sort_keys=True) for k in gruppe}) == 1
        assert gruppe[0]["system"][0]["cache_control"] == {"type": "ephemeral"}
    # Themenabhängiges steht nie im gecachten Teil
    assert "XLOOKUP" not in system_text(dreh[0]["system"]) and "XLOOKUP" in dreh[0]["messages"][0]["content"]
    assert "XLOOKUP" not in system_text(gate[0]["system"])


def test_praefix_gleich_fuer_zwei_themen_desselben_laufs():
    s1, _ = texte._prompt("B", THEMA, "nische", 5, playbook="PB")
    s2, _ = texte._prompt("B", {"id": "x2", "thema": "Anderes", "fakten": "y"}, "nische", 5, playbook="PB", laenge="lang")
    assert texte.system_bloecke(s1, "drehbuch") == texte.system_bloecke(s2, "drehbuch")


def test_kosten_felder_cache_modell_versuch_note(tmp_path):
    c = Protokoll([json.loads(gut()), json.loads(gut()), json.loads(gut())], usage=usage(),
                  bewertungen=[noten(6), noten(7), noten(8)])
    texte.erzeuge_drehbuch("B", THEMA, {**CFG, "qualitaet": {"ziel": 9.5, "minimum": 5, "runden": 2}}, {}, client=c, root=tmp_path)
    z = kosten(tmp_path)
    assert [x["modul"] for x in z] == ["drehbuch", "gate"] * 3
    for x in z:   # bestehende Felder bleiben
        assert {"datum", "modul", "input", "output"} <= set(x) and x["input"] == 100 and x["output"] == 50
        assert x["cache_read"] == 800 and x["cache_write"] == 0 and x["modell"] == "m-stark"
    assert [x["versuch"] for x in z if x["modul"] == "gate"] == [1, 2, 3]
    assert [x["note"] for x in z if x["modul"] == "gate"] == [6.0, 7.0, 8.0]
    assert all("note" not in x for x in z if x["modul"] == "drehbuch")


def test_kosten_ohne_cache_felder_in_usage_schreibt_nullen(tmp_path):
    texte.logge_kosten(tmp_path, "x", SimpleNamespace(usage=SimpleNamespace(input_tokens=3, output_tokens=4)))
    assert kosten(tmp_path) == [{"datum": kosten(tmp_path)[0]["datum"], "modul": "x", "input": 3, "output": 4,
                                 "cache_read": 0, "cache_write": 0}]


def test_gate_ausfall_loggt_note_none(tmp_path):
    c = Protokoll([json.loads(gut())], usage=usage(), bewertungen=["kein json"])   # Gate antwortet ohne Noten
    d = texte.erzeuge_drehbuch("B", THEMA, CFG, {}, client=c, root=tmp_path)
    assert d["qualitaet"] is None
    assert [x["note"] for x in kosten(tmp_path) if x["modul"] == "gate"] == [None]


def test_validator_fehler_kein_haiku_api_fehler_haiku():
    c = FakeClient([_zu_lang()] * 6)
    try:
        texte.erzeuge_drehbuch("B", THEMA, CFG, {}, client=c)
    except texte.DrehbuchFehler:
        pass
    assert "m-klein" not in c.modelle
    c = FakeClient([TimeoutError("t"), RuntimeError("529 overloaded"), TimeoutError("t"), gut()])
    texte.erzeuge_drehbuch("B", THEMA, CFG, {}, client=c)
    assert c.modelle == ["m-stark"] * 3 + ["m-klein"]


def test_api_fehlerarten():
    class E(Exception):
        def __init__(self, s):
            self.status_code = s
    assert all(texte._ist_api_fehler(E(s)) for s in (429, 500, 503, 529))
    assert texte._ist_api_fehler(E(400)) and texte._ist_api_fehler(E(404))   # Modell abgelehnt/umbenannt: Rückfall
    assert not texte._ist_api_fehler(ValueError("json"))
    assert texte._ist_api_fehler(TimeoutError()) and texte._ist_api_fehler(RuntimeError("x"))


def test_themen_batch_12_und_schwelle():
    assert themen_auffuellen.MAX_NEU == 12
    assert themen_auffuellen.MIN_VORRAT_STANDARD == 21   # wie config.yaml
    assert themen_auffuellen.WEB_SEARCH_TOOL["max_uses"] == 10


def _vorrat(tmp_path, n):
    (tmp_path / "themen.json").write_text(json.dumps({"nische": "n", "themen": [
        {"id": f"alt{i}", "saeule": "tools", "thema": f"Old topic number {i}", "fakten": "x", "version": 2} for i in range(n)]}))


def test_ausloeser_schwelle_ohne_config_wert(tmp_path):
    _vorrat(tmp_path, 21)   # genau Schwelle: kein Lauf
    c = FakeClaude(["[]"])
    assert themen_auffuellen.auffuellen({}, {}, root=tmp_path, client=c) == 0 and not c.aufrufe
    _vorrat(tmp_path, 20)   # darunter: Lauf, immer mit 12 Themen
    c = FakeClaude(["[]"])
    try:
        themen_auffuellen.auffuellen({"modell_stark": "m"}, {"ANTHROPIC_API_KEY": "k"}, root=tmp_path, client=c)
    except ValueError:   # leere Antwort ist hier egal: es zählt, dass und womit gefragt wurde
        pass
    assert len(c.aufrufe) == 1 and "Find 12 NEW topics" in c.aufrufe[0]["messages"][0]["content"]
    assert c.aufrufe[0]["max_tokens"] == themen_auffuellen.MAX_TOKENS


def test_http_400_und_404_gehen_zu_haiku_json_fehler_nicht():
    class E(Exception):
        def __init__(self, s):
            self.status_code = s
    for status in (400, 404):
        c = FakeClient([E(status)] * 3 + [gut()])
        texte.erzeuge_drehbuch("B", THEMA, CFG, {}, client=c)
        assert c.modelle == ["m-stark"] * 3 + ["m-klein"]
    c = FakeClient(["kein json"] * 6)
    try:
        texte.erzeuge_drehbuch("B", THEMA, CFG, {}, client=c)
    except texte.DrehbuchFehler:
        pass
    assert "m-klein" not in c.modelle


class Themen:
    """Client mit festen Antworten (stop_reason, Text) je Aufruf; merkt die Prompts."""
    def __init__(self, antworten):
        self.antworten, self.prompts, self.messages = list(antworten), [], self

    def create(self, **kw):
        self.prompts.append(kw["messages"][0]["content"])
        stop, text = self.antworten.pop(0)
        return SimpleNamespace(stop_reason=stop, content=[SimpleNamespace(type="text", text=text)],
                               usage=SimpleNamespace(input_tokens=5, output_tokens=6))


def test_themen_abgeschnitten_dann_halbe_zahl(tmp_path):
    _vorrat(tmp_path, 0)
    c = Themen([("max_tokens", '[{"id": "halb'), ("end_turn", "[]")])
    try:
        themen_auffuellen.auffuellen({}, {"ANTHROPIC_API_KEY": "k"}, root=tmp_path, client=c)
    except ValueError:   # leere gültige Antwort: egal, es zählt die zweite Anfrage
        pass
    assert len(c.prompts) == 2 and "Find 12 NEW" in c.prompts[0] and "Find 6 NEW" in c.prompts[1]
    z = kosten(tmp_path)
    assert len(z) == 2 and all(x["modul"] == "themen" and x["modell"] == "claude-sonnet-5-5" for x in z)


def test_themen_zweimal_abgeschnitten_null_themen_kein_absturz(tmp_path, caplog):
    _vorrat(tmp_path, 0)
    c = Themen([("max_tokens", "[{"), ("max_tokens", "[{")])
    assert themen_auffuellen.auffuellen({}, {"ANTHROPIC_API_KEY": "k"}, root=tmp_path, client=c) == 0
    assert len(c.prompts) == 2 and "keine Themen übernommen" in caplog.text
    assert len(json.loads((tmp_path / "themen.json").read_text())["themen"]) == 0


def test_themen_abgeschnitten_zweiter_versuch_uebernimmt_themen(tmp_path):
    """Erste Antwort bei max_tokens abgeschnitten, zweite (halbe Zahl) vollständig: Themen werden übernommen. Kein Netz."""
    from .test_autonomie import thema, themenprojekt, FakeResp
    cfg = themenprojekt(tmp_path, 0)
    cfg["themen"]["min_vorrat"] = 100
    kand = [thema(f"neu-{i}", f"Distinct title {chr(97 + i)}z{i * 7919}") for i in range(6)]

    class S:
        def head(self, *a, **k): return FakeResp(200)
        def get(self, *a, **k): return FakeResp(200, text="Distinct")
    c = Themen([("max_tokens", '[{"id": "halb'), ("end_turn", json.dumps(kand))])
    n = themen_auffuellen.auffuellen(cfg, {"ANTHROPIC_API_KEY": "k"}, root=tmp_path, client=c, session=S())
    assert n == 6 and len(c.prompts) == 2
    assert "Find 12 NEW" in c.prompts[0] and "Find 6 NEW" in c.prompts[1]
    assert len(json.loads((tmp_path / "themen.json").read_text())["themen"]) == 6
