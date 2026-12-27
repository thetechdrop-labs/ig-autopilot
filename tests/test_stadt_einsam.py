"""Szenenfeld `einsam` (house_front als einzelnes kleines Haus im Wald) ohne Blender."""
import json
import math
import re

import pytest

from .test_stadt_figuren_neu import WELT, bild, fig, film
from .test_stadt_im_bett import stumm
from .test_stadt_nebel import stadt

import stadt_sets  # noqa: E402  (Pfad setzt test_stadt_nebel)

from autopilot import stadt_story  # noqa: E402


def haustuer(figuren=("bruno",), **kw):
    plaetze = ("mitte", "links", "rechts", "hinten")
    return bild(**{"figuren": [fig(n, p) for n, p in zip(figuren, plaetze)], "set": "house_front", "zeit": "nacht", "kamera": "wide",
                   "requisiten": ["door_closed"], "sprecher": None, "einsam": True, **kw})


@pytest.mark.parametrize("kw", [{"set": "square"}, {"set": "forest_edge"}, {"einsam": False}, {"einsam": 1}, {"einsam": "yes"}, {"einsam": None}])
def test_abgelehnt(kw):
    s = {**haustuer(), **kw}
    with pytest.raises(ValueError, match="einsam"):
        stadt.normalisiere(s)
    assert any(f.startswith("szene 3: einsam") for f in stadt_story._pruefe_szene(3, s, WELT))


UMRISS = {"requisiten": ["door_open"], "umriss": "bruno"}
DREI = ("bruno", "mum", "max")
FAELLE = [{}, {"requisiten": ["door_open"]}, UMRISS, {"figuren": ("elder", "bruno"), "requisiten": ["door_open"], "umriss": "elder"},
          {"figuren": ("giant",), "requisiten": ["door_open"], "umriss": "giant"}, {"figuren": DREI, "reihe": True},
          {"figuren": DREI, "weit": True}, {"figuren": DREI, "zuletzt": "mum"}, {"figuren": DREI, "requisiten": []}]
KAMERAS = ("wide", "medium", "close", "low", "high", "over_shoulder", "tracking", "detail")


@pytest.mark.parametrize("kw", FAELLE)
def test_erlaubt(kw):
    s = haustuer(**kw)
    if s["figuren"][0]["id"] == "giant":
        s["requisiten"] = ["door_open"]
    assert stadt.normalisiere(s)["einsam"] is True
    assert stadt_story._pruefe_szene(1, {**s, "satz": "a b"}, WELT) == []


def test_autor_kennt_das_feld_nicht_probe_schon():
    for serie, linie in (("town", "A"), ("emma", "E")):
        prompt = json.dumps(stadt_story._prompt(WELT, stadt_story._plane(linie, [], WELT), []))
        assert not re.search(r"\beinsam\b", prompt + json.dumps(stadt_story.folge_schema(WELT, serie)))
    from probe import bildton_job
    assert "einsam" in bildton_job.SZENE_FELDER


def baue(monkeypatch, name):
    """Set ohne Blender: {Form: [Aufrufe]}."""
    da = {}
    for form in ("wiese", "pflaster", "haus", "kasten", "kegel", "kugel", "punktlicht", "zaun", "busch", "baum", "kette", "huegel", "wolken"):
        monkeypatch.setattr(stadt_sets, form, lambda *a, _f=form, **k: da.setdefault(_f, []).append((a, k)))
    getattr(stadt_sets, "set_" + name)()
    return da


def test_kulisse(monkeypatch):
    normal, allein = baue(monkeypatch, "house_front"), baue(monkeypatch, "house_front_einsam")
    assert not {"zaun", "kette", "pflaster"} & set(allein) and {"zaun", "kette", "pflaster"} <= set(normal)
    assert len(allein["haus"]) == 1 and len(normal["haus"]) == 3
    (x, y, b, h), dach = allein["haus"][0][0][:4], allein["haus"][0][1]["dachh"]
    (x0, y0, b0, h0), dach0 = normal["haus"][0][0][:4], normal["haus"][0][1]["dachh"]
    assert b < 0.8 * b0 and h < h0 and h + dach < h0 + dach0 and y == y0
    assert x - b * 0.2 == pytest.approx(x0 - b0 * 0.2)   # Haustuer an derselben Stelle
    assert not [a for a, _ in allein.get("kegel", []) if a[0][:2] == (2.1, 0.9)]   # Briefkasten
    baeume = [a for a, _ in allein["baum"]]
    assert len(baeume) >= 40
    assert any(bx < -2 and by < 5 for bx, by, *_ in baeume) and any(bx > 2 and by < 5 for bx, by, *_ in baeume)
    assert sum(1 for bx, by, *_ in baeume if by > 5.5 and abs(bx - x) < b) >= 3
    assert min(by for _, by, *_ in baeume) >= 2.8


def kugeln():
    """Huellkugeln (Mitte, Halbmesser) der Baumkronen, wie baum() sie baut."""
    da = []
    with pytest.MonkeyPatch.context() as m:
        for x, y, s, art, *_ in [a for a, _ in baue(m, "house_front_einsam")["baum"]]:
            da += [((x, y, 1.7 * s), 1.0 * s), ((x, y, 2.3 * s), 0.6 * s)] if art == 0 else [((x, y, 1.45 * s), 0.85 * s), ((x, y, 2.2 * s), 0.6 * s)]
    return da


def naehe(a, b, m):
    """Abstand des Punkts m von der Strecke a-b."""
    ab = [q - p for p, q in zip(a, b)]
    t = max(0.0, min(1.0, sum((c - p) * d for c, p, d in zip(m, a, ab)) / sum(d * d for d in ab)))
    return math.dist(m, [p + t * d for p, d in zip(a, ab)])


@pytest.mark.parametrize("kamera", KAMERAS)
@pytest.mark.parametrize("kw", FAELLE)
def test_kein_baum_vor_figuren_und_tuer(monkeypatch, kw, kamera):
    if "umriss" in kw and kamera not in ("wide", "medium"):
        pytest.skip("umriss nur wide und medium")
    s = haustuer(**{**kw, "kamera": kamera})
    try:
        stadt.normalisiere(s)
    except ValueError:
        pytest.skip("Kamera fuer diese Szene nicht erlaubt")
    kronen = kugeln()
    *_, bilder = film(monkeypatch, [s], tempo=False, leute=stumm())
    for b in bilder.values():
        ox = next(o[0][0] for n, o in b["orte"].items() if n == "set_house_front_einsam")
        cam = (b["kamera"][0] - ox, *b["kamera"][1:])
        ziele = [(-0.43 + dx, 2.9, z) for dx in (-0.4, 0.4) for z in (0.3, 1.6)]
        for n, (ort, _, skala) in b["orte"].items():
            if n.startswith(("fig_", "umriss_")):
                ziele += [(ort[0] - ox, ort[1], z * skala[2]) for z in (0.3, 1.1, 2.0)]
        for ziel in ziele:
            for mitte, r in kronen:
                assert naehe(cam, ziel, mitte) > r, (kamera, kw, cam, ziel, mitte)


def test_eigene_welt_und_folgeszene_normal(monkeypatch):
    normal = haustuer()
    del normal["einsam"]
    *_, bilder = film(monkeypatch, [haustuer(), normal], tempo=False, leute=stumm())
    for nr, b in bilder.items():
        welten = {n for n in b["orte"] if n.startswith("set_")}
        assert welten == ({"set_house_front_einsam"} if nr < 20 else {"set_house_front"})


def test_ohne_feld_nur_die_normale_welt(monkeypatch):
    s = haustuer()
    del s["einsam"]
    *_, bilder = film(monkeypatch, [s], tempo=False, leute=stumm())
    assert all("set_house_front_einsam" not in b["orte"] for b in bilder.values())
