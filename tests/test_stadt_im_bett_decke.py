"""Feld `im_bett`: von vorn ist unterhalb der Deckenoberkante nichts von der Figur zu sehen (ohne Blender)."""
import pytest

from .test_stadt_figuren_neu import Teil, fig
from .test_stadt_im_bett import NORMAL, bett, echte_figuren, punkte, stelle
from .test_stadt_nebel import stadt

import stadt_figuren  # noqa: E402  (Pfad setzt test_stadt_nebel)

AUSDRUECKE = sorted(stadt_figuren.MIMIK)
MATRATZE_VORN = 1.40   # Vorderkante der Matratze; die Decke beginnt noch davor (1.35)
KOPFTEIL_HINTEN = 3.41   # Rueckseite des Kopfteils von set_bedroom
WAND_HOECHSTENS = 3.55   # Wandfront 3.50; Ohr- oder Hutspitze tauchen beim Kopfdrehen bis 5 cm ein (unsichtbar)
RICHTUNGEN = ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))


def figuren_mit_huelle(monkeypatch):
    """Wie echte_figuren, dazu Ecken fuer Straenge (Schaerpe) und Flaechen (Kragen, Halstuch, Umhang)."""
    teile, gebaut = echte_figuren(monkeypatch)
    for name, ecken in (("strang", lambda a: ([a[0], a[1]], a[2])), ("flaeche", lambda a: (a[0], 0.03)), ("schlauch", lambda a: (a[0], 0.02))):
        def neu(*a, _alt=getattr(stadt_figuren, name), _ecken=ecken, **kw):
            t = _alt(*a, **kw)
            t.ecken, t.dicke = _ecken(a)
            return t
        monkeypatch.setattr(stadt_figuren, name, neu)
    return teile, gebaut


def koerper(teile, figur, halter):
    """Weltpunkte aller sichtbaren Teile der Figur."""
    def welt(q, o):
        while isinstance(o, Teil):
            q, o = stelle(q, o.location, o.rotation_euler, o.scale), o.parent
        return stelle(q, *halter)
    for t in teile:
        o = t
        while isinstance(o, Teil) and o is not figur["wurzel"] and not o.hide_render and max(o.scale) > 0.01:
            o = o.parent
        if o is not figur["wurzel"]:
            continue
        if hasattr(t, "achsen"):
            yield from punkte(t, halter)
        for p in getattr(t, "ecken", ()):
            for r in RICHTUNGEN:
                yield welt([c + t.dicke * d for c, d in zip(p, r)], t)


def liege(monkeypatch, wer, aktion, ausdruck, schlaf):
    """Punkte der Figur so, wie stellung und bewege sie ins Bett bringen."""
    teile, gebaut = figuren_mit_huelle(monkeypatch)
    s = stadt.normalisiere(bett(wer, figuren=[fig(wer, aktion=aktion, ausdruck=ausdruck)]))
    st = stadt.stellung({**s, "t0": 0.0, "t1": 4.0}, 0, 2.0, True)
    g = stadt.GROESSE[wer]
    halter = ((st["lage"][0][0], st["lage"][0][1], st["hoch"][0]), (-stadt.BETT_KIPP, 0, st["lage"][0][2]), (g, g, g))
    f = stadt_figuren.baue_figur(wer)
    f["bett"] = {"nick": stadt.BETT_KIPP - stadt.BETT_KOPF, "kipp": stadt.BETT_KIPP}
    f["lt"] = 2.0
    for t in (0.0, 0.5, 1.1):
        stadt_figuren.bewege(f, t, ausdruck, aktion, aktion == "talk", 0.8, 0, **({"schlaf": True} if schlaf else {}))
        yield list(koerper(teile, f, halter))


@pytest.mark.parametrize("schlaf", [False, True])
@pytest.mark.parametrize("aktion", stadt.BETT_AKTIONEN)
@pytest.mark.parametrize("wer", NORMAL)
def test_nichts_vor_der_decke(monkeypatch, wer, aktion, schlaf):
    for ausdruck in AUSDRUECKE:
        for p in liege(monkeypatch, wer, aktion, ausdruck, schlaf):
            tief = [q for q in p if q[2] < stadt.BETT_DECKE]
            assert tief, "Unterkoerper liegt unter der Deckenkante"
            assert min(q[1] for q in tief) >= MATRATZE_VORN, (ausdruck, min(tief, key=lambda q: q[1]))
            assert all(0.83 <= q[0] <= 3.37 for q in tief), ausdruck
            # ein gedrehter Kopf darf ins Kopfteil tauchen (von vorn nicht zu sehen), aber nie hinten heraus
            assert not [q for q in p if q[1] > KOPFTEIL_HINTEN and q[2] < stadt.BETT_KOPFTEIL[1]], ausdruck
            assert max(q[1] for q in p) < WAND_HOECHSTENS, ausdruck
            assert max(q[2] for q in p if q[1] < 2.6) > stadt.BETT_DECKE + 0.5, ausdruck   # Kopf und Brust bleiben oben


@pytest.mark.parametrize("wer", ["mayor", "teacher", "elder"])
def test_kragen_und_schaerpe_bleiben_zu_sehen(monkeypatch, wer):
    brust = {"mayor": (0.02, -0.45, 0.68), "teacher": (0.13, -0.38, 0.9), "elder": (0.0, -0.4, 0.9)}[wer]
    list(liege(monkeypatch, wer, "idle", "neutral", False))
    g = stadt.GROESSE[wer]
    y, z = stadt.bett_huefte(wer)
    c, s = stadt.math.cos(stadt.BETT_KIPP), stadt.math.sin(stadt.BETT_KIPP)
    assert z + g * (-brust[1] * s + (brust[2] - 0.42) * c) > stadt.BETT_DECKE, (wer, y, z)
