"""Unter dem Lid bleibt das ganze Auge verborgen: keine Iris, Pupille und kein Glanzpunkt sticht durch."""
import math

import pytest

from . import test_stadt_nebel  # noqa: F401  nachgebautes bpy, setzt den Pfad zu dreid_blender

import stadt_figuren  # noqa: E402

MESH_INNEN = math.cos(math.pi / 24) ** 2   # die Lid-Halbkugel ist ein Netz aus 24 x 12 ebenen Flaechen


def reicht_bis(mitte, achsen, mass, n=48):
    """Groesster Abstand der Oberflaeche einer Kugel vom Augenmittelpunkt, gemessen in Lidradien."""
    weit = 0.0
    for i in range(n + 1):
        for j in range(2 * n):
            a, b = math.pi * i / n, math.pi * j / n
            q = (math.sin(a) * math.cos(b), math.sin(a) * math.sin(b), math.cos(a))
            weit = max(weit, math.sqrt(sum(((c + r * x) / m) ** 2 for c, r, x, m in zip(mitte, achsen, q, mass))))
    return weit


def auge(monkeypatch, p, sx):
    """Alle Kugeln eines Auges als (Mitte im Augensystem, Halbachsen) und die Groesse des Lids."""
    kugeln, lider = [], []

    class Ding:
        def __init__(self, ort):
            self.location = ort

    def kugel(pos, achsen, farbe, eltern=None, **kw):
        o = Ding(pos)
        kugeln.append((o, achsen, eltern))
        return o

    def leer(pos, eltern=None, skala=None):
        if skala:
            lider.append(skala)
        return Ding(pos)

    monkeypatch.setattr(stadt_figuren, "kugel", kugel)
    monkeypatch.setattr(stadt_figuren, "leer", leer)
    monkeypatch.setattr(stadt_figuren, "halbkugel", lambda *a, **kw: Ding((0, 0, 0)))
    monkeypatch.setattr(stadt_figuren, "strang", lambda *a, **kw: None)
    kopf = Ding((0, 0, 0))
    g, _, _ = stadt_figuren._auge(kopf, sx, p)
    return [(tuple(a + (0 if e is g else b) for a, b in zip(o.location, e.location)), achsen) for o, achsen, e in kugeln], lider[0]


@pytest.mark.parametrize("sx", (-1, 1))
@pytest.mark.parametrize("name", sorted(stadt_figuren.STECKBRIEF))
def test_auge_bleibt_unter_dem_lid(monkeypatch, name, sx):
    p = {**stadt_figuren.STECKBRIEF["bruno"], **stadt_figuren.STECKBRIEF[name]}
    teile, mass = auge(monkeypatch, p, sx)
    assert len(teile) == 5
    for mitte, achsen in teile:
        assert reicht_bis(mitte, achsen, mass) < MESH_INNEN


def test_nur_das_schielende_auge_brauchte_mehr_platz():
    normal, schiel = stadt_figuren.lidmass({}), stadt_figuren.lidmass({"schiel": True})
    assert normal == stadt_figuren.LIDMASS
    assert all(1.0 < b / a <= 1.08 for a, b in zip(normal, schiel))   # groesser, aber nicht glubschig


@pytest.mark.parametrize("dauer", (0.6, 0.97, 1.53, 2.4, 5.0))
def test_gewollter_lidschlag_liegt_immer_ganz_in_der_szene(dauer):
    werte = [stadt_figuren.lidschlag(i / 30, dauer) for i in range(int(dauer * 30) + 1)]
    zu = [i for i, w in enumerate(werte) if w > 0.95]
    assert len(zu) >= 3 and zu == list(range(zu[0], zu[-1] + 1))   # deutlich sichtbar, genau einmal
    assert werte[0] == werte[-1] == 0.0


@pytest.mark.parametrize("wunsch", ("max", None))
def test_szene_mit_blinzelt_schliesst_die_augen_wirklich(monkeypatch, wunsch):
    """Bild fuer Bild durch main(): nur die genannte Figur bekommt den Lidschlag, die anderen bleiben im Takt."""
    from . import test_stadt_tempo as film
    gruppe = film.szene(film.fig("max"), film.fig("mum", platz="links"), starr=["max", "mum"], blinzelt=wunsch)
    bilder = film.laufe(film.stadt, monkeypatch, film.auftrag((gruppe, 1.5)))
    werte = {n: [b[-1] for nr in sorted(bilder) for b in bilder[nr]["bewegt"] if b[0] == n] for n in ("max", "mum")}
    assert len(werte["max"]) == len(werte["mum"]) == 45 and set(werte["mum"]) == {None}
    if wunsch:
        assert max(werte["max"]) > 0.95 and werte["max"][0] == 0.0
    else:
        assert set(werte["max"]) == {None}


def test_lidschlag_bewegt_die_lider_auch_in_starrer_haltung():
    from types import SimpleNamespace as N

    def teil():
        return N(location=N(x=0.0, y=0.0, z=0.0), rotation_euler=None, scale=None, hide_render=False)

    def winkel(t, **kw):
        lid = teil()
        f = {"koerper": teil(), "beine": [], "arme": [], "kopf": teil(), "kopf_z": 1.06, "lt": t, "p": {}, "augen": [(teil(), lid, [], 1)],
             "brauen": [], "mund": None, "ohren": [], "schwanz": teil(), "zunge": None}
        stadt_figuren.bewege(f, t, "scared", "idle", False, 0.0, starr=True, **kw)
        return math.degrees(lid.rotation_euler[0])
    assert winkel(1.0, lidschlag=1.0) == pytest.approx(88.0)
    assert winkel(1.0, lidschlag=0.0) == winkel(1.0) < 45
    takt = [i / 30 for i in range(120)]   # der gewoehnliche Takt faellt in dieser Szene aus: genau ein Lidschlag
    assert len({winkel(t, lidschlag=0.0) for t in takt}) == 1 < len({winkel(t) for t in takt})
