"""Szenenfeld `lichter_aus` ohne Blender: Feldpruefung, Weg bis in den Auftrag, Licht und Material je Bild."""
import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from . import test_stadt_nebel as nb  # nachgebautes bpy, setzt den Pfad zu dreid_blender
from .test_stadt_nebel import stadt, stadt_sets, szene

from autopilot import dreid, reel, stadt_stimme, stadt_story  # noqa: E402

FPS, SEK = 10, 10
AUSSEN = [n for n in stadt.SETS if n not in stadt_sets.INNEN]
SCHALTBAR = ("@fenster", "@laterne", "@licht0", "@licht1", "@licht2", "@licht3")


def aussen(**kw):
    return szene(**{"set": "square", "zeit": "nacht", **kw})


def aufnahme(monkeypatch, szenen, bilder, engine="BLENDER_EEVEE_NEXT"):
    """main() mit nachgebautem bpy, Szene k dauert SEK Sekunden ab k * SEK. Je Bild in der gegebenen Reihenfolge:
    Energie aller Lichter, Farbe und Glut aller zeitabhaengigen Materialien."""
    stoffe = {n: nb.material() for n in stadt_sets.ZEITFARBEN}
    lichter, stand, zustaende = [], {}, []
    job = {"fps": FPS, "dauer": float(SEK * len(szenen)), "engine": engine,
           "segs": [{"start": float(k * SEK), "szene": s} for k, s in enumerate(szenen)]}

    def licht(name, art):
        lichter.append((name, SimpleNamespace(energy=0.0)))
        return lichter[-1][1]

    def bauer():
        stadt_sets.punktlicht((0.0, 0.0, 2.7), 90)

    def rendere(_job):
        for nr in bilder:
            stand["sc"].frame_current = nr
            stand["bpy"].app.handlers.frame_change_pre[0](stand["sc"])
            werte = {f"{k}:{n}": d.energy for k, (n, d) in enumerate(lichter)}
            for name, m in stoffe.items():
                p = m.node_tree.nodes[0].inputs
                werte[name] = (tuple(p["Base Color"].default_value), tuple(p["Emission Color"].default_value),
                               p["Emission Strength"].default_value, tuple(m.diffuse_color))
            zustaende.append(werte)

    echt = monkeypatch.setattr

    def setze(ziel, name, wert, **kw):
        if name == "SET_BAUER":
            wert = {n: bauer for n in stadt.SETS}
        elif name == "_ZMAT":
            wert = stoffe
        elif ziel is stadt and name == "bpy":
            wert.data.lights.new.side_effect = licht
            stand["bpy"] = wert
        elif ziel is stadt.mg and name == "rendere":
            wert = rendere
        elif ziel is stadt.mg and name == "lade_job":
            wert = lambda: job
        elif ziel is stadt.mg and name == "basis":
            stand["sc"] = sc = wert()
            sc.render.engine, sc.use_nodes = engine, False
        echt(ziel, name, wert, **kw)

    with monkeypatch.context() as m:
        echt = m.setattr
        nb.lauf(type("M", (), {"setattr": staticmethod(setze)})(), [szene()], [])
    return zustaende


def bild(k, anteil):
    return int(round((k + anteil) * SEK * FPS))


def set_lichter(z):
    return [v for n, v in z.items() if n.endswith(":p")]


def aus(z):
    return all(e == 0 for e in set_lichter(z)) and all(z[n][2] == 0 for n in SCHALTBAR)


def hell(z):
    return all(e > 0 for e in set_lichter(z)) and all(z[n][2] > 0 for n in SCHALTBAR)


# ---------- je Bild ----------
@pytest.mark.parametrize("engine", ["BLENDER_EEVEE_NEXT", "BLENDER_WORKBENCH"])
def test_halbe_szene_egal_welches_bild_vorher_kam(monkeypatch, engine):
    folge = [bild(0, 0.8), bild(0, 0.4), bild(0, 0.4), bild(0, 0.8), bild(0, 0.8), bild(0, 0.0), bild(0, 0.4)]
    z = aufnahme(monkeypatch, [aussen(lichter_aus=0.5)], folge, engine)
    assert set_lichter(z[0])
    for nr, stand in zip(folge, z):
        assert (aus if nr == bild(0, 0.8) else hell)(stand), nr
    assert z[0]["@laterne"][0] != z[1]["@laterne"][0] and z[0]["@laterne"][3] == z[0]["@laterne"][0]   # auch Workbench sieht es


def test_uebergang_kurz_und_am_anteil_fertig(monkeypatch):
    z = aufnahme(monkeypatch, [aussen(lichter_aus=0.5)], list(range(SEK * FPS)))
    halb = [k for k, s in enumerate(z) if not aus(s) and s["@laterne"][2] < z[0]["@laterne"][2]]
    assert halb and (halb[-1] - halb[0]) / FPS <= stadt.LICHTER_AUS_S
    assert hell(z[halb[0] - 1]) and all(aus(s) for s in z[bild(0, 0.5):]) and halb[-1] < bild(0, 0.5)


def test_null_ist_von_anfang_an_dunkel(monkeypatch):
    assert all(aus(s) for s in aufnahme(monkeypatch, [aussen(lichter_aus=0)], [0, 1, bild(0, 0.9)]))


def test_folgeszene_ohne_feld_ist_wieder_hell(monkeypatch):
    szenen = [aussen(lichter_aus=0.5), aussen(), aussen(lichter_aus=0), aussen(set="street")]
    folge = [bild(0, 0.8), bild(1, 0.1), bild(2, 0.1), bild(3, 0.1), bild(0, 0.8), bild(1, 0.9)]
    z = aufnahme(monkeypatch, szenen, folge)
    platz, strasse = "3:p", "4:p"   # nach sonne, aufheller, gesicht: je Set ein Licht; nur das sichtbare Set zaehlt

    def stand(k, licht):
        glut = {z[k][n][2] > 0 for n in SCHALTBAR}
        assert glut == {z[k][licht] > 0}, k
        return z[k][licht] > 0

    assert [stand(k, strasse if k == 3 else platz) for k in range(len(folge))] == [False, True, False, True, False, True]


def test_alles_andere_bleibt(monkeypatch):
    """Handlaterne und Kerzen ("@flamme"), Himmel, Wolken, Mond, Aufheller und Gesichtslicht."""
    z = aufnahme(monkeypatch, [aussen(lichter_aus=0.5)], [bild(0, 0.4), bild(0, 0.8)])
    bleibt = [n for n in z[0] if n not in SCHALTBAR and not n.endswith(":p")]
    assert {"@flamme", "@himmel", "@wolke"} <= set(bleibt) and {n.split(":")[1] for n in bleibt if ":" in n} == {"sonne", "aufheller", "gesicht"}
    assert [z[0][n] for n in bleibt] == [z[1][n] for n in bleibt]
    assert z[0]["@flamme"] == z[0]["@laterne"]   # gleiches Aussehen wie vorher


@pytest.mark.parametrize("zeit", stadt.ZEITEN)
def test_ohne_feld_wie_vorher(monkeypatch, zeit):
    monkeypatch.setattr(stadt_sets, "lichter_dimmen", MagicMock(side_effect=AssertionError("ohne Feld nie dimmen")))
    z = aufnahme(monkeypatch, [aussen(zeit=zeit)], [0, bild(0, 0.5), bild(0, 0.99)])
    nr = stadt_sets.ZEIT_NR[zeit]
    for stand in z:
        assert set_lichter(stand) == [90 * {"tag": 0.0, "abend": 0.6, "nacht": 1.3}[zeit]]
        for name in SCHALTBAR:
            hexf, glut = stadt_sets.ZEITFARBEN[name][nr]
            farbe = stadt_sets.lin(hexf)
            assert stand[name] == (tuple(farbe), tuple(farbe), glut, tuple(farbe))


@pytest.mark.parametrize("setname", AUSSEN)
@pytest.mark.parametrize("zeit", stadt.ZEITEN)
def test_jedes_aussenset_zu_jeder_zeit(monkeypatch, setname, zeit):
    """Tagszene mit Feld: kein Absturz."""
    z = aufnahme(monkeypatch, [aussen(set=setname, zeit=zeit, lichter_aus=0.5)], [bild(0, 0.4), bild(0, 0.8)])
    assert aus(z[1])


def test_milchfenster_geht_auch_aus(monkeypatch):
    s = aussen(set="house_front", wetter="fenster", lichter_aus=0.5)
    z = aufnahme(monkeypatch, [s], [bild(0, 0.4), bild(0, 0.8)])
    assert z[0]["@fenster"][0] == tuple(stadt_sets.lin(stadt_sets.MILCHGLAS[2][0])) and z[1]["@fenster"][2] == 0


# ---------- Materialien der Bausteine ----------
def farben(monkeypatch, bauer):
    gesehen = set()
    monkeypatch.setattr(stadt_sets, "_mesh", lambda key, fuellen, farbe, *a, **k: gesehen.add(farbe))
    monkeypatch.setattr(stadt_sets, "_obj", lambda *a, **k: MagicMock())
    monkeypatch.setattr(stadt_sets, "bpy", MagicMock())
    monkeypatch.setattr(stadt_sets, "AKT", {"col": MagicMock(), "wurzel": None, "lichter": []})
    bauer()
    return gesehen


@pytest.mark.parametrize("bauer", [stadt_sets.req_lantern, stadt_sets.req_cake, lambda: stadt_sets.laterne_an(None)],
                         ids=["handlaterne", "kerzen", "figur_mit_laterne"])
def test_handlaterne_und_kerzen_haben_eigenes_material(monkeypatch, bauer):
    gesehen = farben(monkeypatch, bauer)
    assert "@flamme" in gesehen and not gesehen & set(stadt_sets.AUSSCHALTBAR)


@pytest.mark.parametrize("bauer,name", [(lambda: stadt_sets.laterne(0, 0), "@laterne"), (lambda: stadt_sets.fenster(0, 0, 1), "@fenster"),
                                        (lambda: stadt_sets.kleine_laterne(0, 0, 1), "@laterne"), (stadt_sets.aufsicht_fenster, "@laterne")],
                         ids=["strassenlaterne", "fenster", "bodenlaterne", "offenes_fenster"])
def test_stadtlichter_sind_schaltbar(monkeypatch, bauer, name):
    assert name in farben(monkeypatch, bauer) and stadt_sets.AUSSCHALTBAR == SCHALTBAR


# ---------- Feld ----------
FALSCH = [(True, "square"), ("x", "square"), (-1, "square"), (1.2, "square"), (None, "square"), (float("nan"), "square"),
          *((0.5, n) for n in stadt_sets.INNEN)]


@pytest.mark.parametrize("wert,setname", FALSCH)
def test_falsches_feld_wird_abgelehnt(wert, setname):
    s = aussen(set=setname, lichter_aus=wert)
    with pytest.raises(ValueError, match="lichter_aus"):
        stadt.normalisiere(s)
    fehler = stadt_story._pruefe_szene(3, s, stadt_story.lade_welt())
    assert any(f.startswith("szene 3: lichter_aus") for f in fehler), fehler


@pytest.mark.parametrize("wert", [0, 0.5, 0.95])
def test_gueltiges_feld(wert):
    assert stadt.normalisiere(aussen(lichter_aus=wert))["lichter_aus"] == wert
    assert not [f for f in stadt_story._pruefe_szene(1, aussen(lichter_aus=wert), stadt_story.lade_welt()) if "lichter_aus" in f]
    assert "lichter_aus" not in stadt.normalisiere(aussen())
    assert stadt_story.INNEN == stadt_sets.INNEN


def test_feld_kommt_bis_in_den_auftrag(monkeypatch, tmp_path):
    folge = {"serie": "town", "folge": 1, "titel": "t", "szenen": [{**aussen(lichter_aus=0.5), "satz": "a b"}, {**aussen(), "satz": "c d"}]}
    monkeypatch.setattr(dreid, "rms_kurve", lambda wav: [])
    segs = [{**s, "start": float(k * SEK), "dauer": float(SEK)} for k, s in enumerate(reel.stadt_segmente(folge))]
    job = dreid.job_aus("stadt", segs, 2.0 * SEK, tmp_path / "v.wav", {}, {"render_fps": FPS, "aufloesung": [108, 192], "samples": 1},
                        tmp_path, "eevee", folge)
    szenen = stadt.szenen_liste(json.loads(json.dumps(job)))
    assert szenen[0]["lichter_aus"] == 0.5 and "lichter_aus" not in szenen[1]


def test_stimme_bleibt_gueltig():
    ohne = {"serie": "town", "szenen": [{"satz": "a b"}]}
    mit = {"serie": "town", "szenen": [{"satz": "a b", "lichter_aus": 0.5}]}
    assert stadt_stimme.pruefsumme(mit) == stadt_stimme.pruefsumme(ohne)
