"""Rechte-Erkennung des Instagram-Clients: Code 100 (Objekt gelöscht, Meta-Text "missing permissions") ist kein Rechtefehler."""
import pytest

from autopilot.instagram import AntwortUnklar, InstagramClient, InstagramError
from .fakes import FakeResp, FakeSession

GELOESCHT = ("Unsupported get request. Object with ID 'w1' does not exist, cannot be loaded due to missing permissions, "
             "or does not support this operation")


def test_code_100_ist_nie_ein_rechtefehler_auch_mit_permission_im_text():
    e = InstagramError(GELOESCHT, status=400, code=100)
    assert InstagramClient.recht_fehlt(e) is False and InstagramClient.objekt_weg(e) is True
    assert InstagramClient.recht_fehlt(InstagramError("(#100) permission", status=400, code=100)) is False


@pytest.mark.parametrize("code", [10, 200, 210, 299])
def test_echte_rechtecodes_bleiben_rechtefehler(code):
    e = InstagramError("irgendwas", status=400, code=code)
    assert InstagramClient.recht_fehlt(e) is True and InstagramClient.objekt_weg(e) is False


@pytest.mark.parametrize("code", [1, 4, 190, 199, 300, None])
def test_andere_codes_ohne_permission_im_text_sind_kein_rechtefehler(code):
    assert InstagramClient.recht_fehlt(InstagramError("kaputt", status=500, code=code)) is False


def test_permission_im_text_ohne_code_100_gilt_wie_bisher():
    assert InstagramClient.recht_fehlt(InstagramError("Application does not have permission", status=400, code=None)) is True
    assert InstagramClient.recht_fehlt(ValueError("permission")) is False
    assert InstagramClient.recht_fehlt(AntwortUnklar("unklar", status=500, code=None)) is False


def test_echter_client_liest_code_100_aus_dem_fehlerkoerper():
    s = FakeSession({("GET", "/w1/comments"): [FakeResp(400, {"error": {"message": GELOESCHT, "code": 100}})]})
    c = InstagramClient("EAAFAKE", "42", session=s, sleep=lambda _: None)
    with pytest.raises(InstagramError) as ex:
        c.kommentare("w1")
    assert ex.value.code == 100 and not c.recht_fehlt(ex.value) and c.objekt_weg(ex.value)
