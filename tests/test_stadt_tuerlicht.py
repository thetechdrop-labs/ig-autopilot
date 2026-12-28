"""Am einsamen Haus leuchtet die offene Tuer bei Nacht auch ohne Feld umriss; danach ist sie wieder wie bisher (ohne Blender)."""
from types import SimpleNamespace

import pytest

from .stadt_attrappe import laufe
from .test_stadt_nebel import stadt, szene

LEUCHTEND = {"set": "house_front", "zeit": "nacht", "einsam": True, "requisiten": ["door_open"], "figuren": []}


def film(monkeypatch, *kws):
    """Je Szene (Tuerlicht sichtbar, Energie der Haustuerlampe) im letzten Bild."""
    lampe = SimpleNamespace(energy=0.0)

    class Mit:
        def setattr(self, ziel, name, wert, raising=True):
            if name == "sets":
                wert.set_house_front_einsam = lambda: wert.AKT["lichter"].append((lampe, 60, False))
            monkeypatch.setattr(ziel, name, wert, raising=raising)

    liste = [szene(**{**LEUCHTEND, **kw}) for kw in kws]
    job = {"art": "stadt", "fps": 1, "dauer": 2.0 * len(liste), "frames": 2 * len(liste),
           "segs": [{"start": 2.0 * i, "szene": s} for i, s in enumerate(liste)]}
    bilder = laufe(stadt, Mit(), job, nach_bild=lambda: lampe.energy)
    return [("tuerlicht" in bilder[2 * i + 1]["orte"], bilder[2 * i + 1]["mehr"]) for i in range(len(liste))]


def test_leuchtet_ohne_umriss(monkeypatch):
    (an, hell), = film(monkeypatch, {})
    assert an and hell > 0


@pytest.mark.parametrize("danach", [{"einsam": None}, {"zeit": "tag"}, {"zeit": "abend"}, {"requisiten": ["door_closed"]},
                                    {"requisiten": []}])
def test_folgeszene_erbt_nichts(monkeypatch, danach):
    danach = {**LEUCHTEND, **danach}
    if danach["einsam"] is None:
        del danach["einsam"]
    liste = [LEUCHTEND, danach]
    monkeypatch.setitem(globals(), "LEUCHTEND", {})
    erste, zweite = film(monkeypatch, *liste)
    assert erste[0] and not zweite[0]


def test_lampe_nur_mit_leuchtender_tuer_heller(monkeypatch):
    zu = {"requisiten": ["door_closed"]}
    a, b, c = film(monkeypatch, zu, {}, zu)
    assert b[1] == pytest.approx(a[1] * stadt.TUER_LAMPE) and c[1] == a[1]


def test_spiegel_ohne_tuer_kein_schwebendes_licht(monkeypatch):
    bruno = {"id": "bruno", "ausdruck": "neutral", "aktion": "idle", "platz": "mitte"}
    (an, _), = film(monkeypatch, {"figuren": [bruno], "requisiten": ["door_open", "mirror"]})
    assert not an
