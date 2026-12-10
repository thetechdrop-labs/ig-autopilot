"""Pages-Haenger (10.12.2026 02:10 UTC): Deploy von Commit 880275b blieb auf `deployment_in_progress`, die Medien-URL
lieferte 600 s lang 404, der Post brach ab. Jetzt: nach der Wartezeit genau ein Pages-Neubau, dann erneut warten."""
import json
import shutil
from pathlib import Path

import pytest

from autopilot import medien, run
from autopilot.instagram import InstagramClient
from .fakes import FakeResp, FakeSession
from .test_run import ROOT, TOKEN, projekt, routes_voll

CFG = {"owner": "o", "repo": "r"}
ENV = {"GITHUB_REPOSITORY": "o/r", "GITHUB_TOKEN": "ghs_FAKE"}
SHA = "880275b47adcc6a76553e7464d57e34611619f36"
OK = FakeResp(200, headers={"Content-Type": "video/mp4"})


class Api:
    """requests-Ersatz fuer api.github.com (get/post), merkt sich die Aufrufe."""
    def __init__(self, build_status=202):
        self.calls, self.build_status = [], build_status

    def get(self, url, **kw):
        self.calls.append(("GET", url))
        return FakeResp(200, {"commit": SHA})

    def post(self, url, **kw):
        self.calls.append(("POST", url))
        return FakeResp(self.build_status if url.endswith("/pages/builds") else 204)

    def builds(self):
        return [c for c in self.calls if c == ("POST", "https://api.github.com/repos/o/r/pages/builds")]


def _warte(items, head, api, env=ENV):
    medien.warte_bis_oeffentlich(items, CFG, env, session=head, api_session=api, timeout_s=30, poll_s=15,
                                 sleep=lambda _: None)


def test_404_loest_genau_einen_pages_neubau_aus_dann_erfolg():
    # 3 Fehlversuche (30 s / 15 s Takt = Phase 1 laeuft ab), dann nach dem Neubau 200
    head = FakeSession({("HEAD", ".mp4"): [FakeResp(404)] * 3 + [OK]})
    api = Api()
    _warte([("https://o.github.io/r/medien/d/a.mp4", "video/mp4")], head, api)
    assert len(api.builds()) == 1
    assert ("POST", f"https://api.github.com/repos/o/r/pages/deployments/{SHA}/cancel") in api.calls  # haengenden Deploy lösen


def test_dauerhaft_404_nach_neubau_fehler_und_kein_zweiter_neubau():
    head = FakeSession({("HEAD", ".mp4"): [FakeResp(404)]})
    api = Api()
    with pytest.raises(medien.MedienError):
        _warte([("https://o.github.io/r/medien/d/a.mp4", "video/mp4")], head, api)
    assert len(api.builds()) == 1


def test_erreichbar_kein_neubau():
    api = Api()
    _warte([("https://x/a.mp4", "video/mp4")], FakeSession({("HEAD", ".mp4"): [OK]}), api)
    assert api.calls == []


def test_mehrere_urls_hoechstens_ein_neubau():
    # Video erst nach Neubau, Cover danach sofort
    head = FakeSession({("HEAD", ".mp4"): [FakeResp(404)] * 3 + [OK],
                        ("HEAD", ".jpg"): [FakeResp(200, headers={"Content-Type": "image/jpeg"})]})
    api = Api()
    _warte([("https://x/a.mp4", "video/mp4"), ("https://x/a_cover.jpg", "image/jpeg")], head, api)
    assert len(api.builds()) == 1


def test_ohne_token_oder_abgelehnter_neubau_bleibt_fehler():
    head = FakeSession({("HEAD", ".mp4"): [FakeResp(404)]})
    api = Api()
    with pytest.raises(medien.MedienError):
        _warte([("https://x/a.mp4", "video/mp4")], head, api, env={"GITHUB_REPOSITORY": "o/r"})
    assert api.calls == []
    api2 = Api(build_status=403)
    with pytest.raises(medien.MedienError):
        _warte([("https://x/a.mp4", "video/mp4")], head, api2)
    assert len(api2.builds()) == 1


def test_run_nutzt_neubau_und_postet(tmp_path, monkeypatch):
    root = projekt(tmp_path)
    monkeypatch.setattr(medien, "publish_media",
                        lambda paths, datum, cfg, env, repo_dir=None, dry_run=False:
                        [f"https://o.github.io/r/medien/{datum}/{Path(p).name}" for p in paths])
    stand = {"neubau": 0}

    def wait(url, ctype, timeout_s=600, poll_s=15, session=None, sleep=None):
        if stand["neubau"] == 0:
            raise medien.MedienError("Nicht öffentlich erreichbar: HTTP 404")
        return True
    monkeypatch.setattr(medien, "wait_until_public", wait)
    monkeypatch.setattr(medien, "pages_neu_bauen", lambda c, e, s=None, sha=None: stand.update(neubau=stand["neubau"] + 1) or True)
    c = InstagramClient(TOKEN, "42", session=FakeSession(routes_voll()), sleep=lambda _: None)
    rc = run.main(["--art", "karussell", "--beispiel"], root=root, env={}, client=c, session=FakeSession())
    assert rc == 0 and stand["neubau"] == 1
    z = [json.loads(x) for x in (root / "log" / "posts.jsonl").read_text().splitlines()]
    assert z[0]["media_id"] == "media7"


def test_post_yml_hat_pages_write_und_token():
    t = (ROOT / ".github" / "workflows" / "post.yml").read_text()
    assert "pages: write" in t and "GITHUB_TOKEN: ${{ github.token }}" in t


def test_abbruch_vor_neubau_und_status_wird_ausgegeben(capsys):
    head = FakeSession({("HEAD", ".mp4"): [FakeResp(404)] * 3 + [OK]})
    api = Api()
    _warte([("https://x/a.mp4", "video/mp4")], head, api)
    arten = [(m, u.rsplit("/pages/", 1)[1]) for m, u in api.calls]
    assert arten.index(("POST", f"deployments/{SHA}/cancel")) < arten.index(("POST", "builds"))
    ausgabe = capsys.readouterr().out
    assert "abbrechen: HTTP 204" in ausgabe and "ghs_FAKE" not in ausgabe


def test_abbruch_nimmt_eigenen_medien_sha_ohne_latest():
    eigen = "abc1234def5678"
    head = FakeSession({("HEAD", ".mp4"): [FakeResp(404)] * 3 + [OK]})
    api = Api()
    medien.warte_bis_oeffentlich([("https://x/a.mp4", "video/mp4")], CFG, ENV, session=head, api_session=api,
                                 timeout_s=30, poll_s=15, sleep=lambda _: None, sha=eigen)
    assert ("POST", f"https://api.github.com/repos/o/r/pages/deployments/{eigen}/cancel") in api.calls
    assert not any(m == "GET" for m, _ in api.calls)   # latest nur als Rueckfall


def test_zwei_aufrufe_im_selben_lauf_genau_ein_neubau():
    merker = {}
    api = Api()
    kw = dict(session=FakeSession({("HEAD", ".mp4"): [FakeResp(404)]}), api_session=api, timeout_s=30, poll_s=15,
              sleep=lambda _: None, merker=merker)
    with pytest.raises(medien.MedienError):
        medien.warte_bis_oeffentlich([("https://x/a.mp4", "video/mp4")], CFG, ENV, **kw)
    assert len(api.builds()) == 1 and merker["pages_tot"]
    with pytest.raises(medien.MedienError):   # zweiter Aufruf (z. B. Karussell-Neuversuch): kein weiterer Neubau
        medien.warte_bis_oeffentlich([("https://x/a.mp4", "video/mp4")], CFG, ENV, **kw)
    assert len(api.builds()) == 1


def test_karussell_neuversuch_entfaellt_wenn_pages_tot(tmp_path, monkeypatch):
    from .test_karussell import projekt as kprojekt
    aufrufe = []

    def fake(art, args, config, env, root_, client, datum, session=None, slot=None, zeit=None, status=None):
        aufrufe.append(art)
        status["pages_tot"] = True   # Neubau verbraucht, Pages weiter 404
        return False
    monkeypatch.setattr(run, "verarbeite", fake)
    env = {"GITHUB_EVENT_NAME": "schedule", "SCHEDULE": "10 20 * * *", "IG_TOKEN": "t", "IG_USER_ID": "1"}
    from datetime import datetime
    rc = run.main([], root=kprojekt(tmp_path), env=env, client=object(),
                  jetzt=datetime.fromisoformat("2026-12-08T20:15:00+00:00"))
    assert rc == 1 and aufrufe == ["karussell"]   # kein Neuversuch, kein Reel-Fallback mit erneuter Wartezeit


def test_post_yml_timeout_45():
    t = (ROOT / ".github" / "workflows" / "post.yml").read_text()
    assert "timeout-minutes: 45" in t and "timeout-minutes: 30" not in t
