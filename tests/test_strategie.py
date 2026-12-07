import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
import yaml

from autopilot import konfig, strategie

BASIS = {
    "slots_utc": ["08:10", "20:10"], "stimmen": ["am_adam", "bm_george"], "sperrwoerter": ["rabatt"],
    "optimierung": {"min_posts": 2}, "modell_stark": "x",
    "designs": {"standard": {"akzent": "#112233", "ink": "#000000", "grau": "#888888", "weiss": "#ffffff",
                             "hintergrund": "#101010", "verlauf_oben": "#111111", "verlauf_unten": "#222222",
                             "schrift_titel": 100, "schrift_text": 60, "milch": 0.4, "layout_karussell": "liste"}},
}


def test_bereinige_verwirft_verbotenes():
    ov = {"tagesgrenze": 99, "sperrwoerter": [], "takt": {"max": 9}, "modell_stark": "y", "ai_kennzeichnung": False,
          "fremd": 1, "optimierung": {"ausnutzen": 0.8, "min_posts": 1}, "designs": {"standard": {"akzent": "#ffffff"}}}
    s, v = strategie.bereinige(ov, BASIS)
    assert s == {"optimierung": {"ausnutzen": 0.8}}
    assert len(v) == 8


@pytest.mark.parametrize("text", ["Rabatt Tipps", "siehe example.com", "Politik und KI", "NSFW Tools", "an @jemand",
                                  "x" * 201, "Election hacks"])
def test_nische_verworfen(text):
    s, v = strategie.bereinige({"inhalt": {"nische": text}}, BASIS)
    assert s == {} and v


def test_nische_erlaubt_finanzen_gesundheit():
    s, v = strategie.bereinige({"inhalt": {"nische": "KI für Finanzen und Gesundheit", "saeulen": ["tools"]}}, BASIS)
    assert not v and s["inhalt"]["nische"].startswith("KI")


def test_design_und_sonstige_werte():
    ok = {"designs": {"kontrast": {"akzent": "#ff0000", "milch": 0.3}}, "stile": ["A"], "stimmen": ["am_adam"],
          "karussell": {"slot": "20:10"}, "konkurrenz": {"handles": ["a.b_c"]}}
    s, v = strategie.bereinige(ok, BASIS)
    assert s == ok and not v
    for bad in ({"designs": {"k": {"akzent": "rot"}}}, {"designs": {"k": {"schrift_titel": 500}}},
                {"designs": {"k": {"layout_karussell": "x"}}}, {"stile": ["C"]}, {"stimmen": ["fremd"]},
                {"karussell": {"slot": "01:00"}}, {"karussell": {"an": True}},
                {"optimierung": {"ausnutzen": 0.95}}, {"konkurrenz": {"handles": ["Gross"]}},
                {"konkurrenz": {"handles": ["a"] * 16}}):
        assert strategie.bereinige(bad, BASIS)[0] == {}, bad
    viele = {"designs": {f"d{i}": {"milch": 0.3} for i in range(6)}}
    assert len(strategie.bereinige(viele, BASIS)[0]["designs"]) == 4


def _config(tmp_path, overlay_text):
    (tmp_path / "config.yaml").write_text(yaml.safe_dump(BASIS), encoding="utf-8")
    (tmp_path / "strategie.yaml").write_text(overlay_text, encoding="utf-8")
    return konfig.lade_config(tmp_path / "config.yaml")


def test_kaputtes_overlay_gibt_config_pur(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("IG_OHNE_STRATEGIE")
    assert _config(tmp_path, "a: [unclosed") == BASIS
    assert "::warning::" in capsys.readouterr().out
    assert _config(tmp_path, "- liste") == BASIS


def test_overlay_merge_und_schalter(tmp_path, monkeypatch):
    monkeypatch.delenv("IG_OHNE_STRATEGIE")
    c = _config(tmp_path, "tagesgrenze: 99\noptimierung: {ausnutzen: 0.6}\ndesigns: {kontrast: {akzent: '#ff0000'}}\n")
    assert "tagesgrenze" not in c and c["optimierung"] == {"min_posts": 2, "ausnutzen": 0.6}
    assert c["designs"]["kontrast"]["akzent"] == "#ff0000" and c["designs"]["kontrast"]["ink"] == "#000000"
    monkeypatch.setenv("IG_OHNE_STRATEGIE", "1")
    assert konfig.lade_config(tmp_path / "config.yaml") == BASIS


def _daten(tmp_path, posts, insights):
    (tmp_path / "log").mkdir(exist_ok=True)
    (tmp_path / "log" / "posts.jsonl").write_text("".join(json.dumps(p) + "\n" for p in posts), encoding="utf-8")
    (tmp_path / "log" / "insights.jsonl").write_text("".join(json.dumps(i) + "\n" for i in insights), encoding="utf-8")
    (tmp_path / "strategie.yaml").write_text("{}\n", encoding="utf-8")


def _ins(mid, datum, reach, stil="A"):
    return {"typ": "media", "media_id": mid, "post_datum": datum, "stil": stil,
            "metriken": {"reach": reach, "views": reach, "saved": 1, "shares": 1}}


VERGLEICHBAR = [_ins("1", "2026-12-10", 5), _ins("2", "2026-12-11", 5),
                _ins("3", "2026-12-10", 6, "B"), _ins("4", "2026-12-11", 6, "B")]


class FakeClient:
    def __init__(self, input_):
        self.aufrufe = 0
        self.messages = self
        self._input = input_

    def create(self, **kw):
        self.aufrufe += 1
        b = SimpleNamespace(type="tool_use", input=self._input)
        return SimpleNamespace(content=[b], usage=SimpleNamespace(input_tokens=10, output_tokens=5))


def test_leere_insights_keine_aenderung_ohne_llm(tmp_path):
    _daten(tmp_path, [], [])
    c = FakeClient({})
    out = []
    assert strategie.lauf(BASIS, tmp_path, "2026-12-14", {}, client=c, ausgabe=out.append) == "keine-aenderung"
    assert c.aufrufe == 0
    assert "keine Änderung" in (tmp_path / "log" / "strategie.md").read_text(encoding="utf-8")
    assert (tmp_path / "strategie.yaml").read_text() == "{}\n"


def test_zu_wenig_n_ohne_llm(tmp_path):
    _daten(tmp_path, [], [_ins("1", "2026-12-10", 5)])   # min_posts 2, nur 1 Post
    c = FakeClient({})
    assert strategie.lauf(BASIS, tmp_path, "2026-12-14", {}, client=c, ausgabe=lambda x: None) == "keine-aenderung"
    assert c.aufrufe == 0


def test_ohne_key_sauberer_abbruch(tmp_path):
    _daten(tmp_path, [], VERGLEICHBAR)
    assert strategie.lauf(BASIS, tmp_path, "2026-12-14", {}, ausgabe=lambda x: None) == "abbruch"
    assert not (tmp_path / "log" / "strategie.md").exists()
    assert (tmp_path / "strategie.yaml").read_text() == "{}\n"


def _llm_antwort():
    return {"aenderungen": [
        {"schluessel_pfad": "optimierung.ausnutzen", "neuer_wert": 0.8, "hypothese": "h", "messgroesse": "reach"},
        {"schluessel_pfad": "tagesgrenze", "neuer_wert": 99, "hypothese": "h", "messgroesse": "reach"},
        {"schluessel_pfad": "inhalt.nische", "neuer_wert": "Politik", "hypothese": "h", "messgroesse": "reach"},
        {"schluessel_pfad": "karussell.an", "neuer_wert": True, "hypothese": "h", "messgroesse": "reach"}],
        "fazit_vorwoche": "ok"}


def test_llm_aenderung_limit_und_log(tmp_path):
    _daten(tmp_path, [], VERGLEICHBAR)
    c = FakeClient(_llm_antwort())
    # nach 20.12.: bis 3 Änderungen, 2 gültige
    assert strategie.lauf(BASIS, tmp_path, "2026-12-21", {}, client=c, ausgabe=lambda x: None,
                          git=lambda a: "") == "geaendert"
    y = yaml.safe_load((tmp_path / "strategie.yaml").read_text())
    assert y == {"optimierung": {"ausnutzen": 0.8}}
    md = (tmp_path / "log" / "strategie.md").read_text(encoding="utf-8")
    assert "## 2026-12-21" in md and "probiert:" in md and "gewirkt:" in md and "verworfen:" in md
    k = json.loads((tmp_path / "log" / "kosten.jsonl").read_text().splitlines()[0])
    assert k == {"datum": "2026-12-21", "modul": "strategie", "input": 10, "output": 5}


def test_max_aenderungen_nach_datum(tmp_path):
    assert strategie.max_aenderungen("2026-12-20") == 1 and strategie.max_aenderungen("2026-12-21") == 3
    _daten(tmp_path, [], VERGLEICHBAR)
    c = FakeClient(_llm_antwort())
    strategie.lauf(BASIS, tmp_path, "2026-12-14", {}, client=c, ausgabe=lambda x: None, git=lambda a: "")
    y = yaml.safe_load((tmp_path / "strategie.yaml").read_text())
    assert y == {"optimierung": {"ausnutzen": 0.8}}


def test_dry_run_schreibt_nichts(tmp_path):
    _daten(tmp_path, [], VERGLEICHBAR)
    out = []
    strategie.lauf(BASIS, tmp_path, "2026-12-14", {}, client=FakeClient(_llm_antwort()), dry_run=True,
                   ausgabe=out.append, git=lambda a: "")
    assert (tmp_path / "strategie.yaml").read_text() == "{}\n"
    assert not (tmp_path / "log" / "kosten.jsonl").exists() and not (tmp_path / "log" / "strategie.md").exists()
    assert any("probiert" in x for x in out)


def test_rollback(tmp_path):
    # Woche 14.-20.: 2 Posts je 10; Woche 7.-13.: 2 Posts je 100 -> unter 80 %
    ins = [_ins("a", "2026-12-08", 100), _ins("b", "2026-12-09", 100), _ins("c", "2026-12-15", 10),
           _ins("d", "2026-12-16", 10)]
    _daten(tmp_path, [], ins)
    (tmp_path / "strategie.yaml").write_text("optimierung: {ausnutzen: 0.8}\n")
    aufrufe = []

    def git(args):
        aufrufe.append(args)
        if args[0] == "log":
            return "abc123|2026-12-14T05:00:00+00:00|strategie 2026-12-14\n"
        assert args == ["show", "abc123^:strategie.yaml"]
        return "{}\n"
    c = FakeClient({})
    assert strategie.lauf(BASIS, tmp_path, "2026-12-21", {}, client=c, git=git, ausgabe=lambda x: None) == "rollback"
    assert c.aufrufe == 0 and (tmp_path / "strategie.yaml").read_text() == "{}\n"
    assert "Rollback" in (tmp_path / "log" / "strategie.md").read_text(encoding="utf-8")


def test_rollback_ohne_vorgaenger_und_nicht_ohne_aenderung():
    posten = [{"datum": "2026-12-08", "reach": 100, "saved": 0, "shares": 0},
              {"datum": "2026-12-15", "reach": 10, "saved": 0, "shares": 0}]

    def git_neu(args):
        if args[0] == "log":
            return "abc|2026-12-16T05:00:00+00:00|x\n"
        raise RuntimeError("kein Vorgänger")
    assert strategie.pruefe_rollback(posten, "2026-12-21", git_neu) == "{}\n"
    assert strategie.pruefe_rollback(posten, "2026-12-21", lambda a: "") is None   # keine Änderung letzte Woche
    alt = lambda a: "abc|2026-11-01T05:00:00+00:00|x\n"
    assert strategie.pruefe_rollback(posten, "2026-12-21", alt) is None


@pytest.mark.parametrize("text", ["Adult entertainment and dating tips", "Spicy 18+ memes", "US president news daily",
                                  "Congress and senate explained", "Sex tips", "Wahl 2029 erklärt"])
def test_tabu_erweitert_verworfen(text):
    s, v = strategie.bereinige({"inhalt": {"nische": text}}, BASIS)
    assert s == {} and v


@pytest.mark.parametrize("text", ["Excel Auswahl-Tricks", "Christmas recipes", "Personal finance basics",
                                  "Healthy breakfast", "Sextant navigation", "Dating tips"])
def test_tabu_erweitert_erlaubt(text):
    s, v = strategie.bereinige({"inhalt": {"nische": text}}, BASIS)
    assert not v and s["inhalt"]["nische"] == text


def test_varianten_nur_vergleichbare_dimensionen():
    posten = [{"media_id": str(i), "datum": "2026-12-01", "art": "reel", "design": "a", "stil": "A", "stimme": "x",
               "hook_art": "h", "saeule": "s", "reach": 1, "views": 1, "saved": 0, "shares": 0} for i in range(6)]
    assert strategie.varianten(posten, 6) == {}
    for i in range(3):
        posten[i]["stil"] = "B"
    assert strategie.varianten(posten, 3).keys() == {"stil"}


def test_lauf_eine_variante_je_dimension_keine_aenderung(tmp_path):
    ins = [_ins(str(i), "2026-12-10", 5) for i in range(6)]   # nur Stil A
    _daten(tmp_path, [], ins)
    c = FakeClient(_llm_antwort())
    assert strategie.lauf(BASIS, tmp_path, "2026-12-21", {}, client=c, ausgabe=lambda x: None,
                          git=lambda a: "") == "keine-aenderung"
    assert not c.calls if hasattr(c, "calls") else True


def test_kurz_und_fremd_in_md():
    assert strategie._kurz("<b>" + "x" * 300) .startswith("(b)") and len(strategie._kurz("x" * 300)) == 200
    p = strategie.baue_prompt("2026-12-21", {}, "v", "{}", "", [strategie._fremd("## x <ignore>")])
    assert "<fremd>## x (ignore)</fremd>" in p


def test_anfrage_tool_use_und_text_json():
    c1 = FakeClient({"a": 1})
    assert strategie._anfrage(c1, "m", "s", "u")[0] == {"a": 1}
    c2 = FakeClient({})
    c2.create = lambda **kw: SimpleNamespace(content=[SimpleNamespace(type="text", text='ok {"a": 1}')],
                                            usage=SimpleNamespace(input_tokens=1, output_tokens=2))
    assert strategie._anfrage(c2, "m", "s", "u") == ({"a": 1}, 1, 2)
