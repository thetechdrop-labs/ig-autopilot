import json
import shutil
from pathlib import Path

from autopilot import insights, lernen, medien, run
from autopilot.instagram import InstagramClient, InstagramError

from .fakes import FakeResp, FakeSession

ROOT = Path(__file__).resolve().parent.parent
TOKEN = "IGFAKE-TOKEN-1234567890"


def test_kennzahlen_raten_auf_reach():
    k = insights.kennzahlen({"reach": 1000, "shares": 50, "likes": 100, "saved": 20})
    assert k == {"sends_reach": 0.05, "likes_reach": 0.1, "saves_reach": 0.02, "watch_time": None, "watch_anteil": None}
    assert insights.kennzahlen({"reach": 0, "shares": 5})["sends_reach"] is None
    assert insights.kennzahlen({"reach": 10, "shares": 1, "ig_reels_avg_watch_time": 7.5})["watch_time"] == 7.5


def test_sammle_format_und_gruppen(tmp_path):
    p = tmp_path / "posts.jsonl"
    p.write_text("\n".join(json.dumps(x) for x in [
        {"datum": "2026-12-01", "media_id": "a", "format": "news"},
        {"datum": "2026-12-02", "media_id": "b"}]) + "\n")

    class C:
        def media_insights(self, mid, reel=False):
            return {"reach": 100, "shares": 5, "likes": 10, "saved": 2}

        def account_insights(self):
            return {}
    e = insights.sammle(C(), p, "2026-12-07")
    assert [x.get("format") for x in e if x["typ"] == "media"] == ["news", "unbekannt"]
    assert e[0]["kennzahlen"]["sends_reach"] == 0.05
    assert set(insights.gruppiere_format(e)) == {"news", "unbekannt"}


def _ins(i, sends, fmt="news", datum="2026-12-05"):
    return {"typ": "media", "datum": datum, "media_id": f"m{fmt}{i}", "post_datum": f"2026-11-{i % 28 + 1:02d}",
            "format": fmt, "kennzahlen": {"sends_reach": sends, "saves_reach": 0.01}}


def test_outlier_3x_und_5x():
    es = [_ins(i, 0.01) for i in range(10)] + [_ins(20, 0.035), _ins(21, 0.06), _ins(22, 0.02)]
    r = {x["media_id"]: x for x in lernen.finde_outlier(es, "2026-12-07") if x["metrik"] == "sends_reach"}
    assert r["mnews20"]["klasse"] == "outlier" and r["mnews21"]["klasse"] == "stark"
    assert "mnews22" not in r and r["mnews20"]["format"] == "news"


def test_outlier_median_je_format_und_min_n():
    es = [_ins(i, 0.01, "news") for i in range(10)] + [_ins(i, 0.04, "tipp") for i in range(10)]
    assert lernen.finde_outlier(es, "2026-12-07") == []   # 0.04 ist im eigenen Format normal
    assert lernen.finde_outlier([_ins(i, 0.01) for i in range(5)] + [_ins(9, 0.5)], "2026-12-07") == []  # n < 10


def test_outlier_nur_vor_heute():
    es = [_ins(i, 0.01) for i in range(10)] + [_ins(20, 0.5, datum="2026-12-07")]
    assert lernen.finde_outlier(es, "2026-12-07") == []


def test_schreibe_outlier_datei(tmp_path):
    (tmp_path / "log").mkdir()
    (tmp_path / "log" / "insights.jsonl").write_text(
        "\n".join(json.dumps(x) for x in [_ins(i, 0.01) for i in range(10)] + [_ins(20, 0.1)]) + "\n")
    assert len(lernen.schreibe_outlier(tmp_path, "2026-12-07")) == 1
    z = json.loads((tmp_path / "log" / "outlier.jsonl").read_text().splitlines()[0])
    assert z["format"] == "news" and z["klasse"] == "stark"


def test_trial_params_im_request():
    s = FakeSession({("POST", "/42/media"): [FakeResp(body={"id": "r1"})]})
    c = InstagramClient(TOKEN, "42", session=s, sleep=lambda _: None)
    c.create_reel_container("https://o/v.mp4", "x", trial=True)
    data = s.calls[0][2]["data"] if isinstance(s.calls[0][2], dict) and "data" in s.calls[0][2] else s.calls[0][2]
    assert "SS_PERFORMANCE" in json.dumps(data) and "trial_params" in json.dumps(data)


def _setup(tmp_path, monkeypatch):
    shutil.copy(ROOT / "config.yaml", tmp_path / "config.yaml")
    monkeypatch.setattr(medien, "publish_media",
                        lambda paths, datum, cfg, env, repo_dir=None, dry_run=False:
                        [f"https://o/{Path(p).name}" for p in paths])
    monkeypatch.setattr(medien, "wait_until_public", lambda *a, **k: None)
    return tmp_path


class FakeClient:
    def __init__(self, trial_fehler):
        self.trial_fehler, self.calls = trial_fehler, []

    def publishing_limit(self):
        return {"quota_usage": 0}

    def create_reel_container(self, url, caption, trial=False, **kw):
        self.calls.append(trial)
        if trial and self.trial_fehler:
            raise InstagramError("trial_params nicht erlaubt", status=400, code=100)
        return "c1"

    def wait_until_finished(self, *a):
        return None


def test_trial_rueckfall_warnung_und_merker(tmp_path, monkeypatch, capsys):
    root = _setup(tmp_path, monkeypatch)
    c = FakeClient(True)
    rc = run.main(["--art", "reel", "--beispiel", "--nur-container"], root=root, env={"TRIAL_AN": "ja"}, client=c)
    assert rc == 0 and c.calls == [True, False]
    assert "::warning::" in capsys.readouterr().out
    assert lernen.trial_gesperrt(root, "2026-12-10") and not lernen.trial_gesperrt(root, "2026-12-30")
    z = json.loads((root / "log" / "posts.jsonl").read_text().splitlines()[-1])
    assert z["container_id"] == "c1" and not z.get("trial") and z["media_id"] is None


def test_trial_ok_und_aus_per_standard(tmp_path, monkeypatch):
    root = _setup(tmp_path, monkeypatch)
    c = FakeClient(False)
    assert run.main(["--art", "reel", "--beispiel", "--nur-container"], root=root, env={"TRIAL_AN": "1"}, client=c) == 0
    assert c.calls == [True]
    assert json.loads((root / "log" / "posts.jsonl").read_text().splitlines()[-1])["trial"] is True
    root2 = _setup(tmp_path / "x" if (tmp_path / "x").mkdir() is None else tmp_path, monkeypatch)
    c2 = FakeClient(False)
    assert run.main(["--art", "reel", "--beispiel", "--nur-container"], root=root2, env={}, client=c2) == 0
    assert c2.calls == [False]


def _v(i, views, wa=None, fmt="R1"):
    return {"typ": "media", "datum": "2026-12-05", "media_id": f"v{fmt}{i}", "post_datum": f"2026-11-{i % 28 + 1:02d}",
            "format": fmt, "metriken": {"views": views}, "kennzahlen": {"sends_reach": 0.0, "saves_reach": 0.0, "watch_anteil": wa}}


def test_outlier_views_und_watch_anteil():
    es = [_v(i, 100, 0.2) for i in range(10)] + [_v(20, 260, 0.2), _v(21, 200, 0.6), _v(22, 240, 0.2)]
    r = {(x["media_id"], x["metrik"]): x for x in lernen.finde_outlier(es, "2026-12-07")}
    assert ("vR120", "views") in r and r[("vR120", "views")]["grund"]
    assert ("vR121", "watch_anteil") in r and ("vR122", "views") not in r
    assert ("vR120", "views") not in {(x["media_id"], x["metrik"]) for x in lernen.finde_outlier(es, "2026-12-07", faktor_neu=3)}


def test_outlier_views_fehlerfaelle():
    assert lernen.finde_outlier([_v(i, 100) for i in range(5)] + [_v(9, 900)], "2026-12-07") == []  # n < 10
    es = [_v(i, 100) for i in range(10)] + [_v(30, None), {"typ": "media", "datum": "2026-12-05", "media_id": "x", "format": "R1",
                                                           "kennzahlen": {}}]
    assert lernen.finde_outlier(es, "2026-12-07") == []   # null/fehlend uebersprungen
    assert lernen.finde_outlier([_v(i, 0, 0.0) for i in range(10)] + [_v(30, 50, 0.5)], "2026-12-07") == []  # Median 0
