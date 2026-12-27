"""Szenenfeld `naeher`: die Silhouette kommt langsam auf die Kamera zu, ohne Blender."""
import pytest

from .stadt_attrappe import bildort, laufe
from .test_stadt_nebel import stadt
from .test_stadt_umriss import WELT, stadt_story, tuer


@pytest.mark.parametrize("s", [{**tuer(), "naeher": False}, {**tuer(), "naeher": 1}, {**tuer(), "naeher": "ja"},
                               {**tuer(), "naeher": None}, {k: v for k, v in {**tuer(), "naeher": True}.items() if k != "umriss"}])
def test_abgelehnt(s):
    with pytest.raises(ValueError, match="naeher"):
        stadt.normalisiere(s)
    fehler = stadt_story._pruefe_szene(3, {**s, "satz": "a b"}, WELT)
    assert any(f.startswith("szene 3: naeher") for f in fehler), fehler


def test_erlaubt():
    s = {**tuer(), "naeher": True, "satz": "a b"}
    assert stadt.normalisiere(s)["naeher"] is True and stadt_story._pruefe_szene(1, s, WELT) == []
    assert "naeher" not in stadt.normalisiere(tuer())
    from probe import bildton_job
    assert "naeher" in bildton_job.SZENE_FELDER


def test_ohne_das_feld_steht_die_silhouette():
    s = {**stadt.normalisiere(tuer(andere="mum")), "t0": 0.0, "t1": 6.0}
    assert stadt.stellung(s, 0, 0.0, False) == stadt.stellung(s, 0, 6.0, False)


def film(monkeypatch, s, tempo):
    job = {"art": "stadt", "fps": 5, "dauer": 6.0, "frames": 30, "segs": [{"start": 0.0, "szene": s}],
           **({"tempo": {"max_s": 2.6, "erster_s": 1.4, "fahrt": 1.0, "ruhe": 1.0}} if tempo else {})}
    with monkeypatch.context() as m:
        return laufe(stadt, m, job)


@pytest.mark.parametrize("tempo", [False, True])
@pytest.mark.parametrize("kamera", stadt.UMRISS_KAMERAS)
@pytest.mark.parametrize("wer,andere", [("bruno", None), ("bruno", "mum"), ("mayor", "mum"), ("pup_a", "mayor"), ("giant", None)])
def test_kommt_naeher(monkeypatch, wer, andere, kamera, tempo):
    bilder = film(monkeypatch, {**tuer(wer, andere, kamera=kamera), "naeher": True}, tempo)
    hoehen, tueren = [], []
    for nr, b in sorted(bilder.items()):
        ort, _, (g, *_) = b["orte"]["umriss_" + wer]
        kopf = bildort(stadt, b, (ort[0], ort[1], stadt.OBEN[wer] * g))
        fuss = bildort(stadt, b, ort)
        assert 0.0 <= kopf[1] < fuss[1] <= 1.0, nr
        hoehen.append(fuss[1] - kopf[1])
        d, _, (_, _, sz) = b["orte"]["req_door_open"]
        unten, oben = bildort(stadt, b, d), bildort(stadt, b, (d[0], d[1], 2.48 * sz))
        tueren.append(unten[1] - oben[1])
        assert abs(fuss[0] - unten[0]) < 0.08, (nr, fuss[0], unten[0])   # mittig vor der Tuer
        if andere:   # die zweite Figur bleibt frei
            o2, _, (g2, *_) = b["orte"]["fig_" + andere]
            rechts = bildort(stadt, b, (o2[0] + stadt.HALB[andere] * g2, o2[1], stadt.KOPF_Z * g2))[0]
            links = bildort(stadt, b, (ort[0] - stadt.HALB[wer] * g, ort[1], stadt.KOPF_Z * g))[0]
            assert links >= rechts, (nr, rechts, links)
        gang = [e for e in b["bewegt"] if e[0] == wer and e[3] == "walk"]
        assert len(gang) == 1 and gang[0][2] == pytest.approx(nr / 5 * stadt.NAEHER_GANG)
    assert 1.4 <= hoehen[-1] / hoehen[0] <= 1.65, hoehen[-1] / hoehen[0]
    assert all(b >= a * 0.995 for a, b in zip(hoehen, hoehen[1:]))   # stetig groesser
    assert min(tueren) >= tueren[0] * 0.99, "die Kamera zieht auf"
