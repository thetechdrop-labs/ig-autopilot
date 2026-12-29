"""Feld `vorn` (eine Figur vorn, die anderen dicht dahinter), Kopfzeile der Liste und Lidlinie, alles ohne Blender."""
import copy
import math
import sys

import pytest

from .stadt_attrappe import bildort
from .test_stadt_bewegung import WELT, bilder, fig, ort, szene
from .test_stadt_block import ROOT, bau  # noqa: F401  (bau ist eine Fixture)
from .test_stadt_nebel import stadt, stadt_sets
from autopilot import stadt_story

sys.path.insert(0, str(ROOT / "probe"))
import bildton_job  # noqa: E402

TEXT = "ABC DEFGHI KLMNOPRST UVWYZ ABC DEFGH"
VIER = [fig("kid", "links"), fig("teen", "mitte"), fig("brother_a", "rechts"), fig("brother_b", "hinten")]


def gruppe(figs=VIER, req=("board", "door_closed"), **kw):
    kw.setdefault("vorn", "kid")
    if "board" in req:
        kw.setdefault("aufschrift", {"board": TEXT})
    return szene(copy.deepcopy(figs), list(req), None, set_="house_front", **kw)


def vorn_meldungen(s):
    return [f for f in stadt_story._pruefe_szene(1, s, WELT) if "vorn" in f]


def gesicht(b, fid):
    """(links, oben, rechts, unten) des Gesichts im Bild."""
    (x, y, z), _, (g, _, _) = ort(b, "block_" + fid)
    p = [bildort(stadt, b, (x + q * 0.5 * g, y - 0.45 * g, z + h * g)) for q in (-1, 1) for h in (1.2, 1.95)]
    return min(a for a, _ in p), min(c for _, c in p), max(a for a, _ in p), max(c for _, c in p)


def kopf_mit_haar(b, fid):
    (x, y, z), _, (g, _, _) = ort(b, "block_" + fid)
    p = [bildort(stadt, b, (x + q * stadt.NAH_HALB * g, y - 0.45 * g, z + h * g)) for q in (-1, 1) for h in (1.1, stadt.OBEN[fid])]
    return min(a for a, _ in p), min(c for _, c in p), max(a for a, _ in p), max(c for _, c in p)


def tafel(b, s):
    o, _, sk = ort(b, "req_board")
    _, _, _, breit, hoch, _ = stadt_sets.AUFSCHRIFT_ORT["board"]
    p = [bildort(stadt, b, (o[0] + q * breit / 2 * sk[0], o[1], o[2] + h * hoch / 2 * sk[2])) for q in (-1, 1) for h in (-1, 1)]
    return min(a for a, _ in p), min(c for _, c in p), max(a for a, _ in p), max(c for _, c in p)


@pytest.mark.parametrize("kamera", ["medium", "low"])
def test_vier_gesichter_frei_und_tafel_deutlich_groesser(monkeypatch, bau, kamera):
    alt = bilder(monkeypatch, {k: v for k, v in gruppe(kamera=kamera).items() if k != "vorn"})[3]
    neu = bilder(monkeypatch, gruppe(kamera=kamera))[3]
    gesichter = {f["id"]: gesicht(neu, f["id"]) for f in VIER}
    for name, (a, b, c, d) in gesichter.items():
        assert 0 <= a and c <= 1 and 0.25 <= b and d <= 1, (name, gesichter[name])
    kind = kopf_mit_haar(neu, "kid")
    for name, g in gesichter.items():
        for anderer, h in ([("kid", kind)] + list(gesichter.items())):
            if anderer != name and name != "kid":
                assert min(g[2], h[2]) - max(g[0], h[0]) <= 0.005 or min(g[3], h[3]) - max(g[1], h[1]) <= 0.005, (name, anderer)
    brett = tafel(neu, None)
    assert 0 <= brett[0] and brett[2] <= 1 and 0.2 <= brett[1]
    assert all(brett[3] <= g[1] for g in gesichter.values()), "Tafel ueber den Koepfen"
    verhaeltnis = (brett[3] - brett[1]) / (tafel(alt, None)[3] - tafel(alt, None)[1])
    print("Tafelschrift alt/neu", round(tafel(alt, None)[3] - tafel(alt, None)[1], 3), round(brett[3] - brett[1], 3), round(verhaeltnis, 2))
    assert verhaeltnis >= 1.6
    assert ort(neu, "block_kid")[0][1] < min(ort(neu, "block_" + f["id"])[0][1] for f in VIER[1:])   # das Kind vorn
    assert abs(ort(neu, "block_kid")[0][0] % 200) < 1e-6 or abs(ort(neu, "block_kid")[0][0] % 200 - 200) < 1e-6


@pytest.mark.parametrize("anzahl", [3, 4])
def test_vorn_ohne_tafel_gruppe_groesser_und_im_bild(monkeypatch, bau, anzahl):
    figs = VIER[:anzahl]
    mit_tafel = bilder(monkeypatch, gruppe(figs))[3]
    neu = bilder(monkeypatch, gruppe(figs, ("door_closed",)))[3]
    for f in figs:
        a, b, c, d = gesicht(neu, f["id"])
        assert 0 <= a and c <= 1 and 0.2 <= b and d <= 1, f["id"]
    breite = lambda bild: gesicht(bild, "kid")[2] - gesicht(bild, "kid")[0]
    assert breite(neu) > 1.05 * breite(mit_tafel)   # ohne Tafel rueckt die Gruppe naeher


@pytest.mark.parametrize("s", [
    gruppe(vorn="mother"), gruppe(VIER[:2]), gruppe(stil=None), gruppe(reihe=True), gruppe(kamera="wide"), gruppe(menge=True),
    gruppe(zuletzt="teen"), gruppe(vorn=["kid"]),
])
def test_vorn_fehler_in_beiden_pruefungen(s):
    assert vorn_meldungen(s)
    with pytest.raises(ValueError):
        stadt.normalisiere(s)


def test_vorn_gueltig_und_im_bildauftrag():
    assert not vorn_meldungen(gruppe()) and stadt.normalisiere(gruppe())["vorn"] == "kid"
    assert "vorn" in bildton_job.SZENE_FELDER


def test_liste_mit_aufschrift_deckt_die_kopfzeile_und_sonst_nichts(monkeypatch):
    kaesten = []
    monkeypatch.setattr(stadt_sets, "kasten", lambda pos, mass, *a, **k: kaesten.append((pos, mass)))
    stadt_sets.req_list()
    linien = kaesten[1:]
    _, y, z, _, h, _ = stadt_sets.AUFSCHRIFT_ORT["list"]
    unten, oben, vorn = z - h / 2, z + h / 2, y - 0.0125   # so dick ist das Schild
    zeilen = sorted({round(p[2], 3) for p, _ in linien}, reverse=True)
    for (px, py, pz), (b, t, hh) in linien:
        verdeckt = pz - hh / 2 >= unten and pz + hh / 2 <= oben
        if round(pz, 3) == zeilen[0]:
            assert verdeckt and vorn < py - t / 2, "Kopfzeile ganz unter dem Schild"
        else:
            assert pz + hh / 2 <= unten, "die uebrigen Zeilen bleiben frei"


def test_lehrerin_hat_eine_lidlinie():
    import stadt_figuren
    assert stadt_figuren.LIDLINIE == ("teacher",)


@pytest.mark.parametrize("eintrag", [
    {"art": "gehen", "wer": "teen", "ab": None, "ziel": "rahmen"}, {"art": "sitz", "wer": "teen", "ab": None},
    {"art": "tuer", "wer": None, "ab": None, "ziel": "knall", "stoss": "teen"},
])
def test_vorn_nie_mit_figuren_die_ihren_platz_verlassen(eintrag):
    s = gruppe(bewegung=[eintrag])
    assert any("nicht zusammen mit vorn" in f for f in stadt.bew.fehler(s))
    assert any("nicht zusammen mit vorn" in f for f in stadt_story._pruefe_szene(1, s, WELT))
    with pytest.raises(ValueError):
        stadt.normalisiere(s)


@pytest.mark.parametrize("abstand", [0.05, 0.1, 0.15])
def test_zwei_mimikwechsel_kurz_hintereinander_bei_geschlossenem_auge(abstand):
    s = {"bewegung": [{"art": "mimik", "wer": "kid", "ausdruck": a, "t0": t} for a, t in (("sad", 1.0), ("scared", 1.0 + abstand))]}
    lauf = [stadt.bew.mimik(s, "kid", "neutral", 1 + n / 30) for n in range(20)]
    for (a, lid_a), (b, lid_b) in zip(lauf, lauf[1:]):
        if a != b:
            assert max(lid_a or 0, lid_b or 0) >= 0.85


def test_mimikwechsel_blinzelt_kurz():
    s = {"bewegung": [{"art": "mimik", "wer": "kid", "ausdruck": "sad", "t0": 1.0}]}
    zu = [t / 100 for t in range(90, 160) if (stadt.bew.mimik(s, "kid", "neutral", t / 100)[1] or 0) > 0]
    assert 0.14 <= zu[-1] - zu[0] <= 0.19
    assert stadt.bew.mimik(s, "kid", "neutral", 1.23)[1] == pytest.approx(1.0, abs=0.06) and math.isclose(stadt.bew.DAUER, 0.45)


def test_zeigen_nach_vorn_pfoten_ueber_dem_kopf_und_gross(monkeypatch, bau):
    """Die hintere Reihe steht so hoch, dass die zeigenden Pfoten ueber dem Haar der vorderen Figur liegen."""
    hinten = ("teen", "brother_a", "brother_b")
    zeigen = [{"art": "arm", "wer": w, "ziel": "zeigen", "auf": "kid", "ab": None} for w in hinten]
    ohne = bilder(monkeypatch, gruppe(req=("door_closed",)))[3]
    b = bilder(monkeypatch, gruppe(req=("door_closed",), bewegung=zeigen))[3]
    haar = kopf_mit_haar(b, "kid")[1]
    for w in hinten:
        (x, y, z), _, (g, _, _) = ort(b, "block_" + w)
        a, oben, c, unten = gesicht(b, w)
        assert 0 <= a and c <= 1 and 0.2 <= oben and unten < haar, w
        assert bildort(stadt, b, (x, y - 0.5 * g, z + 0.85 * g))[1] < haar, w   # Unterkante der Pfote
    breite = lambda bild: gesicht(bild, "kid")[2] - gesicht(bild, "kid")[0]
    print("Gesicht vorn", round(breite(ohne), 3), round(breite(b), 3))
    assert breite(b) > 0.8 * breite(ohne)


def test_zeigen_nach_vorn_aussen_schraeg_hinab_mit_abstand(monkeypatch, bau):
    """Links und rechts zeigen die Pfoten schraeg hinab neben das Haar, die Mitte (genau dahinter) darueber."""
    ziele = []
    echt = stadt.bew.arm_punkt
    monkeypatch.setattr(stadt.bew, "arm_punkt", lambda *a: ziele.append((a, echt(*a))) or echt(*a))
    zeigen = [{"art": "arm", "wer": w, "ziel": "zeigen", "auf": "kid", "ab": None} for w in ("teen", "brother_a", "brother_b")]
    b = bilder(monkeypatch, gruppe(req=("door_closed",), bewegung=zeigen))[3]
    kind = kopf_mit_haar(b, "kid")
    p = [q for a, q in ziele if a[0] == "zeigen"][:3]
    bild = []
    for w, q in zip(("teen", "brother_a", "brother_b"), p):
        (x, y, z), _, (g, _, _) = ort(b, "block_" + w)
        bild.append(bildort(stadt, b, (x + q[0] * g, y + q[1] * g, z + q[2] * g)))
    print("Pfoten", bild, "Kopf", kind)
    links, rechts = sorted(u for u, _ in bild[:2])
    assert links < kind[0] + 0.005 and rechts > kind[2] - 0.005 and rechts - links > 0.25
    assert p[0][2] < 0.6 and p[1][2] < 0.6 and p[2][2] > 0.6   # Schulter 0.96
