"""Kamera "above" (Aufsicht auf den Platz) ohne Blender: Feldpruefung, Ausschnitt, Schnitt, Kulisse nur bei Bedarf."""
import hashlib
import json
import math
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from autopilot import stadt_story

from .stadt_attrappe import laufe
from .test_stadt_nebel import WELT, stadt, stadt_sets

ALLE_AN = {"tonwert": True, "licht": "ohne_linking", "nah": True}   # Light Linking braucht echte Sammlungen
TEMPO = {"max_s": 2.6, "erster_s": 1.4, "fahrt": 1.0, "ruhe": 1.8}


def fig(wer="bruno", aktion="idle", platz="mitte"):
    return {"id": wer, "ausdruck": "neutral", "aktion": aktion, "platz": platz}


def szene(*figuren, **kw):
    return {"set": "square", "zeit": "nacht", "figuren": list(figuren), "menge": False, "requisiten": [], "kamera": "medium",
            "sprecher": None, **kw}


def oben(*figuren, **kw):
    return szene(*figuren, kamera="above", **kw)


def job(szenen, dauer=4):
    fps = 2
    return {"art": "stadt", "fps": fps, "dauer": float(dauer * len(szenen)), "frames": dauer * len(szenen) * fps, "tempo": TEMPO,
            "optik": ALLE_AN, "segs": [{"start": float(k * dauer), "szene": s} for k, s in enumerate(szenen)]}


class Mit:
    """monkeypatch, das der Attrappe die Kulissen der Aufsicht gibt, jedes Licht einzeln anlegt und die Lichter merkt."""

    def __init__(self, mp):
        self.mp, self.lichter, self.gebaut = mp, {}, []

    def setattr(self, ziel, name, wert, raising=True):
        if name == "_sammlung":   # Laternenlicht haengt in der Sammlung seiner Requisite
            echt = wert

            def wert(*args):
                col, w = echt(*args)
                col.objects = MagicMock()
                return col, w
        if name == "figuren":
            wert.schlafstriche = lambda f: []
        if name == "sets":
            wert.aufsicht_kulisse = lambda: self.gebaut.append("stadt")
            wert.aufsicht_fenster = lambda: self.gebaut.append("fenster")
        if name == "bpy":
            def licht(n, art):
                self.lichter[n] = SimpleNamespace(energy=0.0, art=art)
                return self.lichter[n]
            wert.data.lights.new = licht
        self.mp.setattr(ziel, name, wert, raising=raising)


def film(monkeypatch, szenen):
    mit = Mit(monkeypatch)
    bilder = laufe(stadt, mit, job(szenen), nach_bild=lambda: {n: round(d.energy, 4) for n, d in mit.lichter.items()})
    return bilder, mit


# ---------- Felder ----------
def test_above_mit_winkel_und_fenster():
    n = stadt.normalisiere(oben(fig(aktion="hold")))
    assert (n["kamera"], n["winkel"]) == ("above", 52.0) and "fenster_offen" not in n
    assert [stadt.normalisiere(oben(winkel=w))["winkel"] for w in (10, 58, 90, "x", True)] == [45.0, 58.0, 60.0, 52.0, 52.0]
    assert stadt.normalisiere(oben(fenster_offen=True))["fenster_offen"] is True


FALSCH = [{"set": "street"}, {"figuren": [fig(), fig("mum")]}, {"figuren": [fig()], "sprecher": "bruno"},
          {"requisiten": ["mirror"]}, {"requisiten": ["collar"], "aufschrift": {"collar": ["Max"]}}]


@pytest.mark.parametrize("kw", FALSCH)
def test_above_faellt_auf_high_zurueck(kw):
    n = stadt.normalisiere({**oben(), **kw})
    assert n["kamera"] == "high" and "winkel" not in n


@pytest.mark.parametrize("kw", FALSCH)
def test_pruefung_lehnt_above_ab(kw):
    assert [f for f in stadt_story._pruefe_szene(1, {**oben(), "satz": "Quiet.", **kw}, WELT) if "above" in f]


def test_pruefung_der_neuen_felder():
    def fehler(s):
        return [f for f in stadt_story._pruefe_szene(1, {"satz": "Quiet.", **s}, WELT) if any(w in f for w in ("above", "winkel", "fenster_offen", "kamera"))]
    assert not fehler(oben()) and not fehler(oben(fig(aktion="hold"), winkel=60, fenster_offen=True))
    for s in (oben(winkel=44), oben(winkel="52"), oben(fenster_offen=1), szene(winkel=50), szene(fenster_offen=True)):
        assert fehler(s), s
    assert "above" in WELT["werte"]["kamera"]


def test_ohne_die_felder_bleibt_die_szene_gleich():
    n = stadt.normalisiere(szene(fig(), winkel=60, fenster_offen=True))
    assert n == stadt.normalisiere(szene(fig())) and not {"winkel", "fenster_offen"} & set(n)


# ---------- Schnitt und Ausschnitt ----------
def test_eine_einstellung_ohne_nahaufnahme():
    szenen, einst = stadt.regie(job([szene(fig()), oben(fig(aktion="hold"), requisiten=["gift"]), szene(fig())], dauer=6))
    e = [x for x in einst if x["szene"] == 1]
    assert len(e) == 1 and (e[0]["t0"], e[0]["t1"]) == (6.0, 12.0) and e[0]["fokus"] is None
    assert e[0]["rahmen"]["linse"] == stadt.AUFSICHT_LINSE and e[0]["rahmen"]["gier"] == 0.0
    assert len([x for x in einst if x["szene"] == 0]) > 1


def boden(b, x, y):
    """Bildpunkt (Anteil) -> Punkt auf dem Boden z = 0."""
    cp, f, linse = b["kamera"], b["blick"], b["linse"]
    lang = math.hypot(*f)
    f = [v / lang for v in f]
    q = math.hypot(f[0], f[1])
    r = (f[1] / q, -f[0] / q, 0.0)
    o = (r[1] * f[2], -r[0] * f[2], r[0] * f[1] - r[1] * f[0])
    d = [f[k] + (x - 0.5) * stadt.BREITE * 36 / linse * r[k] + (b["ziel_f"] - y) * 36 / linse * o[k] for k in range(3)]
    assert d[2] < 0
    return cp[0] - cp[2] / d[2] * d[0], cp[1] - cp[2] / d[2] * d[1]


@pytest.mark.parametrize("kw", [{}, {"winkel": 45}, {"winkel": 60}, {"fenster_offen": True}])
def test_ecken_auf_dem_boden_und_bruno_klein_ueber_den_untertiteln(monkeypatch, kw):
    bilder, _ = film(monkeypatch, [oben(fig(aktion="hold"), requisiten=["gift"], **kw)])
    x0, x1, y0, y1 = stadt_sets.AUFSICHT_PFLASTER
    for b in bilder.values():
        for x, y in ((0, 0), (1, 0), (0, 1), (1, 1)):
            px, py = boden(b, x, y)
            assert x0 < px < x1 and y0 < py < y1, (x, y, px, py)
        winkel = math.degrees(math.atan2(-b["blick"][2], math.hypot(*b["blick"][:2])))
        assert kw.get("winkel", 52) - 2.5 <= winkel <= kw.get("winkel", 52) + 2.5
        if kw.get("fenster_offen"):
            continue
        ecken = [stadt.bildpunkt(b["kamera"], tuple(p + q for p, q in zip(b["kamera"], b["blick"])), b["linse"], b["ziel_f"], (dx, dy, z))
                 for dx in (-0.8, 0.8) for dy in (-0.55, 0.55) for z in (0.0, 2.15)]
        ys = [p[1] for p in ecken]
        assert 0.3 < min(ys) and max(ys) < 0.62 and 0.07 < max(ys) - min(ys) < 0.13


def test_geschenk_verdeckt_das_gesicht_nicht(monkeypatch):
    bilder, _ = film(monkeypatch, [oben(fig(aktion="hold"), requisiten=["gift"])])
    b = bilder[3]
    ort, _, skala = b["orte"]["req_gift"]
    assert skala == (stadt.AUFSICHT_GROSS,) * 3
    bruno = b["orte"]["fig_bruno"][0]

    def flaeche(mitte, hx, hy, z0, z1):
        ziel = tuple(p + q for p, q in zip(b["kamera"], b["blick"]))
        p = [stadt.bildpunkt(b["kamera"], ziel, b["linse"], b["ziel_f"], (mitte[0] + x, mitte[1] + y, z))
             for x in (-hx, hx) for y in (-hy, hy) for z in (z0, z1)]
        return min(q[0] for q in p), min(q[1] for q in p), max(q[0] for q in p), max(q[1] for q in p)
    hx, hy, hz = (m * skala[0] for m in stadt.MASSE["gift"])
    g = flaeche(ort, hx, hy, ort[2], ort[2] + hz)
    # Gesicht: vordere Scheibe des Kopfs
    k = flaeche((bruno[0], bruno[1] - stadt.GESICHT), stadt.GESICHT * 0.8, 0.0, stadt.KOPF_Z - 0.4, stadt.KOPF_Z + 0.4)
    ueber = max(0.0, min(g[2], k[2]) - max(g[0], k[0])) * max(0.0, min(g[3], k[3]) - max(g[1], k[1]))
    assert ueber / ((k[2] - k[0]) * (k[3] - k[1])) < 0.3


def test_laternenkreis_steht_frei():
    orte = stadt_sets.ring_orte()
    assert len(orte) == stadt_sets.AUFSICHT_RING[3]
    for x, y in orte:
        assert not [k for k in stadt.HINDERNISSE["square"] if k[0] <= x <= k[1] and k[2] <= y <= k[3]], (x, y)
        assert math.hypot(x, y) > 1.5


# ---------- Film ----------
def test_kulisse_und_scheinwerfer_nur_in_above(monkeypatch):
    bilder, mit = film(monkeypatch, [szene(fig()), oben(requisiten=["lantern"]), oben(fig(aktion="hold"), requisiten=["gift"]),
                                     oben(fenster_offen=True), szene(fig())])
    assert mit.gebaut == ["stadt", "fenster"]
    for nr, b in bilder.items():
        k = nr // 8
        assert ("aufsicht" in b["orte"]) == (k in (1, 2, 3)) and ("aufsicht_fenster" in b["orte"]) == (k == 3), nr
        assert (b["mehr"]["aufsicht"] > 0) == (k in (1, 2, 3)), nr
        if k == 1:
            assert "req_lantern" not in b["orte"] and b["schaerfe"][0] is True
        if k == 2:
            assert b["orte"]["req_gift"][2] == (stadt.AUFSICHT_GROSS,) * 3
    assert bilder[0]["mehr"]["sonne"] == bilder[39]["mehr"]["sonne"] > bilder[8]["mehr"]["sonne"] > 0


# Ein Film ohne above ueber alle anderen Kameras. Die Pruefsumme stammt aus dem Stand vor der Aufsicht (Commit d52e035).
BISHER = [
    szene(fig("bruno", "talk"), kamera="close", sprecher="bruno"),
    szene(fig("bruno", "hold"), requisiten=["gift", "lantern"], aufschrift={"gift": "TEST"}),
    szene(fig("bruno", "hold"), kamera="high", requisiten=["gift"]),
    szene(kamera="high", requisiten=["lantern"]),
    szene(fig(), fig("mum", "walk", "links"), kamera="wide", menge=True, schlaeft=["mum", "menge"]),
    szene(fig("bruno", "walk"), set="street", kamera="tracking", zeit="abend"),
    szene(fig("mayor", "look_up"), kamera="low", zeit="tag"),
    szene(fig(), fig("emma", "talk", "rechts"), set="kitchen", kamera="over_shoulder", requisiten=["cup"], sprecher="emma"),
    szene(kamera="detail", requisiten=["bell"]),
    szene(fig(), set="bedroom", requisiten=["mirror"]),
]
PRUEFSUMME = "46c4db4e40bf1615"


def rund(x):
    if isinstance(x, float):
        return round(x, 4) + 0.0
    if isinstance(x, dict):
        return {str(k): rund(v) for k, v in sorted(x.items())}
    return [rund(v) for v in x] if isinstance(x, (list, tuple)) else x


def pruefsumme(bilder):
    return hashlib.sha256(json.dumps(rund(bilder), sort_keys=True).encode()).hexdigest()[:16]


def test_film_ohne_above_wie_vorher(monkeypatch):
    bilder, mit = film(monkeypatch, BISHER)
    assert not mit.gebaut and "aufsicht" not in mit.lichter
    assert pruefsumme(bilder) == PRUEFSUMME
