from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from autopilot import waechter

JETZT = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)


def _post(zeit=None, **kw):
    return {"datum": "2026-12-08", "media_id": "1", **({"zeit": zeit.isoformat()} if zeit else {}), **kw}


def test_24h_grenze():
    assert waechter.befunde([_post(JETZT - timedelta(hours=23))], JETZT) == []
    assert waechter.befunde([_post(JETZT - timedelta(hours=25))], JETZT)


def test_commit_zeit_als_fallback():
    assert waechter.befunde([_post()], JETZT, zeit_fn=lambda m: JETZT - timedelta(hours=30))
    assert waechter.befunde([_post()], JETZT, zeit_fn=lambda m: JETZT - timedelta(hours=2)) == []
    assert waechter.befunde([_post()], JETZT, zeit_fn=lambda m: None) == []


def test_drei_fehler_heute():
    f = {"datum": "2026-12-08", "media_id": None, "fehler": "x"}
    frisch = _post(JETZT - timedelta(hours=1))
    assert waechter.befunde([frisch, f, f], JETZT) == []
    assert waechter.befunde([frisch, f, f, f], JETZT)
    assert waechter.befunde([frisch, {**f, "datum": "2026-12-07"}, f, f], JETZT) == []


def test_leeres_log_kein_befund():
    assert waechter.befunde([], JETZT) == []


class FakeGh:
    def __init__(self, offen=False):
        self.calls, self.offen = [], offen

    def __call__(self, args):
        self.calls.append(args)
        out = '[{"number": 3}]' if (args[:2] == ["issue", "list"] and self.offen) else "[]"
        return SimpleNamespace(returncode=0, stdout=out, stderr="")


ALT = [_post(JETZT - timedelta(hours=30))]


def test_issue_wird_angelegt():
    gh = FakeGh()
    assert waechter.lauf(ALT, JETZT, {"GITHUB_REPOSITORY": "o/r"}, runner=gh, ausgabe=lambda x: None)
    erstellt = [c for c in gh.calls if c[:2] == ["issue", "create"]]
    assert len(erstellt) == 1 and "Autopilot: Ausfall 2026-12-08" in erstellt[0]
    assert "gh variable set POSTEN_AN -b nein -R o/r" in erstellt[0][-1]
    assert ["label", "create"] == [c for c in gh.calls if c[0] == "label"][0][:2]


def test_offenes_issue_kein_neues():
    gh = FakeGh(offen=True)
    assert not waechter.lauf(ALT, JETZT, {}, runner=gh, ausgabe=lambda x: None)
    assert not [c for c in gh.calls if c[:2] == ["issue", "create"]]


def test_posten_aus_kein_issue():
    gh = FakeGh()
    assert not waechter.lauf(ALT, JETZT, {"POSTEN_AN": "nein"}, runner=gh, ausgabe=lambda x: None)
    assert gh.calls == []


def test_alles_ok_kein_gh():
    gh = FakeGh()
    assert not waechter.lauf([_post(JETZT - timedelta(hours=1))], JETZT, {}, runner=gh, ausgabe=lambda x: None)
    assert gh.calls == []


CFG = {"slots_utc": ["08:10", "11:10", "20:10"], "takt": {"start": 2, "min": 2, "max": 2},
       "optimierung": {"min_posts": 6}, "karussell": {"an": False}}


def test_slot_luecke_ohne_alarm():
    # Tag 1: Slots 08:10/11:10 (Rotation), Tag 2: 20:10; Ziel 2 -> nicht jeden Slot an jedem Tag
    jetzt = datetime(2026, 12, 8, 7, 0, tzinfo=timezone.utc)
    plan = waechter.faellige_slots(CFG, [], [], jetzt)
    letzte = jetzt - timedelta(hours=26)
    # alle fälligen Slots (Fenster 24 h) vorbei? Falls ja, Alarm; hier: Fenster ohne Slot, wenn Plan leer
    erwartet_alarm = bool(plan)
    assert bool(waechter.befunde([_post(letzte)], jetzt, config=CFG)) == erwartet_alarm


def test_ohne_faelligen_slot_kein_alarm(monkeypatch):
    monkeypatch.setattr(waechter.takt, "waehle_slots", lambda *a, **k: ["20:10"])
    jetzt = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)   # 20:10 gestern liegt >24 h zurück? nein: 15,8 h
    assert waechter.befunde([_post(jetzt - timedelta(hours=30))], jetzt, config=CFG)   # gestern 20:10 war fällig
    jetzt2 = datetime(2026, 12, 8, 19, 0, tzinfo=timezone.utc)   # heute 20:10 noch nicht, gestern 20:10 liegt 22,8 h zurück
    monkeypatch.setattr(waechter.takt, "waehle_slots", lambda *a, **k: ["03:10"])
    assert waechter.faellige_slots(CFG, [], [], jetzt2) == [datetime(2026, 12, 8, 3, 10, tzinfo=timezone.utc)]
    monkeypatch.setattr(waechter.takt, "waehle_slots", lambda *a, **k: ["20:10"])
    jetzt3 = datetime(2026, 12, 8, 19, 0, tzinfo=timezone.utc)
    z = waechter.faellige_slots(CFG, [], [], jetzt3)
    assert z == [datetime(2026, 12, 7, 20, 10, tzinfo=timezone.utc)]


def test_luecke_ohne_slot_im_fenster(monkeypatch):
    monkeypatch.setattr(waechter.takt, "waehle_slots", lambda *a, **k: ["08:10"])
    # 08:10-Slots: gestern 08:10 liegt > 24 h zurück, heute 08:10 noch nicht vorbei (+90 Min) -> Fenster leer
    jetzt = datetime(2026, 12, 8, 9, 0, tzinfo=timezone.utc)
    assert waechter.faellige_slots(CFG, [], [], jetzt) == []
    assert waechter.befunde([_post(jetzt - timedelta(hours=26))], jetzt, config=CFG) == []


def test_verpasster_slot_und_24h_alarm(monkeypatch):
    monkeypatch.setattr(waechter.takt, "waehle_slots", lambda *a, **k: ["08:10"])
    jetzt = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)   # heute 08:10 + 90 Min vorbei
    assert waechter.befunde([_post(jetzt - timedelta(hours=26))], jetzt, config=CFG)
    assert waechter.befunde([_post(jetzt - timedelta(hours=3))], jetzt, config=CFG) == []


def test_karussell_slot_zaehlt(monkeypatch):
    monkeypatch.setattr(waechter.takt, "waehle_slots", lambda *a, **k: [])
    cfg = {**CFG, "karussell": {"an": True, "slot": "08:10"}}
    jetzt = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)
    assert waechter.befunde([_post(jetzt - timedelta(hours=26))], jetzt, config=cfg)
