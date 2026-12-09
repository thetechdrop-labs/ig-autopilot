"""Watch-Time-Anteil als Lernsignal für Reels (09.12.)."""
from pathlib import Path

import yaml

from autopilot import insights, optimierung, strategie

ROOT = Path(__file__).resolve().parent.parent


def test_kennzahlen_watch_anteil():
    k = insights.kennzahlen({"reach": 50, "ig_reels_avg_watch_time": 3000}, 30.0)
    assert k["watch_anteil"] == 0.1 and k["watch_time"] == 3000
    assert insights.kennzahlen({"reach": 50, "ig_reels_avg_watch_time": 3000})["watch_anteil"] is None
    assert insights.kennzahlen({"reach": 50}, 30.0)["watch_anteil"] is None
    assert insights.kennzahlen({"ig_reels_avg_watch_time": 3000}, 0)["watch_anteil"] is None


class _Client:
    def media_insights(self, mid, reel=False):
        return {"reach": 50, "ig_reels_avg_watch_time": 3000}

    def account_insights(self):
        return {}


def test_sammle_uebernimmt_dauer(tmp_path):
    p = tmp_path / "posts.jsonl"
    p.write_text('{"media_id": "m1", "datum": "2026-12-01", "art": "reel", "dauer": 30.0}\n', encoding="utf-8")
    e = insights.sammle(_Client(), p, "2026-12-09")[0]
    assert e["dauer"] == 30.0 and e["kennzahlen"]["watch_anteil"] == 0.1


def _e(mid, stil, anteil, art="reel"):
    return {"typ": "media", "media_id": mid, "post_datum": "2026-11-01", "art": art, "stil": stil,
            "metriken": {"views": 100 if stil == "A" else 10}, "kennzahlen": {"watch_anteil": anteil}}


def test_kennzahl_wert_und_letzte_je_media():
    e = _e("m1", "A", 0.2)
    assert optimierung.kennzahl_wert(e, "views") == 100
    assert optimierung.kennzahl_wert(e, "watch_anteil") == 0.2
    assert optimierung.kennzahl_wert(e, "fehlt") is None
    assert optimierung.letzte_je_media([e, _e("m2", "A", None)], "watch_anteil") == [e]


def test_waehle_reel_nutzt_kennzahl_reel():
    # views sprechen für A, watch_anteil für B
    ein = [_e(f"a{i}", "A", 0.1) for i in range(2)] + [_e(f"b{i}", "B", 0.5) for i in range(2)]
    cfg = {"optimierung": {"min_posts": 2, "ausnutzen": 1.0, "kennzahl": "views", "kennzahl_reel": "watch_anteil"}}
    assert optimierung.waehle("stil", ["A", "B"], 0, ein, cfg, "2026-12-09", 0, "reel") == "B"
    # Karussell: eigene Einträge, kennzahl views
    kar = [dict(e, art="karussell") for e in ein]
    assert optimierung.waehle("stil", ["A", "B"], 1, kar, cfg, "2026-12-09", 0, "karussell") == "A"
    # Rückfall ohne kennzahl_reel
    cfg["optimierung"].pop("kennzahl_reel")
    assert optimierung.waehle("stil", ["A", "B"], 1, ein, cfg, "2026-12-09", 0, "reel") == "A"


def test_strategie_kennzahl_und_config():
    assert "watch_anteil" in strategie.KENNZAHLEN
    assert strategie._metrik(_e("m", "A", 0.3), "watch_anteil") == 0.3
    assert yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))["optimierung"]["kennzahl_reel"] == "watch_anteil"
