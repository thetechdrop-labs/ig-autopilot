"""Modus trend der Themen-Auffüllung: Attrappen statt API."""
import json
from datetime import date
from types import SimpleNamespace as NS

import pytest

from autopilot import themen_auffuellen as ta
from tests.fakes import FakeResp, FakeSession

HEUTE = date(2026, 12, 21)
CONFIG = {"inhalt": {"saeulen": ["tools (x)", "claude (x)", "coding (Tech und Coding mit KI)"]}}


def thema(i, saeule="coding", datum="2026-12-20", **kw):
    t = {"id": f"trend-{i}", "saeule": saeule, "thema": f"Eigenes Werkzeug Nummer {i} startet", "quelle_datum": datum,
         "fakten": "- Version `1.2.3` erscheint\n- Befehl `tool run` neu\n- Datei `CONFIG.md` wird gelesen\n- Preis `0` Euro",
         "nutzen": "n", "ueberraschung": "u", "teilgrund": "t", "viral_score": 8, "score_grund": "g",
         "format_eignung": ["C1", "R2"], "quelle": f"https://example.org/{i}"}
    t.update(kw)
    return t


class Client:
    def __init__(self, antworten):
        self.antworten = list(antworten)
        self.aufrufe = []
        self.messages = self

    def create(self, **kw):
        self.aufrufe.append(kw)
        return self.antworten.pop(0)


def antwort(themen, stop="end_turn", ein=1000, aus=500, suchen=2):
    block = NS(type="tool_use", name="themen_abgeben", input={"themen": themen})
    usage = NS(input_tokens=ein, output_tokens=aus, server_tool_use=NS(web_search_requests=suchen))
    return NS(content=[block], stop_reason=stop, usage=usage)


@pytest.fixture
def root(tmp_path):
    (tmp_path / "themen.json").write_text(json.dumps({"nische": "n", "themen": []}), encoding="utf-8")
    return tmp_path


def seite():
    return FakeSession({("HEAD", ""): [FakeResp(200)], ("GET", ""): [FakeResp(200, text="Eigenes Werkzeug tool")]})


def lauf(root, client, **kw):
    return ta.auffuellen(CONFIG, {"THEMEN_MODUS": "trend", "ANTHROPIC_API_KEY": "x"}, root=root, client=client,
                         session=seite(), heute=HEUTE, **kw)


def gespeichert(root):
    return json.loads((root / "themen.json").read_text(encoding="utf-8"))["themen"]


def test_nur_frische_themen_mit_aktuell_bis_und_saeule(root):
    c = Client([antwort([thema(1), thema(2, saeule="tools", datum="2026-12-19"), thema(3, datum="2026-12-10"),
                         thema(4, saeule="unbekannt"), thema(5, datum="")])])
    assert lauf(root, c) == 2
    th = gespeichert(root)
    assert [t["id"] for t in th] == ["trend-1", "trend-2"]
    assert all(t["aktuell_bis"] == "2026-12-23" and t["saeule"] in ("tools", "claude", "coding") for t in th)
    assert all("quelle_datum" not in t for t in th)
    kw = c.aufrufe[0]
    assert kw["tools"][0]["max_uses"] == 5 and kw["max_tokens"] == ta.TREND_MAX_TOKENS


def test_hoechstens_vier_themen(root):
    assert lauf(root, Client([antwort([thema(i) for i in range(1, 8)])])) == 4


def test_nichts_frisch_exit_ohne_absturz(root, caplog):
    caplog.set_level("INFO")
    assert lauf(root, Client([antwort([thema(1, datum="2026-12-01")])])) == 0
    assert gespeichert(root) == []
    assert "keine frischen Themen" in caplog.text


def test_leere_antwort_kein_absturz(root):
    c = Client([NS(content=[], stop_reason="end_turn", usage=NS(input_tokens=1, output_tokens=1))])
    assert lauf(root, c) == 0


def test_kostendeckel_bricht_ab_gute_themen_bleiben(root):
    teuer = antwort([thema(1), thema(2)], stop="pause_turn", ein=400_000, aus=10_000)   # ca. 0,92 USD, Deckel 0,5
    c = Client([teuer, antwort([thema(2)])])
    config = {**CONFIG, "themen": {"trend_kostendeckel_usd": 0.5}}
    n = ta.auffuellen(config, {"THEMEN_MODUS": "trend", "ANTHROPIC_API_KEY": "x"}, root=root, client=c, session=seite(), heute=HEUTE)
    assert len(c.aufrufe) == 1   # kein zweiter Aufruf nach Überschreitung
    assert n == 1 and [t["id"] for t in gespeichert(root)] == ["trend-1"]   # das letzte (evtl. halbe) Element entfällt


def test_kostenberechnung():
    assert ta.antwort_usd(antwort([], ein=1_000_000, aus=100_000, suchen=3)) == pytest.approx(2.0 + 1.0 + 0.03)


def test_modus_normal_nutzt_alten_pfad(root, monkeypatch):
    (root / "log").mkdir()
    gesehen = {}
    def fake(client, modell, system, user, root=None, **kw):
        gesehen.update(kw)
        return [json.dumps([])]
    monkeypatch.setattr(ta, "_anfrage", fake)
    monkeypatch.setattr(ta.trends_modul, "sammle", lambda *a, **k: [])
    with pytest.raises(ValueError):
        ta.auffuellen(CONFIG, {"THEMEN_MODUS": "normal"}, root=root, client=object(), heute=HEUTE)
    assert gesehen == {}   # keine Trend-Parameter im normalen Lauf


def test_kategorie_coding():
    from autopilot import texte
    assert texte.KATEGORIE["coding"]
