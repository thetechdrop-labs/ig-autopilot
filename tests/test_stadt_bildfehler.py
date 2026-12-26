"""Drei Bildfehler ohne Blender: Podest-Figur in Nahaufnahmen, Kerzenlicht am Kopf, Schwanz aus einem Stueck."""
import math
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from . import test_stadt_nebel as nb  # nachgebautes bpy, setzt den Pfad zu dreid_blender
from .test_stadt_nebel import stadt, stadt_sets, szene
from .test_stadt_optik import bau

import stadt_figuren  # noqa: E402


def fig(fid, platz, aktion="idle"):
    return {"id": fid, "ausdruck": "neutral", "aktion": aktion, "platz": platz}


DREI = [fig("mayor", "links"), fig("emma", "rechts"), fig("max", "hinten")]
VIER = [fig("bruno", "links"), fig("mum", "rechts"), fig("max", "hinten"), fig("teacher", "mitte")]


def gruppe(figuren, **kw):
    return szene(set="square", figuren=figuren, kamera="wide", menge=True, **kw)


def auftrag(szenen, sekunden=8.0, **kw):
    segs = [{"start": k * sekunden, "dauer": sekunden, "szene": s,
             "woerter": [["w", k * sekunden + 0.4 * n, k * sekunden + 0.4 * n + 0.3] for n in range(int(sekunden / 0.4))]}
            for k, s in enumerate(szenen)]
    return {"fps": 10, "dauer": sekunden * len(szenen), "segs": segs, "tempo": {"max_s": 2.6}, **kw}


def einstellungen(szenen):
    """(Szene, Stellung, Einstellung) je Einstellung des Films."""
    liste, einst = stadt.regie(auftrag(szenen))
    for e in einst:
        s = liste[e["szene"]]
        yield s, stadt.stellung(s, e["szene"], e["t0"] - s["t0"], s["set"] in stadt_sets.INNEN), e


# ---------- Podest ----------
@pytest.mark.parametrize("figuren", [DREI[:1], DREI[:2], VIER[:2]])
def test_eine_oder_zwei_figuren_bleiben_wie_vorher(figuren):
    for s, st, e in einstellungen([gruppe(figuren), gruppe(figuren, sprecher=figuren[0]["id"])]):
        assert not any(stadt.auf_podest(st, k) for k in range(len(st["figs"])))
        assert stadt.ohne_podest(s, st, e) == set()


@pytest.mark.parametrize("figuren", [DREI, VIER])
@pytest.mark.parametrize("sprecher", [None, "max"])
def test_nahaufnahmen_ohne_angeschnittene_podestfigur(figuren, sprecher):
    nah, weit, entfernt = 0, 0, 0
    for s, st, e in einstellungen([gruppe(figuren, sprecher=sprecher), gruppe(figuren), gruppe(figuren, sprecher=sprecher)]):
        podest = {k for k in range(len(figuren)) if stadt.auf_podest(st, k)}
        weg = stadt.ohne_podest(s, st, e)
        assert podest and weg <= podest
        if e["fokus"] is None:   # weite Einstellung: alle
            weit += 1
            assert weg == set()
            continue
        nah += 1
        entfernt += len(weg)
        assert all(k == e["fokus"] or st["figs"][k]["id"] == s["sprecher"] for k in podest - weg)
    assert nah and weit and entfernt


def test_wer_spricht_wird_nie_ausgeblendet():
    s = {"sprecher": "max"}
    st = {"figs": DREI, "plan": [{"d": 0.0}, {"d": 0.0}, {"d": 1.1}], "hoch": [0.0, 0.0, 2.0]}
    assert stadt.ohne_podest(s, st, {"fokus": 0}) == set()
    assert stadt.ohne_podest({"sprecher": None}, st, {"fokus": 0}) == {2}
    assert stadt.ohne_podest({"sprecher": None}, st, {"fokus": 2}) == set()   # ihre eigene Nahaufnahme
    assert stadt.ohne_podest({"sprecher": None}, st, {"fokus": None}) == stadt.ohne_podest({"sprecher": None}, st, None) == set()


def rendere_film(monkeypatch, job):
    """main() mit nachgebautem bpy ueber alle Bilder: je Bild (Zeit, Sichtbarkeit je Sammlung, Menge-Ort)."""
    sammlungen, bilder, stand = {}, [], {}
    echt = monkeypatch.setattr

    def sammlung(name):
        sammlungen[name] = MagicMock()
        return sammlungen[name]

    def rendere(_job):
        for n in range(int(job["dauer"] * job["fps"])):
            stand["sc"].frame_current = n
            stand["bpy"].app.handlers.frame_change_pre[0](stand["sc"])
            bilder.append((n / job["fps"], {k: c.hide_render for k, c in sammlungen.items()}))

    def setze(ziel, name, wert, **kw):
        if ziel is stadt and name == "bpy":
            wert.data.collections.new.side_effect = sammlung
            stand["bpy"] = wert
        elif ziel is stadt.mg and name == "rendere":
            wert = rendere
        elif ziel is stadt.mg and name == "lade_job":
            grund = wert()
            wert = lambda: {**grund, **job}
        elif ziel is stadt.mg and name == "basis":
            stand["sc"] = sc = wert()
            sc.render.engine, sc.use_nodes = "BLENDER_EEVEE_NEXT", False
        echt(ziel, name, wert, **kw)

    with monkeypatch.context() as m:
        echt = m.setattr
        nb.lauf(type("M", (), {"setattr": staticmethod(setze)})(), [szene()], [])
    return bilder


def test_bild_fuer_bild_figur_podest_und_torte_zusammen(monkeypatch):
    figuren = [fig("mayor", "links"), fig("emma", "rechts"), fig("max", "hinten", "hold")]
    job = auftrag([gruppe(figuren, sprecher="mayor", requisiten=["cake"])])
    _, einst = stadt.regie(job)
    nah = 0
    for t, aus in rendere_film(monkeypatch, job):
        e = einst[stadt.index_bei(einst, t)]
        nahaufnahme = e["fokus"] is not None and figuren[e["fokus"]]["id"] != "max"
        nah += nahaufnahme
        assert aus["fig_max"] is aus["podest0"] is aus["req_cake"] is nahaufnahme   # zusammen, ohne schwebende Torte
        assert aus["fig_mayor"] is aus["fig_emma"] is False
    assert 0 < nah < 80


# ---------- Licht am Kopf ----------
def kerze(gier=0.0, g=1.02):
    """Gehaltene Torte wie in main: (Ort der Requisite, Ort des Lichts)."""
    lx, ly = 0.47 * g, -0.62 * g
    ort = (lx * math.cos(gier) - ly * math.sin(gier), lx * math.sin(gier) + ly * math.cos(gier), 0.73 * g)
    return ort, stadt.licht_ort("cake", ort, gier, (1, 1, 1))


@pytest.mark.parametrize("gier", [0.0, 0.6, -0.6])
def test_kerze_am_kopf_leuchtet_deutlich_schwaecher(gier):
    ort, licht = kerze(gier)
    koerper = stadt.glut_watt(14.0, ort, [(0.0, 0.0, 1.02, 0.0)])
    kopf = stadt.glut_watt(14.0, ort, [(0.0, 0.0, 1.02, 0.0)], licht)
    assert 7.0 < koerper < 9.0 and 0.0 < kopf < 0.4 * koerper


def test_laterne_am_boden_und_fern_bleibt_unveraendert():
    for g in (1.0, 1.32):
        for ort in ((0.0, -0.8, 0.0), (0.55, -0.8, 0.0), (3.0, 0.0, 0.0)):
            licht = stadt.licht_ort("lantern", ort, 0.0, (1, 1, 1))
            assert stadt.glut_watt(28.0, ort, [(0.0, 0.0, g, 0.0)], licht) == stadt.glut_watt(28.0, ort, [(0.0, 0.0, g)])
    ort, licht = kerze()
    assert stadt.glut_watt(14.0, ort, [(4.0, 0.0, 1.0, 0.0)], licht) == 14.0 == stadt.glut_watt(14.0, ort, [], licht)


def test_laterne_direkt_am_kopf_ist_gedimmt_auch_auf_dem_podest():
    ort = (0.0, -0.8, 2.9)
    licht = stadt.licht_ort("lantern", ort, 0.0, (1, 1, 1))
    oben = [(0.0, 0.0, 1.0, 1.6)]   # Kopfmitte bei 3,18: direkt an der Lampe
    assert stadt.glut_watt(28.0, ort, oben, licht) < 0.5 * stadt.glut_watt(28.0, ort, oben)


def test_lichtort_folgt_drehung_und_groesse_der_requisite():
    assert stadt.licht_sitz("lantern") == (0.0, -0.1, 0.27) and stadt.licht_sitz("cake") == (0.0, 0.0, 0.72)
    assert stadt.licht_ort("lantern", (1.0, 2.0, 0.5), math.pi / 2, (2.0, 2.0, 2.0)) == pytest.approx((1.2, 2.0, 1.04))


def test_gehaltene_torte_wird_im_film_gedimmt(monkeypatch):
    halten = szene(set="square", figuren=[fig("emma", "mitte", "hold")], requisiten=["cake"])
    _, lichter, _ = bau(monkeypatch, [halten], {"licht": True})
    assert 0.0 < lichter["kerzen"].energy < 4.0


# ---------- Schwanz ----------
def alt_wedel(i):
    a = i * 0.27
    return ((0.06 * a, 0.07 * a + 0.02, 0.012 * a * a + 0.05 * a),
            0.125 - 0.0035 * i if i < 17 else 0.066 - 0.016 * (i - 16))


def test_wedelschwanz_behaelt_bahn_dicke_und_farbgrenze():
    punkte, radien, ab = stadt_figuren.schwanz_verlauf("wedel")
    for i in range(20):
        ort, r = alt_wedel(i)
        k = punkte.index(pytest.approx(ort))
        assert radien[k] == pytest.approx(r) and (k >= ab) == (i > 13)
    ringe, pole = stadt_sets.schwanz_ringe(punkte, radien, 16)
    for i, ring in ringe[2:-2]:   # jeder Ring hat genau die alte Kugeldicke
        assert all(math.dist(p, punkte[i]) == pytest.approx(radien[i]) for p in ring)
    assert math.dist(pole[0], punkte[0]) == pytest.approx(0.125) and math.dist(pole[1], punkte[-1]) == pytest.approx(0.018)


def test_katzenschwanz_behaelt_laenge_und_lage():
    punkte, radien, _ = stadt_figuren.schwanz_verlauf("lang")
    for i in range(1, 10):
        a = i / 9
        assert punkte[i] == pytest.approx((0.45 * math.sin(a * 2.0), 0.12 + 0.25 * a, 1.05 * a))
    assert math.dist(punkte[0], (0.0, 0.12, 0.0)) <= 0.011 and all(0.09 <= r <= 0.11 for r in radien)


@pytest.mark.parametrize("name", [n for n, p in stadt_figuren.STECKBRIEF.items() if p.get("schwanz") in ("wedel", "lang")])
def test_kein_spalt_zum_rumpf_auch_beim_wedeln(name):
    p = stadt_figuren.STECKBRIEF[name]
    punkte, radien, _ = stadt_figuren.schwanz_verlauf(p["schwanz"])
    ringe, pole = stadt_sets.schwanz_ringe(punkte, radien, 16)
    dick = p.get("dick", 1.0)

    def im_rumpf(q):
        return (q[0] / (0.4 * dick)) ** 2 + (q[1] / (0.34 * dick)) ** 2 + ((q[2] - 0.7) / 0.45) ** 2 < 1
    ecken = [pole[0]] + [e for i, ring in ringe[:3] for e in ring]
    for kipp in (0.0, -0.7):
        for gier in (-0.55, 0.0, 0.55):
            welt = []
            for x, y, z in ecken:   # Drehung um den Drehpunkt (0, 0.3, 0.55): erst x, dann z
                y, z = y * math.cos(kipp) - z * math.sin(kipp), y * math.sin(kipp) + z * math.cos(kipp)
                x, y = x * math.cos(gier) - y * math.sin(gier), x * math.sin(gier) + y * math.cos(gier)
                welt.append((x, y + 0.3, z + 0.55))
            assert any(im_rumpf(q) for q in welt), (name, kipp, gier)


def netz(monkeypatch, art, farbe, spitze):
    """schwanz() mit nachgebautem bmesh: (Flaechen, Ecken, Material-Liste)."""
    ecken, flaechen, meshes = [], [], []
    bm = MagicMock()
    bm.verts.new.side_effect = lambda p: ecken.append(p) or len(ecken) - 1
    bm.faces.new.side_effect = lambda vs: flaechen.append(SimpleNamespace(ecken=tuple(vs), material_index=0)) or flaechen[-1]
    bpy = MagicMock()

    def mesh(_name):
        me = MagicMock()
        me.materials = []
        meshes.append(me)
        return me
    bpy.data.meshes.new.side_effect = mesh
    monkeypatch.setattr(stadt_sets, "bpy", bpy)
    monkeypatch.setattr(stadt_sets, "bmesh", MagicMock(new=lambda: bm), raising=False)
    monkeypatch.setattr(stadt_sets, "mat", lambda f, rau=0.85: f)
    monkeypatch.setattr(stadt_sets, "_MESH", {})
    monkeypatch.setattr(stadt_sets, "AKT", {"col": MagicMock(), "wurzel": None, "lichter": []})
    punkte, radien, ab = stadt_figuren.schwanz_verlauf(art)
    stadt_sets.schwanz(punkte, radien, farbe, spitze, ab, "drehpunkt")
    return flaechen, ecken, meshes[0].materials, punkte, ab


@pytest.mark.parametrize("art,spitze", [("wedel", "#hell"), ("lang", "#fell"), ("wedel", "#fell")])
def test_schwanz_ist_ein_geschlossenes_stueck(monkeypatch, art, spitze):
    flaechen, ecken, stoffe, punkte, ab = netz(monkeypatch, art, "#fell", spitze)
    kanten = {}
    for f in flaechen:
        for a, b in zip(f.ecken, f.ecken[1:] + f.ecken[:1]):
            kanten[frozenset((a, b))] = kanten.get(frozenset((a, b)), 0) + 1
    assert set(kanten.values()) == {2} and len({e for f in flaechen for e in f.ecken}) == len(ecken)
    hell = [f for f in flaechen if f.material_index]
    if spitze == "#fell":
        assert stoffe == ["#fell"] and not hell
        return
    assert stoffe == ["#fell", "#hell"] and hell
    y = punkte[ab][1]   # die Bahn steigt in y stetig: Grenze ist ein Ring
    assert min(ecken[e][1] for f in hell for e in f.ecken) > y - 0.1
    assert max(ecken[e][1] for f in flaechen if not f.material_index for e in f.ecken) < y + 0.1


def teile_von(monkeypatch, art, rund):
    rufe = []
    for name in ("leer", "kugel", "bogen", "schwanz"):
        monkeypatch.setattr(stadt_figuren, name, lambda *a, _n=name, **k: rufe.append((_n, a)) or _n)
    monkeypatch.setattr(stadt_sets, "OPTIK", {"rund": rund, "glas": False})
    drehpunkt = stadt_figuren._schwanz("w", {"schwanz": art, "fell": "#a", "hell": "#b"})
    assert drehpunkt == "leer" and rufe[0] == ("leer", ((0, 0.3, 0.55), "w"))   # bewege() dreht weiter diesen Punkt
    return rufe[1:]


@pytest.mark.parametrize("art,kugeln", [("wedel", 20), ("lang", 10)])
def test_glatter_schwanz_nur_mit_schalter_nah(monkeypatch, art, kugeln):
    assert [n for n, _ in teile_von(monkeypatch, art, False)] == ["kugel"] * kugeln
    (name, a), = teile_von(monkeypatch, art, True)
    assert name == "schwanz" and a[2:4] == ("#a", "#b" if art == "wedel" else "#a") and a[5] == "leer"


@pytest.mark.parametrize("art", ["kurz", "puschel", "ringel"])
def test_andere_schwaenze_unveraendert(monkeypatch, art):
    assert teile_von(monkeypatch, art, True) == teile_von(monkeypatch, art, False)


@pytest.mark.parametrize("aktion", ["idle", "walk"])
def test_schwanz_wedelt_weiter(aktion):
    def teil():
        return SimpleNamespace(location=SimpleNamespace(x=0.0, y=0.0, z=0.0), rotation_euler=None, scale=None, hide_render=False)
    lagen = set()
    for t in (0.0, 0.1, 0.35):
        f = {"koerper": teil(), "beine": [teil(), teil()], "arme": [(teil(), 1), (teil(), -1)], "kopf": teil(), "kopf_z": 1.06, "lt": t,
             "p": {}, "augen": [], "brauen": [], "mund": None, "ohren": [], "schwanz": teil(), "zunge": None}
        stadt_figuren.bewege(f, t, "happy", aktion, False, 0.0, 0)
        lagen.add(f["schwanz"].rotation_euler[2])
    assert len(lagen) == 3


# ---------- Zwei Figuren halten etwas ----------
def halter(requisit="box", **kw):
    return szene(**{"set": "square", "figuren": [fig("emma", "links", "hold"), fig("max", "rechts", "hold")], "requisiten": [requisit], **kw})


def test_zweiter_halter_bekommt_ein_eigenes_stueck():
    neu = stadt.normalisiere
    assert stadt.zweite_halter(neu(halter())) == [1]
    assert stadt.zweite_halter(neu(szene(figuren=[fig("emma", "mitte", "hold")], requisiten=["box"]))) == []
    assert stadt.zweite_halter(neu(halter(requisiten=[]))) == []
    for sonder in (halter("lantern"), halter("cake"), halter("sofa"), halter(aufschrift={"box": "EMMA"}), halter(kamera="detail")):
        assert stadt.zweite_halter(neu(sonder)) == []


def test_beide_kartons_liegen_an_ihrer_figur(monkeypatch):
    wurzeln, echt = {}, stadt._sammlung

    def merke(sc, name, ox=0.0):
        col, w = echt(sc, name, ox)
        wurzeln[name] = (col, w)
        return col, w
    monkeypatch.setattr(stadt, "_sammlung", merke)
    bau(monkeypatch, [halter()], {})
    (c0, w0), (c1, w1) = wurzeln["req_box"], wurzeln["req_box+1"]
    assert c0.hide_render is False and c1.hide_render is False
    assert w1.location[0] - w0.location[0] > 0.8 and w0.location[2] > 0.4 and w1.location[2] > 0.4


def test_ein_halter_baut_kein_zweites_stueck(monkeypatch):
    namen, echt = [], stadt._sammlung
    monkeypatch.setattr(stadt, "_sammlung", lambda sc, name, ox=0.0: (namen.append(name), echt(sc, name, ox))[1])
    bau(monkeypatch, [szene(figuren=[fig("emma", "mitte", "hold")], requisiten=["box"])], {})
    assert "req_box" in namen and not [n for n in namen if "+" in n]
