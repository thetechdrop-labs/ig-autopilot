"""Viral-Umbau 11.12. (P2): Stichtag für saeule/hook_formel, feste Reel-Werte, Säulen karriere/humor, Szenen-Validator."""
from datetime import date
from pathlib import Path

from autopilot import optimierung, strategie, texte, themen_auffuellen
from autopilot.konfig import lade_config

CFG = {"optimierung": {"min_posts": 2, "ausnutzen": 1.0, "kennzahl": "views"}, "stichtag_viral": "2026-12-12"}


def _ins(i, art, datum, **dim):
    return {"typ": "media", "media_id": f"m{i}", "art": art, "post_datum": datum, "metriken": {"views": 100}, **dim}


def test_config_viral_werte():
    c = lade_config()
    assert str(c["stichtag_viral"]) == "2026-12-12" and c["tempos"] == ["fix"] and c["design_reel"] == "glow"
    slugs = texte.saeulen_slugs(c["inhalt"]["saeulen"])
    assert slugs == ["tools", "claude", "prompt", "karriere", "humor", "coding"]
    assert "0,36" not in (Path(__file__).resolve().parent.parent / "config.yaml").read_text(encoding="utf-8")
    assert optimierung.stichtag_viral(c) == "2026-12-12" and optimierung.stichtag_viral({}) is None
    assert optimierung.stichtag_viral({"stichtag_viral": "quatsch"}) is None
    assert optimierung.stichtag_viral({"stichtag_viral": date(2026, 12, 12)}) == "2026-12-12"


def test_waehle_saeule_nur_ab_stichtag():
    alt = [_ins(i, "reel", "2026-12-01", saeule="tools") for i in range(2)] + [_ins(9, "reel", "2026-12-01", saeule="humor")]
    neu = [_ins(10 + i, "reel", "2026-12-12", saeule="humor") for i in range(2)]
    args = ("saeule", ["tools", "humor"], 0, alt + neu, CFG, "2026-12-30", "x", "reel")
    assert optimierung.waehle(*args) == "tools"   # humor hat ab Stichtag 2 Posts, tools 0: zu wenig Daten, Zyklus
    ohne = {k: v for k, v in CFG.items() if k != "stichtag_viral"}
    ins = [_ins(i, "reel", "2026-12-01", saeule="tools") for i in range(2)] + [_ins(5 + i, "reel", "2026-12-01", saeule="humor") for i in range(2)]
    ins2 = [dict(e, metriken={"views": 500}) if e["saeule"] == "humor" else e for e in ins]
    assert optimierung.waehle("saeule", ["tools", "humor"], 0, ins2, ohne, "2026-12-30", "x", "reel") == "humor"
    assert optimierung.waehle("saeule", ["tools", "humor"], 0, ins2, CFG, "2026-12-30", "x", "reel") == "tools"   # alles vor Stichtag: Zyklus


def test_waehle_reel_design_tempo_nie_leistungsabhaengig_karussell_schon():
    ins = [_ins(i, "reel", "2026-12-01", design=d, tempo=t, metriken={"views": v}) for i, (d, t, v) in
           enumerate([("standard", "normal", 1), ("standard", "normal", 1), ("glow", "fix", 900), ("glow", "fix", 900)])]
    assert optimierung.waehle("design", ["standard", "glow"], 0, ins, CFG, "2026-12-30", "x", "reel") == "standard"
    assert optimierung.waehle("tempo", ["normal", "fix"], 0, ins, CFG, "2026-12-30", "x", "reel") == "normal"
    kar = [dict(e, art="karussell") for e in ins]
    assert optimierung.waehle("design", ["standard", "glow"], 0, kar, CFG, "2026-12-30", "x", "karussell") == "glow"


def test_lade_posten_stichtag_und_reel_fest():
    posts = []
    ins = [{"typ": "media", "media_id": "a", "post_datum": "2026-12-05", "art": "reel", "saeule": "tools", "hook_formel": "stop_mistake",
            "design": "standard", "tempo": "normal", "metriken": {"reach": 5}},
           {"typ": "media", "media_id": "b", "post_datum": "2026-12-13", "art": "reel", "saeule": "humor", "hook_formel": "kontrast",
            "design": "glow", "tempo": "fix", "metriken": {"reach": 5}},
           {"typ": "media", "media_id": "c", "post_datum": "2026-12-05", "art": "karussell", "design": "kontrast", "saeule": "claude",
            "metriken": {"reach": 5}}]
    p = {z["media_id"]: z for z in strategie.lade_posten(Path("/nonexistent"), posts=posts, insights=ins, stichtag="2026-12-12")}
    assert p["a"]["saeule"] is None and p["a"]["hook_formel"] is None and p["a"]["design"] is None and p["a"]["tempo"] is None
    assert p["b"]["saeule"] == "humor" and p["b"]["hook_formel"] == "kontrast" and p["b"]["design"] is None
    assert p["c"]["design"] == "kontrast" and p["c"]["saeule"] is None   # Karussell-Design bleibt, saeule vor Stichtag nicht
    p2 = {z["media_id"]: z for z in strategie.lade_posten(Path("/nonexistent"), posts=posts, insights=ins)}
    assert p2["a"]["saeule"] == "tools" and p2["a"]["design"] is None


def test_themen_prompt_und_pruefung_karriere_humor():
    cfg = lade_config()
    s, u = themen_auffuellen._prompt(5, [], [], inhalt=texte.inhalt(cfg), heute=date(2026, 12, 11))
    assert "tools|claude|prompt|karriere|humor" in u
    assert "never an income promise" in u and "never demeaning" in u and "Mention Claude only when the topic needs it" in u
    assert {"karriere", "humor"} <= set(themen_auffuellen.SAEULEN)


def test_validator_szenen_5_bis_12_und_mindestwoerter():
    d = texte.beispiel_drehbuch("B")
    assert not [x for x in texte.pruefe_drehbuch(d, "B") if "szenen" in x or "unter" in x]
    d4 = dict(d, szenen=d["szenen"][:4])
    assert any("5 bis 12" in x for x in texte.pruefe_drehbuch(d4, "B"))
    d15 = dict(d, szenen=(d["szenen"] * 2)[:13])
    assert any("5 bis 12" in x for x in texte.pruefe_drehbuch(d15, "B"))
    d1 = dict(d, szenen=[dict(s) for s in d["szenen"]])
    d1["szenen"][0]["sprechertext"] = "Too short."
    assert any("unter 4 Wörter" in x for x in texte.pruefe_drehbuch(d1, "B"))
    d1["szenen"][0]["sprechertext"] = " ".join(["w"] * 17)
    assert any("über 16 Wörter" in x for x in texte.pruefe_drehbuch(d1, "B"))


def test_prompt_8_bis_10_szenen_6_bis_12_woerter():
    _, u = texte._prompt("B", {"id": "x", "thema": "T", "fakten": "f"}, "n", 5)
    assert "8 to 10 objects" in u and "6-12 words" in u and "90-105" in u
    assert texte.grenzen("kurz") == (80, 110) and (texte.MIN_SZENEN, texte.MAX_SZENEN) == (5, 12)
