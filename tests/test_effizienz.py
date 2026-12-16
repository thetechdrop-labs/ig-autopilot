"""Phase 1 Effizienz (15.12.2026): Prompt-Caching, genaues Kostenlog, Rückfall-Logik, Themen-Batch/Schwelle. Keine API-Aufrufe."""
import json

import pytest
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
        {"id": f"alt{i}", "saeule": "tools", "thema": f"Old topic number {i}", "fakten": "`a-1` `b-2`", "version": 2} for i in range(n)]}))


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


class Themen2(Themen):
    """Wie Themen, mit usage-Zusatz und gemerkten Aufruf-Argumenten."""
    def __init__(self, antworten, server_tool_use=None, bloecke=None):
        super().__init__(antworten)
        self.kw, self.stu, self.bloecke = [], server_tool_use, bloecke

    def create(self, **kw):
        self.kw.append(kw)
        r = super().create(**kw)
        if self.bloecke is not None:
            r.content = self.bloecke
        if self.stu is not None:
            r.usage.server_tool_use = self.stu
        return r


def _ts(tmp_path):
    from .test_autonomie import thema, themenprojekt, FakeResp

    class S:
        def head(self, *a, **k): return FakeResp(200)
        def get(self, *a, **k): return FakeResp(200, text="Distinct")
    cfg = themenprojekt(tmp_path, 0)
    cfg["themen"]["min_vorrat"] = 100
    return cfg, thema, S()


def test_themen_abgeschnitten_kein_zweiter_lauf_muell_gibt_null(tmp_path):
    _vorrat(tmp_path, 0)
    c = Themen2([("max_tokens", '[{"id": "halb')])
    assert themen_auffuellen.auffuellen({}, {"ANTHROPIC_API_KEY": "k"}, root=tmp_path, client=c) == 0
    assert len(c.prompts) == 1 and len(kosten(tmp_path)) == 1
    assert len(json.loads((tmp_path / "themen.json").read_text())["themen"]) == 0
    c = Themen2([("max_tokens", "Müll [ ohne { Objekt")])
    assert themen_auffuellen.auffuellen({}, {"ANTHROPIC_API_KEY": "k"}, root=tmp_path, client=c) == 0 and len(c.prompts) == 1


def test_themen_abgeschnitten_rettet_vollstaendige_objekte(tmp_path):
    """2 vollständige + 1 halbes Objekt: die 2 werden (nach Prüfung) übernommen, genau 1 API-Aufruf."""
    cfg, thema, s = _ts(tmp_path)
    fk = "- Free and open source\n- Runs on `3 platforms`\n- Install with `pip install x-tool`\n- Surprise: needs no account"
    kand = [thema(f"neu-{i}", f"Distinct title {chr(97 + i)}z{i * 7919}", fakten=fk) for i in range(3)]
    text = "Hier:\n" + json.dumps(kand[:2])[:-1] + ", " + json.dumps(kand[2])[:60]
    c = Themen2([("max_tokens", text)])
    n = themen_auffuellen.auffuellen(cfg, {"ANTHROPIC_API_KEY": "k"}, root=tmp_path, client=c, session=s)
    assert n == 2 and len(c.prompts) == 1
    ids = [t["id"] for t in json.loads((tmp_path / "themen.json").read_text())["themen"]]
    assert ids == ["neu-0", "neu-1"]


def test_themen_abgeschnitten_gerettetes_objekt_wird_geprueft(tmp_path):
    cfg, thema, s = _ts(tmp_path)
    schlecht = thema("neu-9", "Bad one", viral_score=2)
    c = Themen2([("max_tokens", json.dumps([schlecht])[:-1] + ', {"id": "x')])
    assert themen_auffuellen.auffuellen(cfg, {"ANTHROPIC_API_KEY": "k"}, root=tmp_path, client=c, session=s) == 0
    assert len(c.prompts) == 1


def test_themen_tool_use_bei_abbruch_wird_gerettet_soweit_vollstaendig():
    from .test_autonomie import thema
    ts = [thema(f"n{i}", f"Title {i}") for i in range(3)]
    abgebrochen = lambda eingabe: SimpleNamespace(type="tool_use", name="themen_abgeben", input=eingabe)
    # SDK liefert den Input als Text: vollstaendige Objekte, das halbe letzte entfaellt
    roh = '{"themen": ' + json.dumps(ts[:2])[:-1] + ", " + json.dumps(ts[2])[:50]
    assert [t["id"] for t in themen_auffuellen._gerettete_objekte([abgebrochen(roh)])] == ["n0", "n1"]
    # SDK liefert ein Teil-dict: das letzte Element kann halb sein und entfaellt
    assert [t["id"] for t in themen_auffuellen._gerettete_objekte([abgebrochen({"themen": ts})])] == ["n0", "n1"]
    assert themen_auffuellen._gerettete_objekte([abgebrochen({})]) == []
    fremd = SimpleNamespace(type="tool_use", name="anderes_tool", input={"themen": ts})
    assert themen_auffuellen._gerettete_objekte([fremd]) == []


def test_themen_abgeschnittenes_tool_use_liefert_gerettete_themen_ueber_anfrage(tmp_path):
    from .test_autonomie import thema
    ts = [thema(f"n{i}", f"Title {i}") for i in range(3)]
    c = Themen2([("max_tokens", "")], bloecke=[SimpleNamespace(type="tool_use", name="themen_abgeben", input={"themen": ts})])
    with pytest.raises(themen_auffuellen.AbgeschnittenFehler) as ei:
        themen_auffuellen._anfrage(c, "m", "s", "u", root=tmp_path)
    assert [t["id"] for t in ei.value.gerettet] == ["n0", "n1"]


def test_themen_zeitbudget_timeout_mal_versuche_unter_workflowlimit(tmp_path, monkeypatch):
    n = themen_auffuellen.SDK_MAX_RETRIES + 1
    assert themen_auffuellen.ANFRAGE_TIMEOUT * n <= themen_auffuellen.API_BUDGET < 25 * 60
    c = Themen2([("pause_turn", ""), ("pause_turn", ""), ("end_turn", "[]")])
    t = iter([0.0, 0.0, 500.0, 900.0, 900.0, 1000.0])
    monkeypatch.setattr(themen_auffuellen.time, "monotonic", lambda: next(t))
    themen_auffuellen._anfrage(c, "m", "s", "u", root=tmp_path)
    to = [k["timeout"] for k in c.kw]
    assert to[0] <= 600 and all(x * n <= themen_auffuellen.API_BUDGET for x in to)
    # Summe der schlimmsten Faelle (Timeout x Versuche) je Aufruf bleibt im Budget: Restbudget wird nie ueberschritten
    assert to == [600.0, min(600.0, (1200 - 500) / n), min(600.0, (1200 - 900) / n)]


def test_themen_client_mit_max_retries(tmp_path, monkeypatch):
    import anthropic
    gesehen = {}

    class FakeAnth(Themen2):
        def __init__(self, **kw):
            gesehen.update(kw)
            super().__init__([("end_turn", "[]")])
    monkeypatch.setattr(anthropic, "Anthropic", FakeAnth)
    _vorrat(tmp_path, 0)
    try:
        themen_auffuellen.auffuellen({}, {"ANTHROPIC_API_KEY": "k"}, root=tmp_path)
    except ValueError:
        pass
    assert gesehen.get("max_retries") == themen_auffuellen.SDK_MAX_RETRIES


def test_themen_aufruf_mit_timeout_und_32000(tmp_path):
    assert themen_auffuellen.MAX_TOKENS == 32000 and themen_auffuellen.ANFRAGE_TIMEOUT >= 600
    c = Themen2([("end_turn", "[]")])
    themen_auffuellen._anfrage(c, "m", "s", "u", root=tmp_path)
    assert c.kw[0]["max_tokens"] == 32000 and c.kw[0]["timeout"] == pytest.approx(themen_auffuellen.ANFRAGE_TIMEOUT, abs=1)


def test_themen_kostenlog_websuchen(tmp_path):
    themen_auffuellen._anfrage(Themen2([("end_turn", "[]")]), "m", "s", "u", root=tmp_path)
    assert kosten(tmp_path)[-1]["websuchen"] == 0   # Feld fehlt in usage
    themen_auffuellen._anfrage(Themen2([("end_turn", "[]")], SimpleNamespace(web_search_requests=3)), "m", "s", "u", root=tmp_path)
    assert kosten(tmp_path)[-1]["websuchen"] == 3
    themen_auffuellen._anfrage(Themen2([("end_turn", "[]")], SimpleNamespace(web_search_requests=None)), "m", "s", "u", root=tmp_path)
    assert kosten(tmp_path)[-1]["websuchen"] == 0


def test_themen_verworfene_ids_nicht_frei(tmp_path):
    (tmp_path / "log").mkdir()
    (tmp_path / "themen.json").write_text(json.dumps({"nische": "n", "themen": [
        {"id": f"t{i}", "saeule": "tools", "thema": f"Topic {i}", "fakten": "`a-1` `b-2`", "version": 2} for i in range(4)]}))
    zeilen = [{"thema": "t0"}, {"thema": "t1", "verworfen": ["t2", "t2"]}, {"thema": "t0", "verworfen": "t3"},
              {"verworfen": [None, 5, ""]}]
    (tmp_path / "log" / "posts.jsonl").write_text("".join(json.dumps(z) + "\n" for z in zeilen) + "kaputt\n")
    assert themen_auffuellen.verworfene_ids(tmp_path / "log" / "posts.jsonl") == {"t2"}
    assert [t["id"] for t in themen_auffuellen.freie_themen(tmp_path)] == ["t3"]   # t0,t1 benutzt, t2 verworfen
    assert themen_auffuellen.verwendete_ids(tmp_path / "log" / "posts.jsonl") == {"t0", "t1"}
    # Vorratszählung: 1 freies Thema < min_vorrat 21 -> Lauf; mit verworfenem t2 als frei wären es 2
    c = Themen2([("end_turn", "[]")])
    try:
        themen_auffuellen.auffuellen({"themen": {"min_vorrat": 2}}, {"ANTHROPIC_API_KEY": "k"}, root=tmp_path, client=c)
    except ValueError:
        pass
    assert len(c.prompts) == 1


def test_themen_prompt_backtick_regel():
    _, user = themen_auffuellen._prompt(12, ["a"], [])
    assert "backticks" in user and "at least 2" in user and "file name" in user and "command" in user
    assert "Find 12 NEW" in user


# ---------- Themen mit wenig Einzelheiten: neu abgelehnt, vorhandene zählen weiter ----------
def test_pruefe_thema_lehnt_duenne_neue_themen_ab():
    from .test_content_v2 import _pruefe, v2_thema
    assert _pruefe(v2_thema("neu", "Brand new tool")) == []
    for fakten in ("- Free and open source\n- Runs on many platforms\n- Install with the package manager\n- Needs no account",
                   "- Free and open source\n- Install with `pip install x-tool`\n- Runs on many platforms\n- Needs no account"):
        f = _pruefe(v2_thema("neu", "Brand new tool") | {"fakten": fakten})
        assert any("Einzelheiten" in x for x in f), f


def test_freie_themen_zaehlt_arme_v2_themen_mit(tmp_path):
    (tmp_path / "log").mkdir()
    (tmp_path / "themen.json").write_text(json.dumps({"nische": "n", "themen": [
        {"id": "reich", "saeule": "tools", "thema": "A", "fakten": "`a-1` `b-2`", "version": 2},
        {"id": "arm", "saeule": "tools", "thema": "B", "fakten": "nothing concrete", "version": 2},
        {"id": "v1", "saeule": "tools", "thema": "C", "fakten": "x"}]}))
    assert [t["id"] for t in themen_auffuellen.freie_themen(tmp_path)] == ["reich", "arm"]


def test_freie_themen_sperre_verfaellt_nach_14_tagen(tmp_path):
    from datetime import date
    (tmp_path / "log").mkdir()
    (tmp_path / "themen.json").write_text(json.dumps({"nische": "n", "themen": [
        {"id": f"t{i}", "saeule": "tools", "thema": f"Topic {i}", "fakten": "`a-1` `b-2`", "version": 2} for i in range(3)]}))
    zeilen = [{"datum": "2026-12-10", "verworfen": ["t0"]}, {"datum": "2026-11-20", "verworfen": ["t1"]}, {"verworfen": ["t2"]}]
    (tmp_path / "log" / "posts.jsonl").write_text("".join(json.dumps(z) + "\n" for z in zeilen))
    heute = date(2026, 12, 16)
    assert themen_auffuellen.verworfene_ids(tmp_path / "log" / "posts.jsonl", heute) == {"t0", "t2"}
    assert [t["id"] for t in themen_auffuellen.freie_themen(tmp_path, heute)] == ["t1"]
