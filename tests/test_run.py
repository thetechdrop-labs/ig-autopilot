import json

from autopilot import medien, run
from autopilot.instagram import InstagramClient
from .fakes import FakeResp, FakeSession

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOKEN = "IGFAKE-TOKEN-1234567890"


def projekt(tmp_path):
    shutil.copy(ROOT / "config.yaml", tmp_path / "config.yaml")
    return tmp_path


class NoNet:
    def __getattr__(self, n):
        raise AssertionError("Netz im Dry-Run")


def test_dry_run_ohne_netz_schreibt_nur_out(tmp_path, monkeypatch):
    root = projekt(tmp_path)
    monkeypatch.setattr(medien.requests, "Session", NoNet)
    monkeypatch.setattr(run, "InstagramClient", NoNet)
    rc = run.main(["--dry-run", "--beispiel"], root=root, env={})
    assert rc == 0
    assert not (root / "log").exists()
    assert (root / "out" / "posts.dry.jsonl").is_file()
    assert {p.name for p in root.iterdir()} == {"config.yaml", "out"}


def routes_voll():
    return {("POST", "/42/media"): [FakeResp(body={"id": "k1"}), FakeResp(body={"id": "k2"}),
                                     FakeResp(body={"id": "k3"}), FakeResp(body={"id": "car"})],
            ("GET", "/k1"): [FakeResp(body={"status_code": "FINISHED"})],
            ("GET", "/k2"): [FakeResp(body={"status_code": "FINISHED"})],
            ("GET", "/k3"): [FakeResp(body={"status_code": "FINISHED"})],
            ("GET", "/car"): [FakeResp(body={"status_code": "FINISHED"})],
            ("GET", "/42/content_publishing_limit"): [FakeResp(body={"data": [{"quota_usage": 0}]})],
            ("POST", "/42/media_publish"): [FakeResp(body={"id": "media7"})]}


def test_echtlauf_gemockt_log_ohne_token(tmp_path, monkeypatch, caplog):
    root = projekt(tmp_path)
    monkeypatch.setattr(medien, "publish_media",
                        lambda paths, datum, cfg, env, repo_dir=None, dry_run=False:
                        [f"https://o.github.io/r/medien/{datum}/{Path(p).name}" for p in paths])
    c = InstagramClient(TOKEN, "42", session=FakeSession(routes_voll()), sleep=lambda _: None)
    head = FakeSession({("HEAD", ".jpg"): [FakeResp(200, headers={"Content-Type": "image/jpeg"})]})
    rc = run.main(["--art", "karussell", "--beispiel"], root=root, env={}, client=c, session=head)
    assert rc == 0
    z = [json.loads(x) for x in (root / "log" / "posts.jsonl").read_text().splitlines()]
    assert len(z) == 1 and z[0]["media_id"] == "media7" and z[0]["container_id"] == "car"
    assert z[0]["art"] == "karussell" and z[0]["hook"] and z[0]["fehler"] is None
    assert TOKEN not in (root / "log" / "posts.jsonl").read_text() and TOKEN not in caplog.text
    assert z[0]["caption"] and isinstance(z[0]["folien"], int) and z[0]["folien"] >= 2   # Caption und Folienzahl im Log
    # zweiter Lauf: Dublette -> Fehler im Log, kein Netz
    rc = run.main(["--art", "karussell", "--beispiel"], root=root, env={}, client=c, session=head)
    assert rc == 1
    assert "Dublette" in (root / "log" / "posts.jsonl").read_text().splitlines()[-1]


def test_nur_container_veroeffentlicht_nicht(tmp_path, monkeypatch):
    root = projekt(tmp_path)
    monkeypatch.setattr(medien, "publish_media",
                        lambda paths, datum, cfg, env, repo_dir=None, dry_run=False:
                        [f"https://o/{Path(p).name}" for p in paths])
    s = FakeSession(routes_voll())
    c = InstagramClient(TOKEN, "42", session=s, sleep=lambda _: None)
    head = FakeSession({("HEAD", ".jpg"): [FakeResp(200, headers={"Content-Type": "image/jpeg"})]})
    assert run.main(["--art", "karussell", "--beispiel", "--nur-container"], root=root, env={}, client=c, session=head) == 0
    assert not any(u.endswith("media_publish") for _, u, _ in s.calls)


def test_token_check(tmp_path, capsys):
    s = FakeSession({("GET", "/me"): [FakeResp(body={"username": "u", "account_type": "CREATOR"})]})
    c = InstagramClient(TOKEN, "42", session=s)
    assert run.main(["--token-check"], root=projekt(tmp_path), env={}, client=c) == 0


def test_ohne_secrets_abbruch(tmp_path):
    assert run.main(["--art", "reel", "--beispiel"], root=projekt(tmp_path), env={}) == 2


def test_wait_until_public():
    s = FakeSession({("HEAD", "/a.jpg"): [FakeResp(404), FakeResp(200, headers={"Content-Type": "text/html"}),
                                          FakeResp(200, headers={"Content-Type": "image/jpeg"})]})
    assert medien.wait_until_public("https://x/a.jpg", "image/jpeg", 100, 1, s, lambda _: None)
    s2 = FakeSession({("HEAD", "/a.jpg"): [FakeResp(404)]})
    try:
        medien.wait_until_public("https://x/a.jpg", "image/jpeg", 2, 1, s2, lambda _: None)
        assert False
    except medien.MedienError:
        pass


def test_pages_urls_und_push_nur_in_actions(tmp_path):
    cfg = {"owner": "o", "repo": "r"}
    assert medien.pages_urls(["/x/a b.jpg"], "2026-12-07", cfg, {}) == ["https://o.github.io/r/medien/2026-12-07/a_b.jpg"]
    assert medien.pages_urls(["a.jpg"], "2026-12-07", cfg, {"GITHUB_REPOSITORY": "x/y"})[0].startswith("https://x.github.io/y/")
    try:
        medien.publish_media(["a.jpg"], "2026-12-07", cfg, {})
        assert False
    except medien.MedienError:
        pass
    try:
        medien.pages_urls(["a.jpg"], "../x", cfg, {})
        assert False
    except medien.MedienError:
        pass


def _fake_publish(monkeypatch):
    monkeypatch.setattr(medien, "publish_media",
                        lambda paths, datum, cfg, env, repo_dir=None, dry_run=False:
                        [f"https://o.github.io/r/medien/{datum}/{Path(p).name}" for p in paths])


def test_erzeugen_fehler_wird_geloggt_exit_1(tmp_path, monkeypatch):
    root = projekt(tmp_path)
    def kaputt(*a, **k):
        raise RuntimeError("ffmpeg kaputt")
    monkeypatch.setattr(run.erzeugen, "erzeuge_post", kaputt)
    assert run.main(["--dry-run", "--art", "reel"], root=root, env={}) == 1
    z = json.loads((root / "out" / "posts.dry.jsonl").read_text().splitlines()[-1])
    assert "ffmpeg kaputt" in z["fehler"]


def test_api_quote_blockiert_trotz_leerem_log(tmp_path, monkeypatch):
    root = projekt(tmp_path)
    _fake_publish(monkeypatch)
    r = routes_voll()
    r[("GET", "/42/content_publishing_limit")] = [FakeResp(body={"data": [{"quota_usage": 25}]})]
    c = InstagramClient(TOKEN, "42", session=FakeSession(r), sleep=lambda _: None)
    assert run.main(["--art", "karussell", "--beispiel"], root=root, env={}, client=c) == 1
    assert "API-Kontingent" in (root / "log" / "posts.jsonl").read_text()


def test_quote_nicht_lesbar_kein_post(tmp_path, monkeypatch):
    root = projekt(tmp_path)
    _fake_publish(monkeypatch)
    r = routes_voll()
    r[("GET", "/42/content_publishing_limit")] = [FakeResp(500, {})]
    c = InstagramClient(TOKEN, "42", session=FakeSession(r), sleep=lambda _: None, max_retries=0)
    assert run.main(["--art", "karussell", "--beispiel"], root=root, env={}, client=c) == 1
    assert "nicht prüfbar" in (root / "log" / "posts.jsonl").read_text()


def test_publish_unklar_wird_geloggt_und_gezaehlt(tmp_path, monkeypatch):
    root = projekt(tmp_path)
    _fake_publish(monkeypatch)
    r = routes_voll()
    r[("POST", "/42/media_publish")] = [FakeResp(503, {})]
    r[("GET", "/car")] = [FakeResp(body={"status_code": "FINISHED"}), FakeResp(body={"status_code": "IN_PROGRESS"})]
    c = InstagramClient(TOKEN, "42", session=FakeSession(r), sleep=lambda _: None)
    head = FakeSession({("HEAD", ".jpg"): [FakeResp(200, headers={"Content-Type": "image/jpeg"})]})
    assert run.main(["--art", "karussell", "--beispiel"], root=root, env={}, client=c, session=head) == 1
    z = json.loads((root / "log" / "posts.jsonl").read_text().splitlines()[-1])
    assert z["unklar"] is True and z["media_id"] is None and "unklar" in z["fehler"]
    from autopilot import pruefen
    assert pruefen.zaehle_posts(z["datum"], [z]) == 1


def test_dry_run_verschiebt_rotation_nicht(tmp_path, monkeypatch):
    root = projekt(tmp_path)
    run.schreibe_log(root / "out" / "posts.dry.jsonl", {"datum": "x", "art": "reel", "hook": "h", "stil": "A"})
    seen = {}
    def fake(art, config, root=None, env=None, log_pfade=(), **k):
        seen["logs"] = [Path(p).name for p in log_pfade]
        raise RuntimeError("stop")
    monkeypatch.setattr(run.erzeugen, "erzeuge_post", fake)
    run.main(["--dry-run", "--art", "reel"], root=root, env={})
    assert seen["logs"] == ["posts.jsonl"]


def test_origin_log_liest_frischen_stand(tmp_path):
    import subprocess
    g = lambda cwd, *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=cwd, check=True,
                                       capture_output=True)
    o = tmp_path / "o.git"; o.mkdir(); g(o, "init", "--bare", "-b", "main")
    a = tmp_path / "a"; g(tmp_path, "clone", str(o), "a")
    b = tmp_path / "b"; g(tmp_path, "clone", str(o), "b")
    (a / "log").mkdir(); (a / "log" / "posts.jsonl").write_text('{"datum": "d", "media_id": "1"}\n')
    g(a, "add", "."); g(a, "commit", "-m", "x"); g(a, "push", "origin", "HEAD:main")
    env = {"GITHUB_ACTIONS": "true", "GITHUB_REF_NAME": "main"}
    assert len(run.origin_log(b, env)) == 1  # b hat das Log nie ausgecheckt
    assert run.origin_log(b, {}) == []


# ---------- externer Auslöser: Basis-Slot ohne Planzeile (Testtag) ----------
def _test_projekt(tmp_path, monkeypatch, ohne=()):
    root = projekt(tmp_path)
    (root / "content").mkdir()
    plan = json.loads((ROOT / "content" / "breitentest_plan.json").read_text(encoding="utf-8"))
    plan["zeilen"] = [z for z in plan["zeilen"] if (z["tag"], z["slot"]) not in ohne]
    (root / "content" / "breitentest_plan.json").write_text(json.dumps(plan), encoding="utf-8")
    monkeypatch.setattr(run.breitentest, "ROOT", root)   # slots_am liest den Plan ohne root aus breitentest.ROOT
    return root


def _extern(root, monkeypatch, slot):
    from datetime import datetime, timezone
    arten = []
    monkeypatch.setattr(run, "verarbeite", lambda art, *a, **k: arten.append(art) or True)
    h, m = (int(x) for x in slot.split(":"))
    jetzt = datetime(2026, 12, 18, h, m + 2, tzinfo=timezone.utc)
    env = {"GITHUB_EVENT_NAME": "repository_dispatch", "SLOT": slot, "BREITENTEST_AN": "ja", "WORT_AN": "ja",
           "IG_TOKEN": TOKEN, "IG_USER_ID": "42", "ANTHROPIC_API_KEY": "k"}
    return run.main([], root=root, env=env, jetzt=jetzt, client=object()), arten


def test_basis_slot_ohne_planzeile_rc0_ohne_post(tmp_path, monkeypatch, capsys):
    root = _test_projekt(tmp_path, monkeypatch, ohne={(1, "02:10")})
    rc, arten = _extern(root, monkeypatch, "02:10")
    assert rc == 0 and arten == []
    assert "02:10" in capsys.readouterr().out


def test_basis_slot_mit_planzeile_postet(tmp_path, monkeypatch):
    root = _test_projekt(tmp_path, monkeypatch)
    rc, arten = _extern(root, monkeypatch, "02:10")
    assert rc == 0 and len(arten) == 1


def test_unbekannter_slot_bleibt_rc1(tmp_path, monkeypatch):
    root = _test_projekt(tmp_path, monkeypatch)
    rc, arten = _extern(root, monkeypatch, "05:37")
    assert rc == 1 and arten == []
