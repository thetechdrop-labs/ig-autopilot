"""Szenenfeld `nummer_dann` ohne Blender: die Hausnummer an der geschlossenen Tuer wechselt mitten in der Szene."""
import json

import pytest

from .test_stadt_nebel import stadt, szene
from .stadt_attrappe import laufe

from autopilot import dreid, reel, stadt_stimme, stadt_story  # noqa: E402

FPS, SEK = 10, 4


def tuer(**kw):
    return szene(**{"requisiten": ["door_closed"], "aufschrift": {"door_closed": "7"}, "nummer_dann": {"text": "~8", "ab": 0.5}, **kw})


FALSCH = [{"nummer_dann": w} for w in (True, None, "8", {}, {"text": "8"}, {"ab": 0.5}, {"text": "8", "ab": 1.0}, {"text": "8", "ab": 0},
                                       {"text": "8", "ab": True}, {"text": "8", "ab": float("nan")}, {"text": "800", "ab": 0.5},
                                       {"text": "", "ab": 0.5}, {"text": "~", "ab": 0.5}, {"text": 8, "ab": 0.5}, {"text": "8", "ab": 0.5, "x": 1})]
FALSCH += [{"aufschrift": {}}, {"aufschrift": {"door_closed": "KEEP OUT"}}, {"aufschrift": None},
           {"requisiten": ["key"], "aufschrift": {"key": "7"}}]


@pytest.mark.parametrize("kw", FALSCH)
def test_falsches_feld_wird_abgelehnt(kw):
    with pytest.raises(ValueError, match="nummer_dann"):
        stadt.normalisiere(tuer(**kw))
    fehler = stadt_story._pruefe_szene(3, tuer(**kw), stadt_story.lade_welt())
    assert any(f.startswith("szene 3: nummer_dann") for f in fehler), fehler


def test_gueltiges_feld():
    assert stadt.normalisiere(tuer())["nummer_dann"] == {"text": "~8", "ab": 0.5}
    assert not [f for f in stadt_story._pruefe_szene(1, tuer(), stadt_story.lade_welt()) if "nummer_dann" in f]
    ohne = tuer()
    del ohne["nummer_dann"]
    assert "nummer_dann" not in stadt.normalisiere(ohne)
    assert stadt_story._aufschriften(tuer()) == ["7", "~8"]   # auch der zweite Text wird geprueft


def test_je_bild_genau_ein_schild_und_die_kamera_bleibt(monkeypatch):
    def film(s):
        job = {"fps": FPS, "dauer": float(SEK), "frames": SEK * FPS, "segs": [{"start": 0.0, "szene": s}]}
        with monkeypatch.context() as m:
            return laufe(stadt, m, job)
    ohne = tuer()
    del ohne["nummer_dann"]
    mit, alt = film(tuer()), film(ohne)
    schilder = [sorted(n for n in mit[nr]["orte"] if n.startswith("schrift")) for nr in range(SEK * FPS)]
    assert schilder == [["schrift0"]] * 20 + [["schrift1"]] * 20
    assert [mit[n]["kamera"] for n in mit] == [alt[n]["kamera"] for n in alt]


def test_feld_kommt_bis_in_den_auftrag_und_die_stimme_bleibt(monkeypatch, tmp_path):
    folge = {"serie": "town", "folge": 1, "titel": "t", "szenen": [{**tuer(), "satz": "a b"}]}
    monkeypatch.setattr(dreid, "rms_kurve", lambda wav: [])
    segs = [{**s, "start": 0.0, "dauer": float(SEK)} for s in reel.stadt_segmente(folge)]
    job = dreid.job_aus("stadt", segs, float(SEK), tmp_path / "v.wav", {}, {"render_fps": FPS, "aufloesung": [108, 192], "samples": 1},
                        tmp_path, "eevee", folge)
    assert stadt.szenen_liste(json.loads(json.dumps(job)))[0]["nummer_dann"] == {"text": "~8", "ab": 0.5}
    ohne = {"serie": "town", "szenen": [{"satz": "a b"}]}
    assert stadt_stimme.pruefsumme({"serie": "town", "szenen": [{"satz": "a b", "nummer_dann": {"text": "8", "ab": 0.5}}]}) == stadt_stimme.pruefsumme(ohne)
