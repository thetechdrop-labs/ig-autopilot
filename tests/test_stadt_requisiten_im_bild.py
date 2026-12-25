"""Jedes kleine Requisit ist einmal mindestens SICHT_S am Stueck ganz im Bild, nichts schwebt: main() mit Blender-Attrappe."""
import itertools
import math

import pytest

from .test_stadt_tempo import auftrag, fig, laufe, stadt, stadt_sets, szene

KLEIN = ("bell", "box", "cake", "collar", "cup", "gift", "key", "lantern", "letter", "phone", "photo")
KAMERAS = sorted(k for k in stadt.KAMERAS if k != "detail")
GRUPPEN = {1: (fig("emma"),), 2: (fig("emma", platz="links"), fig("max", platz="rechts")),
           3: (fig("emma", platz="links"), fig("mum"), fig("max", platz="rechts"))}
TEMPO = {"max_s": 2.6, "erster_s": 1.4, "fahrt": 1.0, "ruhe": 1.0}


def lauf(monkeypatch, s, tempo, dauer=3.2):
    job = auftrag((s, dauer), tempo=tempo)
    bilder = laufe(stadt, monkeypatch, job)
    return job, [bilder[n] for n in sorted(bilder)]


def flaechen(s, bild):
    figs = [f for f in s["figuren"] if "fig_" + f["id"] in bild["orte"]]
    lage = [bild["orte"]["fig_" + f["id"]][0] for f in figs]
    return stadt.figur_flaechen(cam(bild), figs, lage, [z for _, _, z in lage])


def cam(bild):
    cp = bild["kamera"]
    return cp, tuple(a + b for a, b in zip(cp, bild["blick"])), bild["linse"], bild["ziel_f"]


def laengste_sicht(job, s, bilder, requisit):
    """Laengste Zeit am Stueck innerhalb einer Einstellung, in der das Requisit ganz und unverdeckt zu sehen ist."""
    einst = stadt.regie(job)[1]
    bester, lauf_, vorher = 0, 0, None
    for nr, b in enumerate(bilder):
        e = stadt.index_bei(einst, nr / job["fps"]) if einst else 0
        ort = b["orte"].get("req_" + requisit)
        gut = ort is not None and stadt.requisit_im_bild(cam(b), requisit, ort[0], ort[1][2], flaechen(s, b))
        lauf_ = (lauf_ + 1 if e == vorher else 1) if gut else 0
        vorher, bester = e, max(bester, lauf_)
    return bester / job["fps"]


def unterlage(bild, requisit):
    ort = bild["orte"]["req_" + requisit][0]
    if "tisch" in bild["orte"] and math.dist(ort[:2], bild["orte"]["tisch"][0][:2]) < 0.05:
        return stadt_sets.TISCH_Z
    if "sockel" in bild["orte"] and math.dist(ort[:2], bild["orte"]["sockel"][0][:2]) < 0.05:
        return 0.65 * bild["orte"]["sockel"][2][2]
    return 0.0


def pruefe(monkeypatch, s, tempo):
    job, bilder = lauf(monkeypatch, s, tempo)
    s = stadt.szenen_liste(job)[0]
    for r in s["requisiten"]:
        assert laengste_sicht(job, s, bilder, r) >= stadt.SICHT_S - 0.07, (r, s["set"], s["kamera"], len(s["figuren"]))
        for b in bilder:
            if "req_" + r in b["orte"]:
                assert abs(stadt.schwebt(r, b["orte"]["req_" + r][0][2], unterlage(b, r))) < 0.02, (r, b["orte"]["req_" + r][0])


@pytest.mark.parametrize("tempo", (None, TEMPO), ids=("ruhig", "tempo"))
@pytest.mark.parametrize("figuren", (1, 2, 3))
@pytest.mark.parametrize("kamera", KAMERAS)
def test_requisit_im_bild_in_jedem_set(monkeypatch, kamera, figuren, tempo):
    for n, ort in enumerate(stadt.SETS):
        r = KLEIN[(n + 3 * figuren + KAMERAS.index(kamera)) % len(KLEIN)]
        pruefe(monkeypatch, szene(*GRUPPEN[figuren], set=ort, kamera=kamera, requisiten=[r]), tempo)


@pytest.mark.parametrize("ort", ("kitchen", "square"))
@pytest.mark.parametrize("requisit", KLEIN)
def test_jedes_kleine_requisit_in_jeder_kamera(monkeypatch, requisit, ort):
    for kamera, n in itertools.product(KAMERAS, (1, 3)):
        pruefe(monkeypatch, szene(*GRUPPEN[n], set=ort, kamera=kamera, requisiten=[requisit]), None)


@pytest.mark.parametrize("aktion", ("walk", "turn_away"))
@pytest.mark.parametrize("kamera", KAMERAS)
def test_figur_laeuft_oder_dreht_den_ruecken(monkeypatch, kamera, aktion):
    for ort, tempo in itertools.product(("kitchen", "street"), (None, TEMPO)):
        pruefe(monkeypatch, szene(fig("bruno", aktion), set=ort, kamera=kamera, requisiten=["gift"]), tempo)


@pytest.mark.parametrize("kamera", ("close", "medium", "high"))
def test_kuchen_und_geschenk_nur_ein_tisch(monkeypatch, kamera):
    s = szene(fig("emma"), set="kitchen", kamera=kamera, requisiten=["cake", "gift"])
    pruefe(monkeypatch, s, TEMPO if kamera == "close" else None)


def test_grossaufnahme_ohne_tempo_hat_nur_fuer_den_kuchen_platz(monkeypatch, capsys):
    """Bekannte Grenze: 1,5 Einheiten Bildbreite, eine Einstellung. Das zweite Requisit bleibt am alten Platz und wird gemeldet."""
    s = szene(fig("emma"), set="kitchen", kamera="close", requisiten=["cake", "gift"])
    job, bilder = lauf(monkeypatch, s, None)
    assert laengste_sicht(job, stadt.szenen_liste(job)[0], bilder, "cake") >= stadt.SICHT_S
    assert "kein freier Platz im Bild fuer gift" in capsys.readouterr().out


@pytest.mark.parametrize("kamera", ("medium", "high", "wide"))
def test_zwei_kleine_requisiten_bei_einer_figur(monkeypatch, kamera):
    pruefe(monkeypatch, szene(fig("max"), set="street", kamera=kamera, requisiten=["box", "lantern"]), None)


# ---------- die drei Faelle aus dem Befund ----------
def test_geschenk_in_der_kueche_von_oben(monkeypatch):
    s = szene(fig("emma", "look_down"), set="kitchen", kamera="high", requisiten=["gift"])
    for tempo in (None, TEMPO):
        pruefe(monkeypatch, s, tempo)


@pytest.mark.parametrize("figur", ("bruno", "mum", "mayor"))
@pytest.mark.parametrize("kamera", ("medium", "close", "over_shoulder"))
def test_beschriftete_kiste_schwebt_nicht(monkeypatch, kamera, figur):
    s = szene(fig(figur, "turn_away"), set="kitchen", kamera=kamera, requisiten=["box"], aufschrift={"box": "PLACEHOLDER"})
    _, bilder = lauf(monkeypatch, s, None)
    for b in bilder:
        assert abs(stadt.schwebt("box", b["orte"]["req_box"][0][2], unterlage(b, "box"))) < 0.02


def test_huegel_ist_unter_figuren_menge_und_requisiten_eben():
    punkte = [(u, d) for u in (-2.5, 0.0, 2.5) for d in (-1.8, -0.8, 0.0, 1.1)]
    punkte += list(stadt.KLATSCH_ORTE) + list(stadt.LATERNEN_ORTE) + [(x, y + my) for x, y in stadt.MENGE_ORTE for my in (0.0, 1.1)]
    for gier in (-0.6, 0.0, 0.6):
        for u, d in punkte:
            assert abs(stadt_sets.huegel_hoehe(*stadt.welt_xy(u, d, gier))) <= 0.02, (u, d, gier)
    assert stadt_sets.huegel_hoehe(0, 2) == 0.0 and stadt_sets.huegel_hoehe(9, 2) == pytest.approx(-5.0)
    assert stadt_sets.huegel_hoehe(0, -6.5) < -1.5   # es bleibt ein Huegel


@pytest.mark.parametrize("requisiten,aufschrift", ((["letter", "cup"], {}), (["sofa"], {}), (["door_open"], {}), (["mirror"], {})))
def test_ausgenommenes_bleibt_auf_dem_bisherigen_platz(monkeypatch, requisiten, aufschrift):
    def nie(*a, **k):
        raise AssertionError("darf nicht gesucht werden")
    monkeypatch.setattr(stadt, "stelle_requisiten", nie)
    lauf(monkeypatch, szene(fig("emma"), set="kitchen", kamera="high", requisiten=requisiten, aufschrift=aufschrift), None, 1.0)


@pytest.mark.parametrize("figuren,requisiten,aufschrift", ((2, ["gift"], {}), (1, ["box", "gift"], {"box": "OATS"}), (2, ["letter", "cup", "gift"], {})))
def test_jeder_rechner_stellt_gleich(monkeypatch, figuren, requisiten, aufschrift):
    """Verteiltes Rendern beginnt mitten in der Szene: die Plaetze duerfen nicht vom ersten gerechneten Bild abhaengen."""
    gruppe = (fig("bruno", "walk"),) + ((fig("mum", platz="rechts"),) if figuren == 2 else ())
    job = auftrag((szene(*gruppe, set="kitchen", kamera="medium", requisiten=requisiten, aufschrift=aufschrift), 3.2), tempo=TEMPO)
    alle = laufe(stadt, monkeypatch, job)
    ab = laufe(stadt, monkeypatch, {**job, "von": 60})
    for nr, b in ab.items():
        for n in ("req_gift", "tisch"):
            assert (n in b["orte"]) == (n in alle[nr]["orte"]) and b["orte"].get(n) == alle[nr]["orte"].get(n), (nr, n)


def test_im_bild_und_verdeckt():
    c = ((0.0, -6.0, 1.5), (0.0, 0.0, 1.0), 50, 0.6)
    assert stadt.requisit_im_bild(c, "gift", (0.0, -0.8, 0.0), 0.0)
    assert not stadt.requisit_im_bild(c, "gift", (0.0, -0.8, -1.5), 0.0)   # unten abgeschnitten
    davor = stadt.figur_flaechen(c, [{"id": "max"}], [(0.0, -2.0)], [0.0])
    assert not stadt.requisit_im_bild(c, "gift", (0.0, -0.8, 0.0), 0.0, davor)
    assert stadt.schwebt("box", 0.07, 0.0) == pytest.approx(0.07) and stadt.schwebt("key", -0.025, 0.0) == pytest.approx(0.0)
