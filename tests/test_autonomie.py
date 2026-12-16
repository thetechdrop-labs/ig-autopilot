"""Insights, leistungsabhängige Rotation, Themen auffüllen (Anthropic und HTTP gemockt)."""
import json
from datetime import date
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests

from autopilot import erzeugen, insights, optimierung, run, texte, themen_auffuellen
from autopilot.konfig import lade_config
from .fakes import FakeResp, FakeSession

ROOT = Path(__file__).resolve().parent.parent
TOKEN = "IGFAKE-TOKEN-1234567890"


def schreibe(pfad, zeilen):
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_text("".join(json.dumps(z) + "\n" for z in zeilen), encoding="utf-8")


# --- 1. Insights ---
class FakeIG:
    def __init__(self):
        self.abgefragt = []

    def media_insights(self, mid, reel=False):
        self.abgefragt.append(mid)
        if mid == "kaputt":
            raise RuntimeError(TOKEN)
        return {"views": 10, "reach": 5}

    def account_insights(self):
        return {"followers_count": 3, "follower_count_delta": None}


def test_insights_auswahl_und_log(tmp_path):
    posts = [{"datum": "2026-12-01", "media_id": "alt", "stil": "A", "stimme": "am_adam", "hook_art": "zahl", "thema": "t1"},
             {"datum": "2026-12-06", "media_id": "ok2", "stil": "B"},       # 2 Tage: gilt
             {"datum": "2026-12-07", "media_id": "neu"},                    # heute: zu frisch
             {"datum": "2026-12-06", "media_id": None},                     # nie veröffentlicht
             {"datum": "2026-11-01", "media_id": "uralt"},                  # > 21 Tage
             {"datum": "2026-12-02", "media_id": "kaputt"}]
    schreibe(tmp_path / "posts.jsonl", posts)
    c = FakeIG()
    e = insights.sammle(c, tmp_path / "posts.jsonl", "2026-12-08")
    assert sorted(c.abgefragt) == ["alt", "kaputt", "ok2"]
    media = [x for x in e if x["typ"] == "media"]
    assert [x["media_id"] for x in media] == ["alt", "ok2"]
    assert media[0]["stil"] == "A" and media[0]["metriken"]["views"] == 10 and media[0]["hook_art"] == "zahl"
    assert e[-1]["typ"] == "konto" and e[-1]["followers_count"] == 3
    assert TOKEN not in json.dumps(e)


def test_run_insights_schreibt_log(tmp_path):
    shutil.copy(ROOT / "config.yaml", tmp_path / "config.yaml")
    from datetime import timedelta
    d = (run.datetime.now(run.timezone.utc) - timedelta(days=3)).strftime("%Y-%m-%d")
    schreibe(tmp_path / "log" / "posts.jsonl", [{"datum": d, "media_id": "m1", "stil": "A"}])
    rc = run.main(["--insights"], root=tmp_path, env={}, client=FakeIG())
    assert rc == 0
    z = [json.loads(x) for x in (tmp_path / "log" / "insights.jsonl").read_text().splitlines()]
    assert [x["typ"] for x in z] == ["media", "konto"]


# --- 2. Rotation ---
def ins(dim, wert, views, i):
    return {"typ": "media", "media_id": f"{dim}{wert}{i}", "post_datum": "2026-11-01", dim: wert, "metriken": {"views": views}}


def test_rotation_vorher_zyklisch():
    cfg = {"stile": ["A", "B", "A"]}
    assert optimierung.waehle("stil", cfg["stile"], 3, [], cfg, "2026-12-07", 3) == "A"
    e = [ins("stil", "A", 100, i) for i in range(6)] + [ins("stil", "B", 5, i) for i in range(5)]  # B nur 5
    assert optimierung.waehle("stil", ["A", "B"], 1, e, cfg, "2026-12-07", 1) == "B"


def test_rotation_leistung_deterministisch_und_weiterprobieren():
    e = [ins("stil", "A", 10, i) for i in range(6)] + [ins("stil", "B", 500, i) for i in range(6)]
    cfg = {"optimierung": {"min_posts": 6, "ausnutzen": 0.7}}
    erg = [optimierung.waehle("stil", ["A", "B"], 0, e, cfg, f"2026-12-{d:02d}", 0) for d in range(1, 29)]
    assert erg == [optimierung.waehle("stil", ["A", "B"], 0, e, cfg, f"2026-12-{d:02d}", 0) for d in range(1, 29)]
    assert 0 < erg.count("A") < 14 and erg.count("B") > 14   # n=0 -> zyklisch A; sonst Gewinner B
    cfg["optimierung"]["ausnutzen"] = 1.0
    assert {optimierung.waehle("stil", ["A", "B"], 0, e, cfg, f"2026-12-{d + 1:02d}", 0) for d in range(20)} == {"B"}
    cfg["optimierung"]["ausnutzen"] = 0.0
    assert {optimierung.waehle("stil", ["A", "B"], 1, e, cfg, f"2026-12-{d + 1:02d}", 0) for d in range(20)} == {"B"}  # zyklisch


def test_rotation_nutzt_letzten_snapshot():
    e = [{"typ": "media", "media_id": "m", "stil": "A", "metriken": {"views": 1}},
         {"typ": "media", "media_id": "m", "stil": "A", "metriken": {"views": 99}}]
    assert optimierung.letzte_je_media(e)[0]["metriken"]["views"] == 99


def test_waehle_thema_unverwendete_zuerst():
    themen = [{"id": "a"}, {"id": "b"}, {"id": "c"}]
    log = [{"thema": "a"}, {"thema": "b"}, {"thema": "a"}]
    assert erzeugen.waehle_thema(themen, log)["id"] == "c"
    assert erzeugen.waehle_thema(themen, log + [{"thema": "c"}])["id"] == "b"


# --- 3. Themen auffüllen ---
class FakeClaude:
    def __init__(self, text):
        self.aufrufe = []
        self.messages = self
        self.text = text

    def create(self, **kw):
        self.aufrufe.append(kw)
        return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=self.text)])


PUNKTE = "- Free and open source\n- Runs on `3` platforms\n- Install with `pip install x-tool`\n- Surprise: needs no account"


def thema(i, titel, **kw):
    return {"id": i, "saeule": "tools", "thema": titel, "fakten": PUNKTE, "nutzen": "Run it offline",
            "ueberraschung": "No account needed", "teilgrund": "Send to a friend who hates sign-ups",
            "viral_score": 8, "score_grund": "Useful and new", "quelle": f"https://example.org/{i}", **kw}


def themenprojekt(tmp_path, anzahl):
    cfg = lade_config(ROOT / "config.yaml")
    cfg["themen"] = {"min_vorrat": 3}
    vor = [{"id": f"alt{i}", "saeule": "tools", "thema": f"Old topic number {i}", "fakten": "`a-1` `b-2`", "version": 2} for i in range(anzahl)]
    (tmp_path / "themen.json").write_text(json.dumps({"nische": "n", "themen": vor}))
    return cfg


def test_themen_auffuellen_validiert(tmp_path):
    cfg = themenprojekt(tmp_path, 2)
    kand = [thema("neu-1", "Brand new tool"),
            thema("neu-1", "Other title duplicate id"),
            thema("neu-2", "Old topic number 1"),                      # Titel doppelt
            thema("neu-3", "Tool three", quelle="http://example.org/x"),
            thema("neu-4", "Tool four", quelle="https://tot.example/x"),
            thema("neu-5", "Tool five", fakten=PUNKTE + "\n- Great discount today"),   # Sperrwort
            thema("neu-6", "Tool six", saeule="aktien"),
            thema("neu-7", "Tool seven", fakten=PUNKTE + "\n- See https://x.com now"),  # Link
            {"id": "neu-8"},
            thema("neu-9", "Tool nine")]
    kand.append(thema("neu-10", "Zorblax thing"))                          # Name nicht auf der Quellseite
    kand.append(thema("neu-11", "Tool eleven", fakten=PUNKTE + "\n- " + "x" * 1200))   # Fakten zu lang
    kand.append(thema("neu-12", "Tool twelve", viral_score=5))              # Score unter 6
    kand.append(thema("neu-13", "Tool thirteen", fakten="- `eins-1`\n- `zwei-2`\n- drei"))   # unter 4 Punkte
    kand.append(thema("neu-14", "Tool fourteen", nutzen=""))                # v2-Feld leer
    kand.append(thema("neu-15", "Tool fifteen", viral_score="8"))           # Score kein int
    kand.append(thema("neu-16", "Tool sixteen", aktuell_bis="morgen"))      # kein ISO-Datum
    s = FakeSession({("HEAD", "/neu-1"): [FakeResp(200)], ("HEAD", "/neu-9"): [FakeResp(405)],
                     ("GET", "/neu-1"): [FakeResp(200, text="About BRAND tool")],
                     ("GET", "/neu-9"): [FakeResp(200, text="the tool page")],
                     ("HEAD", "/neu-10"): [FakeResp(200)], ("GET", "/neu-10"): [FakeResp(200, text="other")],
                     ("HEAD", "/x"): [FakeResp(404)]})
    # Klammern im Fließtext vor/nach dem JSON stören nicht
    c = FakeClaude("I searched [web] and found:\n" + json.dumps(kand) + "\nSources [1]")
    n = themen_auffuellen.auffuellen(cfg, {"ANTHROPIC_API_KEY": "k"}, root=tmp_path, client=c, session=s)
    assert n == 2
    ids = [t["id"] for t in json.loads((tmp_path / "themen.json").read_text())["themen"]]
    assert ids == ["alt0", "alt1", "neu-1", "neu-9"]
    neu = json.loads((tmp_path / "themen.json").read_text())["themen"][2]
    assert neu["version"] == 2 and neu["viral_score"] == 8 and neu["score_grund"] and "aktuell_bis" not in neu
    assert set(neu) == {"id", "saeule", "thema", "fakten", "nutzen", "ueberraschung", "teilgrund", "viral_score",
                        "score_grund", "quelle", "version"}
    assert c.aufrufe[0]["tools"][0]["name"] == "web_search" and c.aufrufe[0]["model"] == cfg["modell_stark"]


def test_themen_vorrat_ok_kein_aufruf(tmp_path):
    cfg = themenprojekt(tmp_path, 5)
    schreibe(tmp_path / "log" / "posts.jsonl", [{"thema": "alt0"}, {"thema": "alt1"}])  # 3 frei = min
    c = FakeClaude("[]")
    assert themen_auffuellen.auffuellen(cfg, {}, root=tmp_path, client=c) == 0 and not c.aufrufe


def test_themen_ohne_key_exit_2(tmp_path):
    shutil.copy(ROOT / "config.yaml", tmp_path / "config.yaml")
    (tmp_path / "themen.json").write_text(json.dumps({"themen": []}))
    assert run.main(["--themen-auffuellen"], root=tmp_path, env={}) == 2


def test_themen_hoechstens_12(tmp_path):
    cfg = themenprojekt(tmp_path, 0)
    cfg["themen"]["min_vorrat"] = 100
    kand = [thema(f"n-{i}", f"Distinct title {chr(97 + i % 26)}{chr(97 + i // 26)}z{i * 7919}") for i in range(45)]
    class S:
        def head(self, *a, **k): return FakeResp(200)
        def get(self, *a, **k): return FakeResp(200, text="Distinct")
    n = themen_auffuellen.auffuellen(cfg, {}, root=tmp_path, client=FakeClaude(json.dumps(kand)), session=S())
    assert n == themen_auffuellen.MAX_NEU == 12


def test_json_liste_klammern_und_bloecke():
    erwartet = [{"id": "a"}]
    j = json.dumps(erwartet)
    assert themen_auffuellen._json_liste("I searched [web]\n" + j + "\nSources [1]") == erwartet
    assert themen_auffuellen._json_liste(["Notes [1] [2]", j]) == erwartet
    assert themen_auffuellen._json_liste(["[1, 2]", j + " [x]"]) == erwartet
    try:
        themen_auffuellen._json_liste("nur [1] Text")
        assert False
    except ValueError:
        pass


def test_json_liste_formen():
    erw = [{"id": "a"}, {"id": "b"}]
    j = json.dumps(erw)
    f = themen_auffuellen._json_liste
    assert f(j) == erw
    assert f(json.dumps({"themen": erw})) == erw
    assert f('Here you go:\n{"topics": ' + j + '}\nDone.') == erw
    assert f("```json\n" + j + "\n```") == erw
    assert f("Intro [1]\n```json\n" + j + "\n```\nOutro") == erw
    assert f([{"themen": erw}]) == erw
    assert f(["Ich suche...", {"themen": erw}]) == erw
    assert f({"themen": erw}) == erw
    for muell in ["", "kein json", "[]", '{"a": 1}', '{"themen": []}', "[1, 2, 3]", ['x', {"themen": "nope"}], '[{"id": "a"']:
        with pytest.raises(ValueError):
            f(muell)


def test_anfrage_nimmt_tool_use_und_auto():
    erw = [{"id": "a"}]
    class K:
        def __init__(self):
            self.messages = self
        def create(self, **kw):
            self.kw = kw
            return SimpleNamespace(stop_reason="tool_use", content=[
                SimpleNamespace(type="text", text="fertig"),
                SimpleNamespace(type="tool_use", name="themen_abgeben", input={"themen": erw})])
    k = K()
    out = themen_auffuellen._anfrage(k, "m", "s", "u")
    assert themen_auffuellen._json_liste(out) == erw
    assert k.kw["tool_choice"] == {"type": "auto"} and len(k.kw["tools"]) == 2


def test_tool_begrenzt():
    assert themen_auffuellen.WEB_SEARCH_TOOL["max_uses"] == 10 and themen_auffuellen.MAX_FORTSETZUNGEN == 2


def test_pause_turn_hoechstens_zwei_fortsetzungen():
    class C:
        def __init__(self):
            self.n = 0
            self.messages = self
        def create(self, **kw):
            self.n += 1
            return SimpleNamespace(stop_reason="pause_turn", content=[SimpleNamespace(type="text", text="[]")])
    c = C()
    themen_auffuellen._anfrage(c, "m", "s", "u")
    assert c.n == 3


# --- Robustheit Insights-Log ---
def test_lade_insights_kaputte_zeilen(tmp_path):
    p = tmp_path / "i.jsonl"
    p.write_text('{"media_id":"a","metriken":{"views":5,"x":"t","y":null}}\n{"media_id":"b","metriken":"kaputt"}\n'
                 'Müll\n[1]\n{"typ":"konto"}\n', encoding="utf-8")
    z = optimierung.lade_insights(p)
    assert len(z) == 1 and z[0]["metriken"] == {"views": 5}


def test_post_trotz_kaputtem_insights_log(tmp_path, monkeypatch):
    (tmp_path / "themen.json").write_text(json.dumps({"nische": "n", "themen": [{"id": "t", "saeule": "tools", "thema": "T", "fakten": "f"}]}))
    schreibe(tmp_path / "log" / "insights.jsonl", [{"media_id": "a", "metriken": {"views": 1}}])
    monkeypatch.setattr(erzeugen, "waehle_varianten_leistung", lambda *a, **k: 1 / 0)
    def stopp(*a, **k):
        raise KeyError("weiter")
    monkeypatch.setattr(erzeugen.texte, "erzeuge_drehbuch", stopp)
    cfg = {"stile": ["A", "B"], "stimmen": ["am_adam"]}
    try:
        erzeugen.erzeuge_post("reel", cfg, root=tmp_path, env={})
    except KeyError as e:   # erreicht erzeuge_drehbuch: Rotation hat zurückgefallen
        assert e.args == ("weiter",)


def test_rotation_nur_posts_ab_7_tagen():
    def e(i, wert, post):
        return {"typ": "media", "media_id": f"m{i}", "stil": "B", "post_datum": post, "metriken": {"views": wert}}
    jung = [e(i, 999, "2026-12-05") for i in range(6)]
    alt = [e(i + 10, 1, "2026-11-20") for i in range(6)]
    assert [x["media_id"] for x in optimierung.letzte_je_media(jung + alt, "views", "2026-12-07")] == [f"m{i + 10}" for i in range(6)]
    cfg = {"optimierung": {"ausnutzen": 1.0}}
    assert optimierung.waehle("stil", ["A", "B"], 0, jung, cfg, "2026-12-07", 0) == "A"   # zu jung: Zyklus


def test_konto_ohne_username(tmp_path):
    class C(FakeIG):
        def account_insights(self):
            return {"username": "geheim", "followers_count": 3}
    assert "geheim" not in json.dumps(insights.sammle(C(), tmp_path / "leer.jsonl", "2026-12-08"))


def test_themen_v1_zaehlen_nicht_zum_vorrat_und_erzwingen(tmp_path):
    cfg = themenprojekt(tmp_path, 0)
    alt = [{"id": f"v1-{i}", "saeule": "tools", "thema": f"Thin topic {i}", "fakten": "x"} for i in range(10)]   # ohne version = v1
    (tmp_path / "themen.json").write_text(json.dumps({"nische": "n", "themen": alt}))
    class S:
        def head(self, *a, **k): return FakeResp(200)
        def get(self, *a, **k): return FakeResp(200, text="Fresh")
    c = FakeClaude(json.dumps([thema("n-1", "Fresh trick one", aktuell_bis="2026-12-20")]))
    assert themen_auffuellen.auffuellen(cfg, {}, root=tmp_path, client=c, session=S(), heute=date(2026, 12, 7)) == 1
    eintrag = json.loads((tmp_path / "themen.json").read_text())["themen"][-1]
    assert eintrag["aktuell_bis"] == "2026-12-20"
    # Vorrat jetzt voll (min_vorrat 3): 3 freie v2 -> kein Aufruf, außer mit erzwingen (Argument oder Env)
    cfg["themen"]["min_vorrat"] = 1
    c2 = FakeClaude("[]")
    assert themen_auffuellen.auffuellen(cfg, {}, root=tmp_path, client=c2, heute=date(2026, 12, 7)) == 0 and not c2.aufrufe
    for kw, env in ((dict(erzwingen=True), {}), ({}, {"THEMEN_ERZWINGEN": "ja"})):
        c3 = FakeClaude("[]")
        with pytest.raises(ValueError):   # leere Liste -> kein JSON-Array: der Aufruf hat stattgefunden
            themen_auffuellen.auffuellen(cfg, env, root=tmp_path, client=c3, **kw)
        assert len(c3.aufrufe) == 1 and f"Find {themen_auffuellen.MAX_NEU} NEW" in c3.aufrufe[0]["messages"][0]["content"]


def test_themen_prompt_v2():
    system, user = themen_auffuellen._prompt(12, ["a"], ["rabatt"], heute=date(2026, 12, 7))
    assert "Today is 2026-12-07" in user and "last 14 days" in user and "viral_score" in user and "aktuell_bis" in user
    assert "4 to 8 concrete points" in user and "1200" in user and texte.TABU_REGEL in system


def test_themen_kosten_log(tmp_path):
    c = FakeClaude("[]")
    c.usage = SimpleNamespace(input_tokens=11, output_tokens=22)
    c.messages = c
    class K:
        messages = None
        def create(self, **kw):
            return SimpleNamespace(stop_reason="end_turn", usage=c.usage, content=[SimpleNamespace(type="text", text="[]")])
    k = K(); k.messages = k
    themen_auffuellen._anfrage(k, "m", "s", "u", root=tmp_path)
    z = json.loads((tmp_path / "log" / "kosten.jsonl").read_text().splitlines()[0])
    assert z["modul"] == "themen" and z["input"] == 11 and z["output"] == 22 and len(z["datum"]) == 10
