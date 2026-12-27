"""A short house number on a closed door gets a big plate, everything else keeps its sign."""
import pytest

from .test_stadt_nebel import stadt, stadt_sets as sets  # sets the path to dreid_blender


@pytest.mark.parametrize("text", ["8", "~8", "12"])
def test_kurze_nummer_gross(text):
    ort = sets.aufschrift_ort("door_closed", text)
    assert ort[4] >= 2 * sets.AUFSCHRIFT_ORT["door_closed"][4]
    assert ort[2] + ort[4] / 2 < 2.4 and ort[3] / 2 < 0.36   # inside the door, clear of the knob


@pytest.mark.parametrize("req,text", [("door_closed", "TEST"), ("door_closed", "~TEST HERE"), ("door_open", "8"), ("key", "8"), ("door_closed", "")])
def test_rest_unveraendert(req, text):
    assert sets.aufschrift_ort(req, text) == sets.AUFSCHRIFT_ORT[req]


def _s(**k):
    return {"set": "house_front", "kamera": "low", "figuren": [{"id": "bruno"}], "aufschrift": {"door_closed": "8"}, **k}


@pytest.mark.parametrize("gier,soll", [(-0.15, -0.36), (0.0, -0.36), (0.12, 0.46), (0.3, 0.46), (-0.37, -0.37), (0.6, 0.6)])
def test_kamera_gibt_die_nummer_frei(gier, soll):
    assert stadt.nummer_frei(_s(), gier) == soll


@pytest.mark.parametrize("anders", [{"set": "kitchen"}, {"kamera": "close"}, {"kamera": "detail"}, {"aufschrift": {}},
                                    {"figuren": []}, {"figuren": [{"id": "bruno"}, {"id": "mum"}]}])
def test_kamera_sonst_unveraendert(anders):
    assert stadt.nummer_frei(_s(**anders), 0.0) == 0.0
