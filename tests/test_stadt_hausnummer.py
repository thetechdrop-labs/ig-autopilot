"""A short house number on a closed door gets a big plate, everything else keeps its sign."""
import pytest

from .test_stadt_nebel import stadt_sets as sets  # sets the path to dreid_blender


@pytest.mark.parametrize("text", ["8", "~8", "12"])
def test_kurze_nummer_gross(text):
    ort = sets.aufschrift_ort("door_closed", text)
    assert ort[4] >= 2 * sets.AUFSCHRIFT_ORT["door_closed"][4]
    assert ort[2] + ort[4] / 2 < 2.4 and ort[3] / 2 < 0.36   # inside the door, clear of the knob


@pytest.mark.parametrize("req,text", [("door_closed", "TEST"), ("door_closed", "~TEST HERE"), ("door_open", "8"), ("key", "8"), ("door_closed", "")])
def test_rest_unveraendert(req, text):
    assert sets.aufschrift_ort(req, text) == sets.AUFSCHRIFT_ORT[req]
