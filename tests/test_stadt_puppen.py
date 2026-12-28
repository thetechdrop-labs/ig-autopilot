"""Stoffpuppen: Figur doll in vier Fassungen, Gruppe, Vogelscheuche, Haltestelle und ihre Abweisungen (ohne Blender)."""
import math
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from .stadt_attrappe import bildort, laufe
from .test_stadt_bewegung import FPS, SATZ, WELT, e, fig, szene
from .test_stadt_block import Teil
from .test_stadt_nebel import stadt, stadt_sets  # noqa: F401

import stadt_puppen as puppen  # noqa: E402

from autopilot import stadt_story  # noqa: E402


@pytest.fixture
def bau(monkeypatch):
    """stadt_sets-Grundformen als merkende Teile; figuren: doll echt, alle anderen leer."""
    teile = []

    def teil(pos, eltern, rot=None, skala=None, farbe=None):
        teile.append(Teil(pos, eltern, rot, skala, None, farbe))
        return teile[-1]
    monkeypatch.setattr(stadt_sets, "leer", lambda pos, eltern=None, rot=None, skala=None: teil(pos, eltern, rot, skala))
    for name in ("kugel", "halbkugel", "kasten"):
        monkeypatch.setattr(stadt_sets, name, lambda pos, g, farbe, *a, **k: teil(pos, k.get("eltern"), farbe=farbe))
    monkeypatch.setattr(stadt_sets, "kegel", lambda pos, r, h, farbe, *a, **k: teil(pos, k.get("eltern"), farbe=farbe))
    monkeypatch.setattr(stadt_sets, "strang", lambda a, b, r, farbe, eltern=None: teil(a, eltern, farbe=farbe))
    monkeypatch.setattr(stadt_sets, "bpy", MagicMock())
    monkeypatch.setattr(stadt_sets, "AKT", {"col": MagicMock()})

    def baue(name, wurzel=None, farbe=None):
        if name == "doll":
            f = puppen.baue(None)
            gebaut.append(f)
            return f
        return {"name": name, "gr": stadt.GROESSE[name], "wurzel": Teil((0, 0, 0)), "lt": 0.0}
    bewegt, gebaut = [], []
    leute = SimpleNamespace(baue_figur=baue, bewege=lambda f, *a, **k: bewegt.append(f["name"]),
                            lidschlag=__import__("stadt_figuren").lidschlag)
    return SimpleNamespace(teile=teile, leute=leute, bewegt=bewegt, gebaut=gebaut)


def rund(figs, set_="square", **kw):
    s = szene(figs, kw.pop("req", []), None, set_=set_, stil=None)
    return {**s, **kw}


def lauf(monkeypatch, bau, *szenen, schau=None):
    job = {"art": "stadt", "fps": FPS, "aufloesung": [720, 1280], "samples": 4, "engine": "BLENDER_EEVEE_NEXT", "dauer": 3.0 * len(szenen),
           "frames": 3 * FPS * len(szenen), "rms": [0.8], "rms_hz": 60, "design": {}, "ausgabe": "x",
           "segs": [{"start": 3.0 * i, "dauer": 3.0, "szene": s} for i, s in enumerate(szenen)]}
    return laufe(stadt, monkeypatch, job, leute=bau.leute, nach_bild=schau)


def im_bild(bild, punkt, rand=0.0):
    x, y = bildort(stadt, bild, punkt)
    return -rand <= x <= 1 + rand and -rand <= y <= 1 + rand


DOLL = fig("doll", "mitte")


# ---------- Figur ----------
@pytest.mark.parametrize("fassung", puppen.FASSUNGEN)
def test_jede_fassung_zeigt_nur_sich_und_bleibt_starr(monkeypatch, bau, fassung):
    orte = []

    def schau():
        f = bau.gebaut[0]
        orte.append([(tuple(o.location), o.hide_render) for t, _ in f["fassungen"].values() for o in t])
        return {n: all(not o.hide_render for o in t) for n, (t, _) in f["fassungen"].items()}
    bilder = lauf(monkeypatch, bau, rund([DOLL], puppe=fassung), schau=schau)
    assert bilder[0]["mehr"] == {n: n == fassung for n in puppen.FASSUNGEN}
    assert all(o == orte[0] for o in orte) and "doll" not in bau.bewegt
    assert len({bilder[n]["orte"]["fig_doll"] for n in bilder}) == 1


def test_fassungen_sind_verschieden_und_das_gesicht_bleibt_frei():
    farben = [puppen.KLEIDER[n][:4] for n in puppen.FASSUNGEN]
    assert len({f[0] for f in farben}) == len({f[2] for f in farben}) == len({f[3] for f in farben}) == 4
    for sx in (-1, 1):   # Knopfaugen liegen vor dem Kopf
        assert puppen._vorn(sx * 0.18, 1.65)[1] < -0.4


def test_wegdrehen_und_fassungswechsel_im_selben_film(monkeypatch, bau):
    a = rund([fig("doll", aktion="turn_away")], puppe="alt")
    bilder = lauf(monkeypatch, bau, a, rund([DOLL], puppe="kind"), schau=lambda: [n for n, (t, _) in bau.gebaut[0]["fassungen"].items()
                                                                                if not t[0].hide_render])
    assert len(bau.gebaut) == 1 and bilder[0]["mehr"] == ["alt"] and bilder[3 * FPS]["mehr"] == ["kind"]
    assert abs(bilder[0]["orte"]["fig_doll"][1][2]) > 2.0


# ---------- Gruppe ----------
@pytest.mark.parametrize("set_", [n for n in puppen.PUPPEN_SETS if n != "school"])
@pytest.mark.parametrize("gier", (-0.55, 0.0, 0.55))
def test_gruppe_findet_platz_hinten(set_, gier):
    orte = puppen.gruppe_orte(12, set_, gier, stadt.HINDERNISSE[set_])
    assert len(orte) == 12
    for x, y in orte:
        assert y >= 2.3 and -x * math.sin(gier) + y * math.cos(gier) >= 1.0
    assert min(math.dist(a, b) for a in orte for b in orte if a != b) > 0.55


def test_gruppe_verschieden_gekleidet():
    k = [puppen.gruppe_kleidung(i) for i in range(12)]
    assert len(set(k)) == 12 and all(a[0] != b[0] and a[1] != b[1] for a, b in zip(k, k[1:]))


@pytest.mark.parametrize("set_", puppen.PUPPEN_SETS)
@pytest.mark.parametrize("n", (3, 12))
def test_gruppe_im_bild_und_nie_vor_figur_oder_aufschrift(monkeypatch, bau, set_, n):
    s = rund([fig("bruno", "links"), fig("emma", "rechts", "hold")], set_=set_, req=["letter"], puppen=n, aufschrift={"letter": "HELLO"})
    bilder = lauf(monkeypatch, bau, s)
    for b in bilder.values():
        da = {k: v for k, v in b["orte"].items() if k.startswith("puppen_")}
        assert len(da) == n
    assert "puppen_" not in str(sorted(lauf(monkeypatch, bau, rund([fig("bruno")], set_=set_))[0]["orte"]))


def test_raeumen_blendet_nur_die_puppe_davor_aus():
    davor, dahinter, daneben = (SimpleNamespace(hide_render=False) for _ in range(3))
    bild = lambda p: (0.5 + p[0] * 0.2, 0.5 - p[2] * 0.1, 8 + p[1], 0.15)   # noqa: E731
    puppen.raeumen([(davor, (0, -2, 0), 0.8), (dahinter, (0, 3, 0), 0.8), (daneben, (4, -2, 0), 0.8)],
                   [((0, 0, 1.4), 0.8, 1.2)], bild)
    assert (davor.hide_render, dahinter.hide_render, daneben.hide_render) == (True, False, False)


# ---------- Scheuche und Haltestelle ----------
def koepfe_frei(bild, namen):
    for n in namen:
        ort, _, skala = bild["orte"]["fig_" + n]
        for dz in (1.05, 2.1):
            assert im_bild(bild, (ort[0], ort[1], ort[2] + dz * skala[0])), (n, dz)


@pytest.mark.parametrize("set_", puppen.SCHEUCHE_SETS)
@pytest.mark.parametrize("kamera", ("wide", "medium", "low"))
def test_scheuche_ganz_im_bild_und_figur_schaut_hin(monkeypatch, bau, set_, kamera):
    s = rund([fig("bruno", aktion="look_up")], set_=set_, scheuche=True, kamera=kamera)
    b = lauf(monkeypatch, bau, s)[0]
    name = next(k for k in b["orte"] if k.startswith("scheuche_"))
    (x, y, _), _, (g, _, _) = b["orte"][name]
    assert g > 1.0 and im_bild(b, (x, y, 3.1)) and im_bild(b, (x, y, 0.0))
    assert x > b["orte"]["fig_bruno"][0][0] + 1.2 and y > b["orte"]["fig_bruno"][0][1]
    assert b["orte"]["fig_bruno"][1][2] > 0.3
    koepfe_frei(b, ["bruno"])


@pytest.mark.parametrize("set_", puppen.HALT_SETS)
@pytest.mark.parametrize("an", puppen.HALT_ARTEN)
def test_haltestelle_mit_puppe_und_zweiter_figur(monkeypatch, bau, set_, an):
    s = rund([DOLL, fig("bruno", "links")], set_=set_, bus_stop=True, an_haltestelle=an, puppe="frau", zeit="abend")
    b = lauf(monkeypatch, bau, s)[0]
    koepfe_frei(b, ["doll", "bruno"])
    puppe_, bruno = b["orte"]["fig_doll"], b["orte"]["fig_bruno"]
    assert puppe_[0][0] - bruno[0][0] > 1.0 and (puppe_[0][2] != 0.0) == (an == "sitzt")
    name = next(k for k in b["orte"] if k.startswith("halt_"))
    (x, y, _), (_, _, g), _ = b["orte"][name]
    for dx, z in ((-0.85, 2.95), (puppen.MAST_U + 0.28, 2.75), (0.0, 0.0)):
        assert im_bild(b, (x + dx * math.cos(g), y + dx * math.sin(g), z)), (dx, z)
    beine = bau.gebaut[0]["fassungen"]["frau"][1]
    assert all(bool(x_.rotation_euler and x_.rotation_euler[0]) == (an == "sitzt") for x_ in beine)


def test_lampe_nur_abends_und_nachts():
    assert puppen.LAMPE_W["tag"] == 0 and 0 < puppen.LAMPE_W["abend"] < puppen.LAMPE_W["nacht"]


# ---------- Abweisungen ----------
def voll(**kw):
    return rund([fig("doll")], **kw)


FALSCH = [
    rund([fig("doll", ausdruck="happy")]),
    rund([fig("doll", aktion="talk")]),
    rund([fig("doll", aktion="walk")]),
    voll(sprecher="doll"),
    voll(blinzelt="doll"),
    voll(schlaeft=["doll"]),
    rund([{**fig("doll"), "schaut": "bruno"}, fig("bruno", "links")]),
    voll(stil="block"),
    rund([DOLL], set_="bedroom", bewegung=[e("sitz", "doll")]),
    voll(puppe="clown"),
    rund([fig("bruno")], puppe="alt"),
    voll(puppe={"doll": "alt"}),
    voll(puppen=2),
    voll(puppen=13),
    voll(puppen="five"),
    voll(puppen=True),
    voll(puppen=4.5),
    voll(puppen=4, menge=True),
    rund([fig("bruno")], set_="kitchen", puppen=4),
    voll(puppen=4, reihe=True),
    voll(puppen=4, req=["mirror"]),
    voll(puppen=4, req=["sofa"]),
    voll(puppen=4, umriss="doll"),
    voll(puppen=4, stil="block"),
    rund([fig("bruno")], set_="square", scheuche=True),
    rund([fig("bruno")], set_="hilltop", scheuche="yes"),
    rund([fig("bruno")], set_="forest_edge", bus_stop=True),
    rund([fig("bruno")], set_="hilltop", bus_stop=True),
    rund([fig("bruno")], set_="street", bus_stop=True),
    voll(puppen=4, kamera="wide", req=["door_closed"]),
    voll(puppen=4, kamera="wide", set="square", figuren=[fig("bruno"), fig("mum", "links"), fig("emma", "rechts")], reihe=True),
    rund([fig("bruno")], bus_stop=True, an_haltestelle="sitzt"),
    voll(an_haltestelle="steht"),
    voll(bus_stop=True, an_haltestelle="liegt"),
    voll(bus_stop=True, scheuche=True),
    voll(bus_stop=True, req=["door_closed"]),
    rund([fig("doll"), fig("bruno", "links"), fig("emma", "rechts")], bus_stop=True),
]


@pytest.mark.parametrize("s", FALSCH, ids=range(len(FALSCH)))
def test_unvereinbares_wird_in_beiden_pruefungen_abgewiesen(s):
    with pytest.raises(ValueError):
        stadt.normalisiere(s)
    fehler = stadt_story._pruefe_szene(1, s, WELT)
    assert any(w in f for f in fehler for w in ("doll", "puppe", "scheuche", "bus_stop", "an_haltestelle"))


def test_ohne_die_neuen_felder_keine_neuen_eintraege():
    s = stadt.normalisiere(rund([fig("bruno")]))
    assert not set(puppen.FELDER) & set(s) and puppen.fehler(rund([fig("bruno")], req=["sofa"])) == []


@pytest.mark.parametrize("set_", puppen.PUPPEN_SETS)
def test_gruppe_ist_in_der_totalen_zu_sehen(monkeypatch, bau, set_):
    b = lauf(monkeypatch, bau, rund([fig("bruno")], set_=set_, puppen=8, kamera="wide"))[0]
    if set_ == "school":
        punkte = [(x, y, 1.1) for x, y, _ in puppen.WEIT_SCHUL_ORTE[:8]]
    else:
        punkte = [(v[0][0], v[0][1], v[0][2] + 1.58 * puppen.GRUPPE_GR) for k, v in b["orte"].items() if k.startswith("puppe")]
    sicht = sum(im_bild(b, p) for p in punkte)
    print(set_, sicht, "von", len(punkte))
    assert sicht >= 5


# ---------- Nachbesserung: Totale, Platte, Scheuche, Strasse ----------
def gesicht_frei(b, ort, gr, koepfe_):
    """Augen und Mund der Puppe im Bild und von keinem naeheren Kopf verdeckt. koepfe_ = [(x, y, z Kopfmitte, Halbmesser)]."""
    cp, ziel = b["kamera"], tuple(a + c for a, c in zip(b["kamera"], b["blick"]))
    for dx, z in ((-0.2, 1.65), (0.2, 1.65), (0.0, 1.35)):
        p = (ort[0] + dx * gr, ort[1] - 0.4 * gr, ort[2] + z * gr)
        px, py = bildort(stadt, b, p)
        if not (0 <= px <= 1 and 0.2 <= py <= 1):
            return False
        for x, y, hz, r in koepfe_:
            if (x, y) == (ort[0], ort[1]) or math.dist(cp, (x, y, hz)) > math.dist(cp, p) - 0.3:
                continue
            qx, qy = bildort(stadt, b, (x, y, hz))
            m = b["linse"] / 36.0 / stadt.tiefe(cp, ziel, (x, y, hz))
            if ((px - qx) * 0.5625 / (r * m)) ** 2 + ((py - qy) / (1.1 * r * m)) ** 2 < 1:
                return False
    return True


@pytest.mark.parametrize("set_", puppen.PUPPEN_SETS)
@pytest.mark.parametrize("n", (3, 8, 12))
@pytest.mark.parametrize("figs", ([], ["mitte"], ["rechts"], ["rechts", "links"]), ids=("leer", "mitte", "rechts", "zwei"))
def test_totale_mit_gruppe(monkeypatch, bau, set_, n, figs):
    wer = ["bruno", "emma"][:len(figs)]
    s = rund([fig(w, p) for w, p in zip(wer, figs)], set_=set_, puppen=n, kamera="wide")
    bilder = lauf(monkeypatch, bau, s)
    b = bilder[0]
    assert sum(k.startswith("puppen_") for k in b["orte"]) == n   # keine ausgeblendet
    if set_ == "school":
        gr, orte = puppen.SCHUL_GR, [(x, y, 0.15) for x, y, _ in puppen.WEIT_SCHUL_ORTE[:n]]
    else:
        gr, orte = puppen.GRUPPE_GR, [(x, y, 0.0) for x, y in puppen.weit_orte(n)]
    koepfe_ = [(x, y, z + 1.65 * gr, 0.52 * gr) for x, y, z in orte]
    seiten = []
    for w in wer:
        ort, _, skala = b["orte"]["fig_" + w]
        g = skala[0]
        hoch = bildort(stadt, b, ort)[1] - bildort(stadt, b, (ort[0], ort[1], 2.15 * g))[1]
        assert hoch <= 1 / 3 and im_bild(b, ort) and im_bild(b, (ort[0], ort[1], 2.15 * g))
        seiten.append(ort[0])
        koepfe_.append((ort[0], ort[1], 1.3 * g, 0.8 * g))
    if len(figs) == 1:
        assert (seiten[0] > 0) == (figs[0] == "rechts") and abs(seiten[0]) > 1.0
    if len(figs) == 2:
        assert seiten[0] > 1.0 and seiten[1] < -1.0   # bruno steht auf platz rechts
    frei = sum(gesicht_frei(b, o, gr, koepfe_) for o in orte)
    assert frei == n if not figs else frei >= math.ceil(2 * n / 3), (frei, n)


@pytest.mark.parametrize("set_", [x for x in puppen.PUPPEN_SETS if x != "school"])
def test_totale_plaetze_frei_von_festen_dingen(set_):
    for n in range(3, 13):
        for x, y in puppen.weit_orte(n):
            assert not any(x0 < x < x1 and y0 < y < y1 for x0, x1, y0, y1 in stadt.HINDERNISSE[set_]), (n, x, y)


def test_totale_mit_tempo_bleibt_stehen(monkeypatch, bau):
    s = rund([fig("bruno")], puppen=9, kamera="wide")
    job = {"art": "stadt", "fps": FPS, "aufloesung": [720, 1280], "samples": 4, "engine": "BLENDER_EEVEE_NEXT", "dauer": 6.0, "frames": 6 * FPS,
           "rms": [0.8], "rms_hz": 60, "design": {}, "ausgabe": "x", "tempo": {}, "segs": [{"start": 0.0, "dauer": 6.0, "szene": s}]}
    b = laufe(stadt, monkeypatch, job, leute=bau.leute)
    assert len({(x["kamera"], x["blick"], x["linse"], x["ziel_f"]) for x in b.values()}) == 1


def test_platte_nicht_heller_als_das_pflaster():
    hell = lambda f: sum(int(f[i:i + 2], 16) for i in (1, 3, 5))   # noqa: E731
    assert hell(puppen.PLATTE) < hell("#E9D3AE") - 60


def test_scheuche_traegt_nur_den_strohhut(bau):
    blau = puppen.KLEIDER["mann"][3]
    puppen._baue_scheuche(stadt_sets, Teil((0, 0, 0)))
    farben = [t.farbe for t in bau.teile]
    assert blau not in farben and "#E5C158" in farben
    bau.teile.clear()
    puppen.puppe(stadt_sets, None, "mann")
    assert blau in [t.farbe for t in bau.teile]


def test_bus_stop_nicht_auf_der_strasse():
    assert puppen.HALT_SETS == ("house_front", "square")
