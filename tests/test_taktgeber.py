from datetime import datetime, timedelta, timezone

from autopilot import reel, taktgeber

SLOTS = ["08:10", "11:10", "14:10", "17:10", "20:10", "23:10"]


def t(h, m, s=0):
    return datetime(2026, 12, 8, h, m, s, tzinfo=timezone.utc)


def test_plan_naechster_slot():
    assert taktgeber.plan(SLOTS, t(9, 1)) == ("11:10", 2 * 3600 + 10 * 60, False)


def test_plan_ueber_mitternacht():
    assert taktgeber.plan(SLOTS, t(23, 59)) == ("23:10", 0, True)   # 49 Min vorbei
    slot, w, f = taktgeber.plan(SLOTS, t(0, 5))                      # 55 Min: naechster Slot am Morgen
    assert (slot, f) == ("08:10", False) and w == 8 * 3600 + 6 * 60


def test_plan_slot_gerade_vorbei_faellig():
    assert taktgeber.plan(SLOTS, t(11, 11)) == ("11:10", 0, True)


def test_plan_grenze_50_min():
    assert taktgeber.plan(SLOTS, t(12, 0))[2] is True      # genau 50 Min
    s, w, f = taktgeber.plan(SLOTS, t(12, 1))               # 51 Min: naechster Slot
    assert (s, f) == ("14:10", False) and w == 2 * 3600 + 10 * 60


def test_plan_ausser():
    assert taktgeber.plan(SLOTS, t(11, 11), ["11:10"])[0] == "14:10"


class Sess:
    def __init__(self):
        self.calls = []

    def post(self, url, headers=None, data=None, timeout=None):
        self.calls.append(data)

        class R:
            status_code = 204
        return R()


def test_main_wartet_und_loest_aus():
    s, schlaf = Sess(), []
    env = {"GITHUB_REPOSITORY": "o/r", "GITHUB_TOKEN": "x", "ANSTOESSE": "nein"}
    rc = taktgeber.main([], env, t(10, 0), schlaf.append, s, posten=[])
    assert rc == 0 and schlaf == [3600 + 11 * 60]
    assert '"slot"' in s.calls[0] and '"11:10"' in s.calls[0] and '"taktgeber"' in s.calls[1]
    assert "2026-12-08|11:10" in s.calls[1]


def test_main_faellig_schon_gepostet_und_zuletzt():
    env = {"GITHUB_REPOSITORY": "o/r", "GITHUB_TOKEN": "x", "ANSTOESSE": "nein"}
    s = Sess()
    taktgeber.main([], env, t(11, 20), lambda w: None, s, posten=[{"datum": "2026-12-08", "slot": "11:10"}])
    assert '"14:10"' in s.calls[0]
    s = Sess()
    taktgeber.main([], {**env, "ZULETZT": "2026-12-08|11:10"}, t(11, 20), lambda w: None, s, posten=[])
    assert '"14:10"' in s.calls[0]


def test_main_aus():
    s = Sess()
    assert taktgeber.main([], {"TAKTGEBER_AN": "nein"}, t(10, 0), None, s) == 0 and not s.calls


def tt(tag, h, m):
    return datetime(2026, 12, tag, h, m, tzinfo=timezone.utc)   # 2026-12-13 ist Sonntag


def arten(jetzt, frei=30, mv=21):
    return [a for a, _ in taktgeber.faellige_anstoesse(jetzt, frei, mv)]


def test_anstoss_logik():
    assert arten(tt(9, 4, 0)) == ["waechter"]
    assert arten(tt(9, 5, 0)) == ["waechter", "insights"]
    assert arten(tt(9, 5, 0), frei=5) == ["waechter", "themen", "insights"]
    assert arten(tt(13, 5, 0), frei=5) == ["waechter", "strategie", "themen", "insights"]   # strategie vor themen
    assert arten(tt(9, 5, 0), frei=None) == ["waechter", "insights"]
    assert "strategie" not in arten(tt(9, 8, 0))
    assert "strategie" not in arten(tt(13, 3, 49))
    assert "strategie" in arten(tt(13, 3, 50))


class Sess2(Sess):
    def __init__(self, laeufe=None, status=200):
        super().__init__()
        self.laeufe, self.status, self.gets = laeufe or {}, status, []

    def get(self, url, params=None, headers=None, timeout=None):
        self.gets.append((url, params))
        art = url.split("/workflows/")[1].split(".yml")[0]
        outer = self

        class R:
            status_code = outer.status

            def json(self):
                return {"workflow_runs": outer.laeufe.get(art, [])}
        return R()


def test_anstossen_einmal_je_tag_per_api():
    s = Sess2({"insights": [{"conclusion": "success"}], "themen": [{"conclusion": "cancelled"}]})
    got = taktgeber.anstossen("o/r", "x", {}, tt(9, 6, 0), s, frei=3)
    assert got == ["waechter", "themen"]          # insights lief heute, themen nur abgebrochen
    assert all(p["created"] == ">=2026-12-09" for _, p in s.gets)
    assert len(s.calls) == 2


def test_main_anstoesse_nach_slot_und_exitcode(monkeypatch):
    monkeypatch.setattr("autopilot.themen_auffuellen.freie_themen", lambda root, heute=None: [])
    env = {"GITHUB_REPOSITORY": "o/r", "GITHUB_TOKEN": "x"}
    s = Sess2()
    assert taktgeber.main([], env, t(10, 0), lambda w: None, s, posten=[]) == 0
    typen = [__import__("json").loads(c)["event_type"] for c in s.calls]
    assert typen == ["slot", "waechter", "themen", "insights", "taktgeber"]

    class Halb(Sess2):   # Anstoss-Dispatches scheitern (Status 500), slot und taktgeber ok
        def post(self, url, headers=None, data=None, timeout=None):
            self.calls.append(data)

            class R:
                status_code = 204 if any(k in data for k in ('"slot"', '"taktgeber"')) else 500
            return R()
    s = Halb()
    assert taktgeber.main([], env, t(10, 0), lambda w: None, s, posten=[]) == 0
    assert '"slot"' in s.calls[0] and '"taktgeber"' in s.calls[-1]

    class Wirft(Sess2):
        def get(self, *a, **k):
            raise OSError("netz")
    assert taktgeber.main([], env, t(10, 0), lambda w: None, Wirft(), posten=[]) == 0


def test_anstossen_api_fehler_nicht_anstossen():
    s = Sess2(status=500)
    assert taktgeber.anstossen("o/r", "x", {}, tt(9, 6, 0), s, frei=3) == ["waechter"]


def test_anstossen_fehler_stoert_nicht():
    class Kaputt:
        def post(self, *a, **k):
            raise OSError("netz")

        def get(self, *a, **k):
            raise OSError("netz")
    assert taktgeber.anstossen("o/r", "x", {}, tt(9, 6, 0), Kaputt(), frei=3) == []


FFMPEG_TEXT = """Input #0, mov,mp4, from 'x.mp4':
  Duration: 00:00:20.53, start: 0.000000, bitrate: 1200 kb/s
  Stream #0:0[0x1](und): Video: h264 (High) (avc1 / 0x31637661), yuv420p(progressive), 1080x1920 [SAR 1:1 DAR 9:16], 1100 kb/s, 30 fps, 30 tbr, 15360 tbn (default)
  Stream #0:1[0x2](und): Audio: aac (LC) (mp4a / 0x6134706D), 44100 Hz, stereo, fltp, 160 kb/s (default)
"""


def test_probe_aus_text():
    i = reel._probe_aus_text(FFMPEG_TEXT)
    v = i["streams"][0]
    assert (v["codec_name"], v["width"], v["height"], v["r_frame_rate"]) == ("h264", 1080, 1920, "30000/1000")
    assert i["streams"][1]["codec_name"] == "aac" and abs(float(i["format"]["duration"]) - 20.53) < 1e-6


# --- Breitentest: Zusatz-Slots, Kette ueber Mitternacht, Anstoesse ---
import json as _json

import pytest

from autopilot import breitentest
from autopilot.konfig import lade_config


def td(tag, h, m, s=0):
    return datetime(2026, 12, tag, h, m, s, tzinfo=timezone.utc)


ENV_AN = {"GITHUB_REPOSITORY": "o/r", "GITHUB_TOKEN": "x", "ANSTOESSE": "nein", "BREITENTEST_AN": "ja"}
AUS_WERTE = [None, "", "nein", "Ja", "true", "1", "unsinn"]


def slots_gesendet(s):
    return [_json.loads(c)["client_payload"].get("slot") for c in s.calls if _json.loads(c)["event_type"] == "slot"]


def test_kette_17_12_23_11_waehlt_0010():
    s, schlaf = Sess(), []
    env = {**ENV_AN, "ZULETZT": "2026-12-17|23:10"}
    assert taktgeber.main([], env, td(17, 23, 11), schlaf.append, s, posten=[]) == 0
    assert schlaf == [3600] and slots_gesendet(s) == ["00:10"]
    assert "2026-12-18|00:10" in s.calls[-1]            # ZULETZT der naechsten Runde: Datum des neuen Tages


def test_kette_24_12_23_11_waehlt_0010():
    """Testende ist 31.12.: nach 23:10 am 24.12. geht die Kette mit 00:10 am 25.12. weiter (Planzeile Tag 8)."""
    s, schlaf = Sess(), []
    env = {**ENV_AN, "ZULETZT": "2026-12-24|23:10"}
    assert taktgeber.main([], env, td(24, 23, 11), schlaf.append, s, posten=[]) == 0
    assert schlaf == [3600] and slots_gesendet(s) == ["00:10"]
    assert "2026-12-25|00:10" in s.calls[-1]


def test_kette_31_12_23_11_waehlt_0210_ohne_0010():
    """Nach dem Test (ab 1.1.2027): kein Zusatz-Slot, die Kette springt auf den regulaeren Slot 02:10."""
    s, schlaf = Sess(), []
    env = {**ENV_AN, "ZULETZT": "2026-12-31|23:10"}
    assert taktgeber.main([], env, td(31, 23, 11), schlaf.append, s, posten=[]) == 0
    assert schlaf == [3 * 3600] and slots_gesendet(s) == ["02:10"]
    assert "2027-01-02|02:10" not in s.calls[-1] and "2027-01-01|02:10" in s.calls[-1]


def test_kein_0010_am_1_1_2027_und_kein_doppelslot():
    cfg_ = lade_config(overlay=False)
    assert "00:10" not in taktgeber.lade_slots(cfg_, ENV_AN, datetime(2027, 1, 1, 0, 11, tzinfo=timezone.utc))
    assert "00:10" in taktgeber.lade_slots(cfg_, ENV_AN, datetime(2026, 12, 31, 0, 11, tzinfo=timezone.utc))
    # zweiter Aufruf im selben Slot (31.12. 22:11, 22:10 laut Log schon bearbeitet): kein zweiter Dispatch fuer 22:10
    s, schlaf = Sess(), []
    posten = [{"datum": "2026-12-31", "slot": "22:10"}]
    taktgeber.main([], ENV_AN, td(31, 22, 11), schlaf.append, s, posten=posten)
    assert "22:10" not in slots_gesendet(s) and slots_gesendet(s) == ["23:10"]


def test_slot_ohne_planzeile_wird_nicht_in_slots_am_gefuehrt(tmp_path):
    """Tag 7 (24.12.) ohne Planzeile 10:10: slots_am laesst ihn weg; run.py:328 beendet einen solchen Zusatz-Slot mit Exit 0
    ohne Post. Die Kette (takt_slots) kennt den Plan nicht und loest ihn trotzdem aus; das ist harmlos."""
    cfg_ = lade_config(overlay=False)
    plan = [{"tag": 7, "slot": s, "format": "reel"} for s in breitentest.slots_am(cfg_, {"BREITENTEST_AN": "ja"}, "2026-12-24")
            if s != "10:10"]
    (tmp_path / "content").mkdir()
    (tmp_path / "content" / "breitentest_plan.json").write_text(_json.dumps({"zeilen": plan}))
    assert "10:10" not in breitentest.slots_am(cfg_, {"BREITENTEST_AN": "ja"}, "2026-12-24", tmp_path)
    assert breitentest.ist_zusatz(cfg_, "10:10")
    # fehlender Plan: Verhalten wie vor dem Umbau (alle 14 2D-Slots); 3D-Slots ohne Planzeile fallen weg (kein Ersatzpost)
    leer = breitentest.slots_am(cfg_, {"BREITENTEST_AN": "ja"}, "2026-12-24", tmp_path / "leer")
    assert len(leer) == 14 and not set(leer) & set(breitentest.dreid_slots(cfg_))


def test_kette_luckenlos_alle_slots_am_testtag():
    """Von 17.12. 23:11 bis 1.1.2027 02:10: jede Runde waehlt den naechsten Slot, die Kette kennt keine Luecke."""
    cfg_ = lade_config(overlay=False)
    erwartet = []
    for tag in range(18, 32):
        # die Kette kennt den Plan nicht: die 3D-Slots kommen an allen Testtagen, an Tag 1-4 ohne Planzeile (run.py endet dann mit rc 0)
        tag_slots = set(breitentest.slots_am(cfg_, {"BREITENTEST_AN": "ja"}, f"2026-12-{tag}")) | set(breitentest.dreid_slots(cfg_))
        erwartet += [f"2026-12-{tag}|{x}" for x in sorted(tag_slots)]
    erwartet.append("2027-01-01|02:10")
    gewaehlt, jetzt, zuletzt = [], td(17, 23, 11), "2026-12-17|23:10"
    for _ in erwartet:
        s, schlaf = Sess(), []
        taktgeber.main([], {**ENV_AN, "ZULETZT": zuletzt}, jetzt, schlaf.append, s, posten=[])
        zuletzt = _json.loads(s.calls[-1])["client_payload"]["zuletzt"]
        gewaehlt.append(zuletzt)
        jetzt = jetzt + timedelta(seconds=schlaf[0] if schlaf else 0) + timedelta(minutes=1)
    assert gewaehlt == erwartet and len(erwartet) == 14 * 16 + 1


def test_wartender_lauf_ohne_schalter_kennt_zusatz_slot_nicht():
    """Lauf startete 23:11 ohne BREITENTEST_AN (Schalter erst danach gesetzt): er wartet auf 02:10. 00:10 kommt dann nur
    vom Mac-Ausloeser (--pruefe 2026-12-18 00:10 = ja); ohne Mac faellt 00:10 aus."""
    s, schlaf = Sess(), []
    env = {k: v for k, v in ENV_AN.items() if k != "BREITENTEST_AN"}
    taktgeber.main([], {**env, "ZULETZT": "2026-12-17|23:10"}, td(17, 23, 11), schlaf.append, s, posten=[])
    assert slots_gesendet(s) == ["02:10"] and schlaf == [3 * 3600]


@pytest.mark.parametrize("wert", AUS_WERTE)
def test_aus_ist_wie_heute(wert):
    env = {**ENV_AN}
    if wert is not None:
        env["BREITENTEST_AN"] = wert
    else:
        del env["BREITENTEST_AN"]
    for jetzt, zuletzt, soll, schlaf_s in ((td(17, 23, 11), "2026-12-17|23:10", "02:10", 3 * 3600),
                                           (td(18, 0, 11), "", "02:10", 2 * 3600),
                                           (td(18, 21, 1), "", "23:10", 2 * 3600 + 10 * 60)):
        s, schlaf = Sess(), []
        taktgeber.main([], {**env, "ZULETZT": zuletzt}, jetzt, schlaf.append, s, posten=[])
        assert slots_gesendet(s) == [soll] and schlaf == [schlaf_s]


def test_takt_slots_wirft_dann_slots_utc(monkeypatch, capsys):
    def kaputt(*a, **k):
        raise RuntimeError("x")
    monkeypatch.setattr(breitentest, "takt_slots", kaputt)
    s, schlaf = Sess(), []
    taktgeber.main([], {**ENV_AN, "ZULETZT": "2026-12-17|23:10"}, td(17, 23, 11), schlaf.append, s, posten=[])
    assert slots_gesendet(s) == ["02:10"]
    assert "takt_slots fehlgeschlagen" in capsys.readouterr().out


def test_import_von_breitentest_scheitert_dann_slots_utc(monkeypatch):
    import sys
    import autopilot
    monkeypatch.delattr(autopilot, "breitentest")
    monkeypatch.setitem(sys.modules, "autopilot.breitentest", None)       # import wirft ImportError
    cfg_ = lade_config(overlay=False)
    assert taktgeber.lade_slots(cfg_, ENV_AN, td(17, 23, 11)) == sorted(cfg_["slots_utc"])


def arten_an(env, jetzt, frei=30, root=None, **kw):
    s = Sess2()
    got = taktgeber.anstossen("o/r", "x", env, jetzt, s, frei=frei, **({"root": root} if root else {}))
    return got, s


@pytest.mark.parametrize("wert", [None, "", "nein", "JA", "unsinn"])
def test_anstoesse_aus_wie_heute(wert, tmp_path):
    env = {} if wert is None else {"WORT_AN": wert, "VORPRODUKTION_ZIEL": wert}
    got, _ = arten_an(env, tt(9, 6, 0), root=tmp_path)
    assert got == ["waechter", "insights"]


def test_anstoesse_kommentare_bei_ja_und_test(tmp_path):
    for w in ("ja", "test"):
        got, s = arten_an({"WORT_AN": w}, tt(9, 6, 0), root=tmp_path)
        assert got == ["waechter", "insights", "kommentare"]
        assert _json.loads(s.calls[-1]) == {"event_type": "kommentare", "client_payload": {}}


def test_anstoesse_vorproduktion_am_listenende(tmp_path, monkeypatch):
    env = {"WORT_AN": "ja", "VORPRODUKTION_ZIEL": "7"}
    got, s = arten_an(env, tt(9, 6, 0), frei=5, root=tmp_path)           # 9.12.: vor Guthaben-Ende 24.12. 00:00
    assert got == ["waechter", "themen", "insights", "kommentare", "vorproduktion"]
    assert _json.loads(s.calls[-1])["event_type"] == "vorproduktion"
    got, _ = arten_an({"VORPRODUKTION_ZIEL": "0"}, tt(9, 6, 0), root=tmp_path)
    assert got == ["waechter", "insights"]
    got, _ = arten_an({"VORPRODUKTION_ZIEL": "7"}, datetime(2026, 12, 25, 6, 0, tzinfo=timezone.utc), root=tmp_path)
    assert got == ["waechter", "insights"]                                # Fenster vorbei (API-Guthaben endet 24.12. 00:00)
    got, _ = arten_an({"VORPRODUKTION_ZIEL": "7"}, datetime(2026, 12, 23, 23, 59, tzinfo=timezone.utc), root=tmp_path)
    assert got == ["waechter", "insights", "vorproduktion"]               # letzte Minute davor noch im Fenster
    (tmp_path / "content" / "vorrat").mkdir(parents=True)
    monkeypatch.setattr(breitentest, "_vorrat", lambda p: True)
    for i in range(196):   # PLAN_ZEILEN (14 Tage x 14 Slots)
        (tmp_path / "content" / "vorrat" / f"t{i % 14 + 1}_{i:04d}.json").write_text("{}")
    got, _ = arten_an({"VORPRODUKTION_ZIEL": "98"}, tt(9, 6, 0), root=tmp_path)
    assert got == ["waechter", "insights"]                                # Vorrat voll


def test_anstoesse_fehler_im_testteil_stoert_alte_nicht(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(breitentest, "vorproduktion_faellig", lambda *a, **k: 1 / 0)
    got, _ = arten_an({"WORT_AN": "ja", "VORPRODUKTION_ZIEL": "7"}, tt(9, 6, 0), root=tmp_path)
    assert got == ["waechter", "insights", "kommentare"]
    assert "vorproduktion-Anstoss-Planung fehlgeschlagen" in capsys.readouterr().out


def test_faellige_anstoesse_unveraendert():
    assert arten(tt(9, 5, 0), frei=5) == ["waechter", "themen", "insights"]


def test_workflow_env_zeilen():
    from pathlib import Path
    wf = Path(__file__).resolve().parent.parent / ".github" / "workflows"
    tg = (wf / "taktgeber.yml").read_text(encoding="utf-8")
    for v in ("BREITENTEST_AN", "WORT_AN", "VORPRODUKTION_ZIEL"):
        assert f"{v}: ${{{{ vars.{v} }}}}" in tg
    post = (wf / "post.yml").read_text(encoding="utf-8")
    for v in ("BREITENTEST_AN", "WORT_AN"):
        assert f"{v}: ${{{{ vars.{v} }}}}" in post
    assert "VORPRODUKTION_ZIEL" not in post
