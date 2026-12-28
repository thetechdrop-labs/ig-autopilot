"""Szenenfeld `im_bett` (eine Figur lehnt im Bett von set_bedroom) ohne Blender."""
import json
import math
import re
from types import SimpleNamespace as N

import pytest

from .test_stadt_figuren_neu import Teil, bild, fig, film, nachbau
from .test_stadt_nebel import stadt
from .stadt_attrappe import Ding

import stadt_figuren  # noqa: E402  (Pfad setzt test_stadt_nebel)

from autopilot import stadt_story  # noqa: E402

WELT = stadt_story.lade_welt()
KAMERAS = ["wide", "medium", "close", "low"]
NORMAL = sorted(set(stadt.FIGUREN) - {"giant", "doll"})   # doll ist starr: nie im Bett (test_stadt_puppen)


def bett(wer="bruno", andere=(), **kw):
    figuren = [fig(wer, "rechts")] + [fig(n, p) for n, p in zip(andere, ("mitte", "links"))]
    return bild(**{"figuren": figuren, "set": "bedroom", "kamera": "medium", "im_bett": wer, **kw})


# ---------- Regeln ----------
@pytest.mark.parametrize("kw", [
    {"set": "kitchen"}, {"set": "square"}, {"im_bett": "nobody"}, {"im_bett": "emma"}, {"im_bett": None}, {"im_bett": ["bruno"]},
    *({"figuren": [fig("bruno", aktion=a)]} for a in ("walk", "hold", "turn_away", "look_down", "look_up")),
    *({"kamera": k} for k in ("over_shoulder", "tracking", "detail", "above", "high")),
    {"figuren": [fig("bruno"), fig("mum", "links"), fig("emma"), fig("max")]}, {"figuren": [fig("bruno"), fig("mum", aktion="walk")]},
    {"figuren": [fig("bruno"), fig("mum"), fig("max")], "reihe": True}, {"requisiten": ["mirror"]}, {"requisiten": ["sofa"]},
    {"handlungen": [{"art": "husten", "wer": "bruno", "t0": 1.0, "t1": 2.0}]}, {"requisiten": ["box", "lantern"], "auf": "box"},
    {"menge": True}, {"alle_laternen": True}, {"requisiten": ["collar"], "aufschrift": {"collar": ["a", "b"]}},
    {"figuren": [fig("bruno"), fig("mum")], "zuletzt": "bruno"}])
def test_abgelehnt(kw):
    s = {**bett(), **kw}
    with pytest.raises(ValueError):
        stadt.normalisiere(s)
    fehler = stadt_story._pruefe_szene(3, s, WELT)
    assert any(f.startswith("szene 3: ") and ("im_bett" in f or "auf " in f) for f in fehler), fehler


def test_giant_nie_im_bett():
    with pytest.raises(ValueError):
        stadt.normalisiere(bett("giant"))
    assert any("im_bett" in f for f in stadt_story._pruefe_szene(1, bett("giant"), WELT))


@pytest.mark.parametrize("kw", [
    {}, {"andere": ["mum", "max"]}, {"schlaeft": ["bruno"]}, {"sprecher": "bruno"}, {"requisiten": ["lantern", "box", "door_open"]},
    {"andere": ["mum"], "zuletzt": "mum"}, {"wer": "mayor", "figuren": [fig("mayor", aktion="talk")]},
    {"figuren": [fig("bruno", aktion="look_down")], "schlaeft": ["bruno"]}])
def test_erlaubt(kw):
    s = bett(**kw)
    assert stadt.normalisiere(s)["im_bett"] == s["im_bett"]
    assert stadt_story._pruefe_szene(1, {**s, "satz": "a b"}, WELT) == []


def test_ohne_feld_unveraendert_und_autor_kennt_es_nicht():
    assert "im_bett" not in stadt.normalisiere(bild([fig("bruno")], set="bedroom"))
    for serie, linie in (("town", "A"), ("emma", "E")):
        prompt = json.dumps(stadt_story._prompt(WELT, stadt_story._plane(linie, [], WELT), []))
        assert not re.search(r"\bim_bett\b", prompt + json.dumps(stadt_story.folge_schema(WELT, serie)))
    from probe import bildton_job
    assert "im_bett" in bildton_job.SZENE_FELDER


# ---------- Geometrie ----------
def dreh(p, rot):
    """Euler XYZ wie in Blender: erst um x, dann y, dann z."""
    x, y, z = p
    a, b, c = rot
    y, z = y * math.cos(a) - z * math.sin(a), y * math.sin(a) + z * math.cos(a)
    x, z = x * math.cos(b) + z * math.sin(b), -x * math.sin(b) + z * math.cos(b)
    return x * math.cos(c) - y * math.sin(c), x * math.sin(c) + y * math.cos(c), z


def stelle(p, ort, rot, skala):
    return tuple(a + b for a, b in zip(dreh([q * s for q, s in zip(p, skala)], rot), ort))


def punkte(t, halter):
    """Weltpunkte auf der Huelle eines Teils."""
    achsen = getattr(t, "achsen", (0.0, 0.0, 0.0))
    kugel = [(math.sin(u) * math.cos(v), math.sin(u) * math.sin(v), math.cos(u))
             for u in (k * math.pi / 6 for k in range(7)) for v in (k * math.pi / 6 for k in range(12))]
    for q in kugel:
        p, o = stelle([a * b for a, b in zip(q, achsen)], t.location, t.rotation_euler, t.scale), t.parent
        while isinstance(o, Teil):
            p, o = stelle(p, o.location, o.rotation_euler, o.scale), o.parent
        yield stelle(p, *halter)


def unter(t, ahnen):
    while isinstance(t, Teil):
        if any(t is a for a in ahnen):
            return True
        t = t.parent
    return False


def stumm():
    """Figuren ohne Formen, auch fuer schlafende Szenen."""
    return N(bewege=lambda *a, **k: None, lidschlag=stadt_figuren.lidschlag, schlafstriche=lambda f: [],
             baue_figur=lambda n, w=None, farbe=None: {"name": n, "gr": stadt.GROESSE[n], "wurzel": Ding()})


def echte_figuren(monkeypatch):
    """stadt_figuren mit nachgebauten Grundformen: (Teile, gebaute Figuren)."""
    teile, gebaut = nachbau(monkeypatch), {}
    for name, masse in (("kugel", lambda a: a[1]), ("halbkugel", lambda a: a[1]), ("kasten", lambda a: [x / 2 for x in a[1]]),
                        ("kegel", lambda a: (max(a[1], (a + (None,) * 5)[4] or 0),) * 2 + (a[2] / 2,)),
                        ("bogen", lambda a: (a[1], a[1], a[2]))):
        def neu(*a, _alt=getattr(stadt_figuren, name), _masse=masse, **kw):
            t = _alt(*a, **kw)
            t.achsen = tuple(_masse(a))
            return t
        monkeypatch.setattr(stadt_figuren, name, neu)
    baue = stadt_figuren.baue_figur

    def merke(name, wurzel=None, farbe=None):
        gebaut[name] = baue(name, wurzel, farbe)
        return gebaut[name]
    monkeypatch.setattr(stadt_figuren, "baue_figur", merke)
    monkeypatch.setattr(stadt_figuren.stadt_sets, "OPTIK", {"rund": False, "glas": False})
    return teile, gebaut


@pytest.mark.parametrize("schlaf", [False, True])
@pytest.mark.parametrize("wer", NORMAL)
def test_liegt_richtig(monkeypatch, wer, schlaf):
    """Kopf ueber der Decke, Beine darunter und im Bett, nichts durch Kopfteil oder Wand."""
    teile, gebaut = echte_figuren(monkeypatch)
    s = bett(wer, figuren=[fig(wer, aktion="talk")], sprecher=None if schlaf else wer, **({"schlaeft": [wer]} if schlaf else {}))
    _, _, bilder = film(monkeypatch, [s], sekunden=1.0, leute=stadt_figuren)
    f, halter = gebaut[wer], bilder[max(bilder)]["orte"]["fig_" + wer]
    kopf = beine = 0
    for t in teile:
        if t.parent is None or unter(t, [f["schwanz"]] if f["schwanz"] else []):
            continue
        alle = list(punkte(t, halter))
        for x, y, z in alle:
            assert y < stadt.BETT_WAND + 0.03, (wer, y, z)
            assert not (y > stadt.BETT_KOPFTEIL[0] and z < stadt.BETT_KOPFTEIL[1] and 0.75 < x < 3.45), (wer, x, y, z)
        if unter(t, [f["kopf"]]):
            kopf += 1
            assert min(p[2] for p in alle) > stadt.BETT_DECKE, (wer, t.location, min(p[2] for p in alle))
        if unter(t, f["beine"]):
            beine += 1
            assert max(p[2] for p in alle) < stadt.BETT_DECKE, (wer, max(p[2] for p in alle))
            assert all(0.825 < x < 3.375 and stadt.BETT_FUSS < y < 3.4 for x, y, _ in alle), (wer, min(p[1] for p in alle))
    assert kopf >= 5 and beine >= 4
    assert halter[1][0] == -stadt.BETT_KIPP and 25 <= math.degrees(stadt.BETT_KIPP) <= 40
    if f["schwanz"]:
        assert f["schwanz"].scale[0] < 0.01


def test_danach_steht_sie_wieder(monkeypatch):
    _, gebaut = echte_figuren(monkeypatch)
    _, _, bilder = film(monkeypatch, [bett("bruno"), bild([fig("bruno")], set="bedroom")], sekunden=1.0, leute=stadt_figuren)
    f = gebaut["bruno"]
    ort, rot, _ = bilder[max(bilder)]["orte"]["fig_bruno"]
    assert rot[0] == 0 and ort[2] == 0.0 and tuple(f["schwanz"].scale) == (1.0, 1.0, 1.0)
    assert all(tuple(b.scale) == (1.0, 1.0, 1.0) and b.rotation_euler[0] == 0.0 for b in f["beine"])


# ---------- Bild ----------
def kamera(b):
    return b["kamera"], tuple(a + c for a, c in zip(b["kamera"], b["blick"])), b["linse"], b["ziel_f"]


def kinn_frei(b, name):
    """Hoehe des Sehstrahls zum Kinn an der vorderen Deckenkante."""
    ort, rot, skala = b["orte"]["fig_" + name]
    k = stelle((0, -0.55, 0.3), (0, 0, 1.06), (stadt.BETT_KIPP - stadt.BETT_KOPF, 0, 0), (1, 1, 1))
    p, c = stelle(k, ort, rot, skala), b["kamera"]
    return c[2] + (p[2] - c[2]) * (stadt.BETT_FUSS - c[1]) / (p[1] - c[1])


def gesicht(b, name, im_bett):
    """(x, y, Radius) des Gesichts; x, y als Anteil des Bilds, Radius als Anteil der Bildhoehe."""
    ort, rot, skala = b["orte"]["fig_" + name]
    g = skala[0]
    if im_bett:   # Kopfmitte: Halsgelenk bei 1,06, darueber 0,52 entlang dem aufgerichteten Kopf
        k = stelle((0, 0, 0.52), (0, 0, 1.06), (stadt.BETT_KIPP - stadt.BETT_KOPF, 0, 0), (1, 1, 1))
        p = stelle(k, ort, rot, skala)
    else:
        p = (ort[0], ort[1], ort[2] + stadt.KOPF_Z * g)
    cp, ziel, linse, ziel_f = kamera(b)
    x, y = stadt.bildpunkt(cp, ziel, linse, ziel_f, p)
    return x, y, stadt.GESICHT * g * linse / 36.0 / stadt.tiefe(cp, ziel, p)


BESETZUNG = [("bruno", []), ("mayor", []), ("bruno", ["mum"]), ("mayor", ["pup_a"]), ("bruno", ["mayor", "mum"]),
             ("mayor", ["teacher", "shopkeeper"]), ("pup_b", ["max", "emma"])]


@pytest.mark.parametrize("schlaf", [False, True])
@pytest.mark.parametrize("kam", KAMERAS)
@pytest.mark.parametrize("wer, andere", BESETZUNG)
def test_im_bild(monkeypatch, wer, andere, kam, schlaf):
    s = bett(wer, andere, kamera=kam, sprecher=None if schlaf else wer, **({"schlaeft": [wer]} if schlaf else {}))
    for tempo in (True, False):
        _, einst, bilder = film(monkeypatch, [s, s], sekunden=6.0, fps=4, tempo=tempo, leute=stumm())
        nah = gruppe = 0
        for nr, b in bilder.items():
            e = einst[stadt.index_bei(einst, nr / 4)] if einst else {"fokus": None}
            x, y, r = gesicht(b, wer, True)
            assert stadt.GESICHT_OBEN <= y - r and y + r <= 1.0 and 0.0 <= x - r / stadt.BREITE and x + r / stadt.BREITE <= 1.0, (nr, e, x, y, r)
            if e["fokus"] is not None or kam == "close":
                nah += 1
                assert e["fokus"] in (None, 0)   # ein Schnitt aufs Gesicht geht nur ins Bett
            else:
                gruppe += 1
            assert kinn_frei(b, wer) > stadt.BETT_DECKE, (nr, kinn_frei(b, wer))
            koepfe = [(x, y, r)] + [gesicht(b, n, False) for n in andere]
            for k, (ax, ay, ar) in enumerate(koepfe):
                for bx, by, br in koepfe[:k]:
                    assert math.hypot((ax - bx) * stadt.BREITE, ay - by) >= ar + br, (nr, k, koepfe)
            if e["fokus"] is None and kam != "close":   # Bett und Stehende zusammen, ganz im Bild
                for n in andere:
                    ort, _, skala = b["orte"]["fig_" + n]
                    for dx in (-1, 1):
                        for z in (0.0, stadt.OBEN[n]):
                            p = (ort[0] + dx * stadt.HALB[n] * skala[0], ort[1], z * skala[0])
                            px, py = stadt.bildpunkt(*kamera(b), p)
                            assert 0.0 <= px <= 1.0 and 0.27 <= py <= 1.0, (nr, n, px, py)
                    assert ort[2] == 0.0 and ort[0] < stadt.BETT_KANTE
        assert nah or gruppe
        if kam != "close":
            assert gruppe and (nah or not tempo)


@pytest.mark.parametrize("andere", [[], ["mum"]])
@pytest.mark.parametrize("kam", ["wide", "medium", "low"])
def test_dinge_im_bild_und_nicht_im_bett(monkeypatch, andere, kam):
    s = bett("bruno", andere, kamera=kam, requisiten=["lantern", "box", "photo", "door_open"], aufschrift={"box": "seven"})
    _, _, bilder = film(monkeypatch, [s])
    for b in bilder.values():
        for r in s["requisiten"]:
            (x, y, z), _, skala = b["orte"]["req_" + r]
            assert not (stadt.BETT_KANTE - 0.2 < x < 3.6 and 1.0 < y < 3.45), (r, x, y)
            hb, h = (0.5, 2.5) if r == "door_open" else (stadt.MASSE[r][0] * skala[0], stadt.MASSE[r][2] * skala[0])
            for dx in (-hb, hb):
                for dz in (0.0, h):
                    px, py = stadt.bildpunkt(*kamera(b), (x + dx, y, z + dz))
                    assert 0.0 <= px <= 1.0 and 0.0 <= py <= 1.0, (r, px, py)


@pytest.mark.parametrize("kam", ["wide", "medium", "low"])
@pytest.mark.parametrize("wer, andere", BESETZUNG)
def test_bild_bleibt_im_zimmer(monkeypatch, wer, andere, kam):
    """Unter dem Bildrand ist nie das Ende des Bodens (_raum: y -10,5) zu sehen."""
    _, _, bilder = film(monkeypatch, [bett(wer, andere, kamera=kam)] * 2, sekunden=6.0, fps=4, leute=stumm())
    for nr, b in bilder.items():
        cp, ziel, linse, ziel_f = kamera(b)
        if cp[1] > -10.5:
            continue
        assert stadt.bildpunkt(cp, ziel, linse, ziel_f, (cp[0], -10.5, 0.0))[1] >= 1.0, (nr, cp)


def test_stehende_haelt_die_laterne(monkeypatch):
    s = bett("bruno", figuren=[fig("bruno"), fig("mum", "links", "hold")], requisiten=["lantern", "cake"])
    _, _, bilder = film(monkeypatch, [s])
    for b in bilder.values():
        assert b["orte"]["req_lantern"][0][2] == pytest.approx(0.73 * stadt.GROESSE["mum"])
        assert b["orte"]["req_cake"][0][1] < 1.0


def test_sprecher_im_bett_bewegt_den_mund(monkeypatch):
    _, _, bilder = film(monkeypatch, [bett("bruno", ["mum"], sprecher="bruno")])
    assert all({z[0]: z[4] for z in b["bewegt"]} == {"bruno": True, "mum": False} for b in bilder.values())


@pytest.mark.parametrize("kam", KAMERAS)
def test_zuletzt_eine_stehende(monkeypatch, kam):
    s = bett("bruno", ["mum"], kamera=kam, zuletzt="mum", sprecher="bruno")
    _, einst, bilder = film(monkeypatch, [s, s], sekunden=6.0, fps=4)
    for nr, b in bilder.items():
        e = einst[stadt.index_bei(einst, nr / 4)]
        assert "fig_bruno" in b["orte"] and ("fig_mum" in b["orte"]) is (e["fokus"] is None)
        if e["fokus"] is None:
            x, y, r = gesicht(b, "mum", False)
            assert 0.0 < x < 1.0 and stadt.GESICHT_OBEN <= y - r and y + r < 1.0
    assert {e["fokus"] for e in einst} == {None, 0}
