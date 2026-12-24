"""Serienposts früher und öfter messen; Auswerter zählen je media_id nur den letzten reifen Stand."""
import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import requests
import yaml

from autopilot import breitentest, insights, lernen, optimierung, strategie, takt
from autopilot.instagram import InstagramClient

from .fakes import FakeResp, FakeSession

ROOT = Path(__file__).resolve().parents[1]
UTC = timezone.utc


def um(tag, hhmm):
    return datetime.strptime(f"{tag} {hhmm}", "%Y-%m-%d %H:%M").replace(tzinfo=UTC)


def schreibe(pfad, zeilen):
    pfad.write_text("".join(json.dumps(z) + "\n" for z in zeilen), encoding="utf-8")


def serienpost(mid="s1", datum="2026-12-24", zeit="23:10", **kw):
    return {"datum": datum, "zeit": zeit, "slot": zeit, "media_id": mid, "art": "reel", "linie": "A", "folge_id": "a01",
            "teil": 1, "serie": "town", "musik": {"art": "eigen"}, "dauer": 60, **kw}


class IG:
    def __init__(self, konto=None, metriken=None):
        self.media, self.konten, self.skips = [], 0, []
        self.konto = {"followers_count": 3, "reach": 9} if konto is None else konto
        self.metriken = {"reach": 100, "views": 120, "shares": 1} if metriken is None else metriken

    def media_insights(self, mid, reel=False):
        self.media.append(mid)
        return dict(self.metriken)

    def media_skip_rate(self, mid):
        self.skips.append(mid)
        return 41.5

    def media_permalink(self, mid):
        return None

    def account_insights(self):
        self.konten += 1
        if isinstance(self.konto, Exception):
            raise self.konto
        return dict(self.konto)


def lauf(tmp_path, client, jetzt):
    """Ein Lauf wie im Workflow: sammeln und an insights.jsonl anhängen."""
    neu = insights.sammle(client, tmp_path / "posts.jsonl", jetzt.strftime("%Y-%m-%d"), jetzt=jetzt)
    with open(tmp_path / "insights.jsonl", "a", encoding="utf-8") as f:
        for e in neu:
            f.write(json.dumps(e) + "\n")
    return {e.get("media_id") or e["typ"]: e for e in neu}


# --- Fälligkeit ---
def test_serienpost_ab_20_stunden_ueber_mitternacht(tmp_path):
    schreibe(tmp_path / "posts.jsonl", [serienpost()])   # 24.12. 23:10 UTC
    assert "s1" not in lauf(tmp_path, IG(), um("2026-12-25", "19:04"))   # 19,9 h
    e = lauf(tmp_path, IG(), um("2026-12-25", "19:10"))["s1"]            # 20,0 h
    assert e["alter_h"] == 20.0 and e["gemessen_um"] == "2026-12-25T19:10+00:00"
    assert (e["linie"], e["folge_id"], e["teil"], e["serie"], e["slot"], e["musik"]) == (
        "A", "a01", 1, "town", "23:10", {"art": "eigen"})
    assert e["datum"] == "2026-12-25" and e["post_datum"] == "2026-12-24" and e["metriken"]["reach"] == 100


@pytest.mark.parametrize("zeit", [None, "", "25:99", 1410])
def test_serienpost_ohne_brauchbare_zeit_regel_ab_2_tagen(tmp_path, zeit):
    p = serienpost(zeit=zeit)
    if zeit is None:
        del p["zeit"]
    schreibe(tmp_path / "posts.jsonl", [p])
    assert "s1" not in lauf(tmp_path, IG(), um("2026-12-25", "23:00"))
    assert lauf(tmp_path, IG(), um("2026-12-26", "05:00"))["s1"]["alter_h"] is None


def test_obergrenze_21_tage_und_nicht_serie_unveraendert(tmp_path):
    schreibe(tmp_path / "posts.jsonl", [serienpost("alt", datum="2026-12-02"),
                                        {"datum": "2026-12-23", "zeit": "00:10", "media_id": "ein_tag", "art": "reel"},
                                        {"datum": "2026-12-22", "media_id": "zwei_tage", "art": "reel"}])
    neu = lauf(tmp_path, IG(), um("2026-12-24", "20:30"))
    assert sorted(neu) == ["konto", "zwei_tage"]
    assert neu["zwei_tage"]["alter_h"] is None and neu["zwei_tage"]["folge_id"] is None


# --- einmal je UTC-Tag ---
def test_zweiter_lauf_serie_erneut_rest_nicht(tmp_path):
    schreibe(tmp_path / "posts.jsonl", [serienpost(datum="2026-12-23"), {"datum": "2026-12-20", "media_id": "n1", "art": "reel"}])
    c = IG()
    lauf(tmp_path, c, um("2026-12-24", "20:30"))
    zweiter = lauf(tmp_path, c, um("2026-12-24", "20:31"))
    assert sorted(zweiter) == ["s1"] and c.media == ["s1", "n1", "s1"] and c.konten == 1
    assert c.skips == ["s1", "s1"]   # Skip-Rate nur für Serien-Reels
    assert sorted(lauf(tmp_path, c, um("2026-12-25", "05:00"))) == ["konto", "n1", "s1"]   # neuer Tag


@pytest.mark.parametrize("konto", [RuntimeError("x"), {"follower_count_delta": None, "reach": None}])
def test_fehlgeschlagener_konto_abruf_wird_nachgeholt(tmp_path, konto):
    schreibe(tmp_path / "posts.jsonl", [])
    lauf(tmp_path, IG(konto=konto), um("2026-12-24", "05:00"))
    c = IG()
    assert lauf(tmp_path, c, um("2026-12-24", "11:00"))["konto"]["reach"] == 9
    lauf(tmp_path, c, um("2026-12-24", "16:30"))
    assert c.konten == 1


def test_nicht_serie_ohne_werte_wird_nachgeholt(tmp_path):
    schreibe(tmp_path / "posts.jsonl", [{"datum": "2026-12-20", "media_id": "n1", "art": "reel"}])
    lauf(tmp_path, IG(metriken={"reach": None, "views": None}), um("2026-12-24", "05:00"))
    assert lauf(tmp_path, IG(), um("2026-12-24", "11:00"))["n1"]["metriken"]["reach"] == 100


@pytest.mark.parametrize("inhalt", ["", '{"typ": "media"\nnur Muell\n5\n[]\n{"typ": "konto"}\n{"typ": "media", "datum": "2026-12-24"}\n'])
def test_leere_oder_kaputte_insights(tmp_path, inhalt):
    schreibe(tmp_path / "posts.jsonl", [serienpost(datum="2026-12-23")])
    (tmp_path / "insights.jsonl").write_text(inhalt, encoding="utf-8")
    assert sorted(lauf(tmp_path, IG(), um("2026-12-24", "20:30"))) == ["konto", "s1"]


# --- Skip-Rate ---
def test_skip_rate_fehler_laesst_eintrag_vollstaendig(tmp_path, caplog):
    class C(IG):
        def media_skip_rate(self, mid):
            raise RuntimeError("https://graph.example/x?access_token=GEHEIM")
    schreibe(tmp_path / "posts.jsonl", [serienpost(datum="2026-12-23")])
    with caplog.at_level(logging.WARNING):
        e = lauf(tmp_path, C(), um("2026-12-24", "20:30"))["s1"]
    assert e["metriken"] == {"reach": 100, "views": 120, "shares": 1} and e["kennzahlen"]["sends_reach"] == 0.01
    assert "Skip-Rate" in caplog.text and "GEHEIM" not in caplog.text and "http" not in caplog.text


def test_client_skip_rate_eigener_abruf():
    s = FakeSession({("GET", "/m1/insights"): [FakeResp(200, {"data": [{"name": "reels_skip_rate", "values": [{"value": 37.2}]}]})]})
    c = InstagramClient("EAAFAKE", "42", session=s, sleep=lambda _: None)
    assert c.media_skip_rate("m1") == 37.2
    assert len(s.calls) == 1 and s.calls[0][2]["params"]["metric"] == "reels_skip_rate"


@pytest.mark.parametrize("fall", ["abgelehnt", "netz"])
def test_client_skip_rate_fehler_none_ohne_url_und_token(caplog, fall):
    class Netz(FakeSession):
        def request(self, method, url, **kw):
            raise requests.ConnectionError(f"{url}?access_token=EAAFAKE")
    s = Netz() if fall == "netz" else FakeSession(
        {("GET", "/m1/insights"): [FakeResp(400, {"error": {"message": "https://x EAAFAKE", "code": 100}})]})
    c = InstagramClient("EAAFAKE", "42", session=s, sleep=lambda _: None)
    with caplog.at_level(logging.WARNING):
        assert c.media_skip_rate("m1") is None
    assert "Skip-Rate" in caplog.text and "EAAFAKE" not in caplog.text and "http" not in caplog.text.replace("HTTP", "")


# --- Auswerter: je media_id einmal, letzter Stand ---
def messung(mid, datum, reach, post_datum="2026-12-10", **kw):
    return {"typ": "media", "media_id": mid, "datum": datum, "post_datum": post_datum, "art": "reel", "format": "stadt",
            "metriken": {"reach": reach, "views": reach}, "kennzahlen": {"sends_reach": 0.01}, **kw}


DREI = [messung("m1", "2026-12-12", 10), messung("m1", "2026-12-13", 20), messung("m1", "2026-12-14", 30)]
LEER = {**messung("m1", "2026-12-15", 0), "metriken": {"reach": None, "views": None}, "kennzahlen": {}}
FRUEH = messung("jung", "2026-12-14", 9999, post_datum="2026-12-13")   # 1 Tag nach Post: Serien-Frühmessung


def test_drei_messungen_zaehlen_einmal_mit_letztem_stand():
    zeilen = DREI + [LEER, FRUEH]
    assert [e["metriken"]["reach"] for e in optimierung.letzte_je_media(zeilen, "reach")] == [30]
    assert [e["metriken"]["reach"] for e in optimierung.letzter_stand(zeilen).values()] == [30]
    posten = strategie.lade_posten(ROOT, posts=[], insights=zeilen)
    assert [(z["media_id"], z["reach"]) for z in posten] == [("m1", 30)]
    posts_log = [{"media_id": "m1", "slot": "14:10"}, {"media_id": "jung", "slot": "14:10"}]
    assert takt.slot_mediane({"slots_utc": ["14:10"]}, zeilen, posts_log, "reach") == {"14:10": [30]}


def test_lernen_zaehlt_einmal_und_ohne_fruehmessung():
    basis = [messung(f"b{i}", "2026-12-14", 10) for i in range(10)]
    hoch = [messung("top", d, w) for d, w in (("2026-12-12", 10), ("2026-12-13", 50), ("2026-12-14", 100))]
    res = [o for o in lernen.finde_outlier(basis + hoch + [FRUEH, LEER], "2026-12-20") if o["metrik"] == "views"]
    assert [(o["media_id"], o["wert"], o["n"]) for o in res] == [("top", 100, 11)]


def test_wort_abbruch_ignoriert_fruehmessung_und_leeren_stand():
    config = {"breitentest": {"von": "2026-12-01", "bis": "2026-12-31", "wort": {"abbruch_min_reels": 1, "abbruch_anteil": 0.5}}}
    posts = [{"media_id": "w", "testtag": 1, "wort": "BARK", "datum": "2026-12-10", "art": "reel"},
             {"media_id": "r", "testtag": 1, "datum": "2026-12-10", "art": "reel"}]
    zeilen = [messung("w", "2026-12-12", 1), messung("r", "2026-12-12", 100),
              messung("w", "2026-12-11", 500, post_datum="2026-12-10"), {**messung("r", "2026-12-13", 0), "metriken": {}}]
    assert breitentest._block(config), "Testkonfiguration greift nicht"
    assert breitentest.wort_abbruch(config, posts, zeilen) is True


def test_vier_laeufe_im_workflow():
    w = yaml.safe_load((ROOT / ".github" / "workflows" / "insights.yml").read_text(encoding="utf-8"))
    on = w.get("on") or w.get(True)
    assert [c["cron"] for c in on["schedule"]] == ["0 5 * * *", "0 11 * * *", "30 16 * * *", "30 20 * * *"]
    assert "workflow_dispatch" in on and on["repository_dispatch"] == {"types": ["insights"]}


def test_post_nach_mitternacht_zaehlt_zum_folgetag():
    jetzt = datetime(2026, 12, 25, 11, 0, tzinfo=timezone.utc)
    p = {"datum": "2026-12-24", "slot": "23:10", "zeit": "00:20"}
    assert round(insights.alter_stunden(p, jetzt), 1) == 10.7
    assert round(insights.alter_stunden({**p, "zeit": "23:05"}, jetzt), 1) == 11.9   # knapp vor dem Slot: gleicher Tag
    assert round(insights.alter_stunden({**p, "slot": None}, jetzt), 1) == 34.7
