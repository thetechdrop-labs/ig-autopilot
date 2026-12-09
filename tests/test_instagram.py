from autopilot.instagram import MEDIA_METRICS, REEL_METRICS
import logging

import pytest

from autopilot.instagram import ContainerError, InstagramClient, InstagramError, PublishUnklar
from .fakes import FakeResp, FakeSession

TOKEN = "IGFAKE-TOKEN-1234567890"


def client(routes):
    s = FakeSession(routes)
    return InstagramClient(TOKEN, "42", session=s, sleep=lambda _: None), s


def test_bild_karussell_ablauf():
    c, s = client({("POST", "/42/media"): [FakeResp(body={"id": "c1"}), FakeResp(body={"id": "c2"}),
                                            FakeResp(body={"id": "car"})]})
    a = c.create_image_container("https://x/a.jpg", is_carousel_item=True, alt_text="alt")
    b = c.create_image_container("https://x/b.jpg", is_carousel_item=True)
    car = c.create_carousel_container([a, b], "cap")
    assert (a, b, car) == ("c1", "c2", "car")
    assert s.calls[0][2]["data"]["is_carousel_item"] == "true"
    assert s.calls[2][2]["data"]["children"] == "c1,c2"
    assert s.calls[2][2]["data"]["media_type"] == "CAROUSEL"


def test_einzelbild_caption():
    c, s = client({("POST", "/42/media"): [FakeResp(body={"id": "i"})]})
    c.create_image_container("https://x/a.jpg", caption="hi")
    assert s.calls[0][2]["data"]["caption"] == "hi"


def test_reel():
    c, s = client({("POST", "/42/media"): [FakeResp(body={"id": "r"})]})
    assert c.create_reel_container("https://x/v.mp4", "cap", cover_url="https://x/c.jpg") == "r"
    d = s.calls[0][2]["data"]
    assert d["media_type"] == "REELS" and d["share_to_feed"] == "true" and d["cover_url"].endswith("c.jpg")


def test_warten_finished_nach_progress():
    c, _ = client({("GET", "/c1"): [FakeResp(body={"status_code": "IN_PROGRESS"}),
                                    FakeResp(body={"status_code": "FINISHED"})]})
    assert c.wait_until_finished("c1", 60, 1) == "FINISHED"


@pytest.mark.parametrize("st", ["ERROR", "EXPIRED"])
def test_warten_fehler(st):
    c, _ = client({("GET", "/c1"): [FakeResp(body={"status_code": st})]})
    with pytest.raises(ContainerError, match=st):
        c.wait_until_finished("c1", 60, 1)


def test_warten_timeout():
    c, _ = client({("GET", "/c1"): [FakeResp(body={"status_code": "IN_PROGRESS"})]})
    with pytest.raises(ContainerError, match="Zeit"):
        c.wait_until_finished("c1", 3, 1)


def test_publish():
    c, s = client({("POST", "/42/media_publish"): [FakeResp(body={"id": "m9"})]})
    assert c.publish("c1") == "m9"
    assert s.calls[0][2]["data"]["creation_id"] == "c1"


def test_limit():
    c, _ = client({("GET", "/42/content_publishing_limit"): [FakeResp(body={"data": [{"quota_usage": 3}]})]})
    assert c.publishing_limit()["quota_usage"] == 3


def test_refresh():
    c, s = client({("GET", "/refresh_access_token"): [FakeResp(body={"access_token": "NEU", "expires_in": 5})]})
    assert c.refresh_token() == ("NEU", 5)
    assert s.calls[0][2]["params"]["grant_type"] == "ig_refresh_token"
    assert "/v22" not in s.calls[0][1]


def test_media_insights_einzelfehler():
    """Sammelabruf scheitert -> Einzelabrufe, einzelne Fehler bleiben None."""
    ok = FakeResp(body={"data": [{"name": "reach", "values": [{"value": 7}]}]})
    bad = FakeResp(400, {"error": {"message": "metric not supported", "code": 100}})
    c, s = client({("GET", "/m1/insights"): [bad, ok, bad, ok]})
    r = c.media_insights("m1")
    assert r["reach"] == 7 and r["views"] is None and r["likes"] == 7
    assert "reach,views" in s.calls[0][2]["params"]["metric"]


def test_media_insights_sammelabruf_ein_aufruf():
    body = {"data": [{"name": m, "values": [{"value": i}]} for i, m in enumerate(MEDIA_METRICS)]}
    c, s = client({("GET", "/m1/insights"): [FakeResp(body=body)]})
    r = c.media_insights("m1")
    assert len(s.calls) == 1 and r["views"] == 1 and r["shares"] == 5
    assert "ig_reels_avg_watch_time" not in r


def test_media_insights_reel_mit_watch_time():
    """Reels fragen die Wiedergabezeit im selben Sammelabruf mit ab."""
    body = {"data": [{"name": m, "values": [{"value": i}]} for i, m in enumerate(MEDIA_METRICS + REEL_METRICS)]}
    c, s = client({("GET", "/m1/insights"): [FakeResp(body=body)]})
    r = c.media_insights("m1", reel=True)
    assert len(s.calls) == 1 and "ig_reels_avg_watch_time" in s.calls[0][2]["params"]["metric"]
    assert r["ig_reels_avg_watch_time"] == len(MEDIA_METRICS)


def test_account_insights():
    c, _ = client({("GET", "/42"): [FakeResp(body={"followers_count": 10})],
                   ("GET", "/42/insights"): [FakeResp(body={"data": [{"total_value": {"value": 5}}]})]})
    r = c.account_insights()
    assert r["followers_count"] == 10 and r["reach"] == 5


def test_business_discovery_fehler_gibt_none(caplog):
    c, _ = client({("GET", "/42"): [FakeResp(400, {"error": {"message": "nicht erlaubt", "code": 10}})]})
    with caplog.at_level(logging.WARNING):
        assert c.business_discovery("foo") is None
    assert "nicht erlaubt" in caplog.text


def test_business_discovery_ok():
    c, _ = client({("GET", "/42"): [FakeResp(body={"business_discovery": {"followers_count": 5}})]})
    assert c.business_discovery("foo") == {"followers_count": 5}


def test_business_discovery_felder_und_wiederholung_ohne_children():
    c, s = client({("GET", "/42"): [FakeResp(400, {"error": {"message": "children", "code": 100}}),
                                    FakeResp(body={"business_discovery": {"followers_count": 5}})]})
    assert c.business_discovery("foo") == {"followers_count": 5}
    f1, f2 = (x[2]["params"]["fields"] for x in s.calls)
    assert "media_url,thumbnail_url,children{media_url,media_type}" in f1
    assert "children" not in f2 and "thumbnail_url" in f2


def test_business_discovery_fehlende_felder_ok():
    c, _ = client({("GET", "/42"): [FakeResp(body={"business_discovery": {"media": {"data": [{"caption": "x"}]}}})]})
    assert c.business_discovery("foo")["media"]["data"][0] == {"caption": "x"}


def test_publish_5xx_status_finished_dann_wiederholt():
    c, s = client({("POST", "/42/media_publish"): [FakeResp(500, {}), FakeResp(body={"id": "m"})],
                   ("GET", "/c"): [FakeResp(body={"status_code": "FINISHED"})]})
    assert c.publish("c") == "m" and len(s.calls) == 3


def test_publish_5xx_schon_published_kein_zweiter_post():
    c, s = client({("POST", "/42/media_publish"): [FakeResp(500, {})],
                   ("GET", "/c"): [FakeResp(body={"status_code": "PUBLISHED"})],
                   ("GET", "/42/media"): [FakeResp(body={"data": [{"id": "m5"}]})]})
    assert c.publish("c") == "m5"
    assert sum(1 for x in s.calls if x[0] == "POST") == 1


@pytest.mark.parametrize("antwort", [FakeResp(200, {"status_code": "IN_PROGRESS"}), FakeResp(500, {})])
def test_publish_unklar_nicht_wiederholen(antwort):
    c, s = client({("POST", "/42/media_publish"): [FakeResp(503, {})], ("GET", "/c"): [antwort]})
    with pytest.raises(PublishUnklar, match="unklar"):
        c.publish("c")
    assert sum(1 for x in s.calls if x[0] == "POST") == 1


def test_publish_rate_limit_token_nicht_im_fehler():
    err = FakeResp(400, {"error": {"message": f"limit {TOKEN}", "code": 4}})
    c, s = client({("POST", "/42/media_publish"): [err], ("GET", "/c"): [FakeResp(body={"status_code": "FINISHED"})]})
    with pytest.raises(InstagramError) as e:
        c.publish("c")
    assert sum(1 for x in s.calls if x[0] == "POST") == 4 and TOKEN not in str(e.value) and "limit" in str(e.value)


def test_client_fehler_kein_retry():
    c, s = client({("POST", "/42/media_publish"): [FakeResp(400, {"error": {"message": "bad", "code": 100}})]})
    with pytest.raises(InstagramError, match="bad"):
        c.publish("c")
    assert len(s.calls) == 1


def test_me():
    c, _ = client({("GET", "/me"): [FakeResp(body={"username": "u"})]})
    assert c.me()["username"] == "u"


def test_host_ig_token():
    c, s = client({("GET", "/me"): [FakeResp(body={"username": "u"})]})
    c.me()
    assert s.calls[0][1].startswith("https://graph.instagram.com/v27.0/me")


def _fb(routes, **kw):
    s = FakeSession(routes)
    return InstagramClient("EAAFAKE123", "42", session=s, sleep=lambda _: None, **kw), s


def test_host_fb_token_me_und_publish():
    c, s = _fb({("GET", "/42"): [FakeResp(body={"id": "42", "username": "u"})],
                ("POST", "/42/media"): [FakeResp(body={"id": "c1"})]})
    assert c.me()["username"] == "u"
    c.create_image_container("https://x/y.jpg", "t")
    assert s.calls[0][1].startswith("https://graph.facebook.com/v27.0/42")
    assert s.calls[0][2]["params"]["fields"] == "id,username"
    assert s.calls[1][1] == "https://graph.facebook.com/v27.0/42/media"


def test_fb_token_kein_refresh():
    c, s = _fb({})
    with pytest.raises(InstagramError, match="läuft nicht ab"):
        c.refresh_token()
    assert s.calls == []


def test_host_override():
    c, s = _fb({("GET", "/42"): [FakeResp(body={"id": "42"})]}, host="https://example.test/v1/")
    c.me()
    assert s.calls[0][1].startswith("https://example.test/v1/42")
