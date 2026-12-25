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
