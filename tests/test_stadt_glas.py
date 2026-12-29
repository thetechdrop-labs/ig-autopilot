"""Einmachglas, Glasregal, Teller, Stift und Dunkelwerden: Fehlerfaelle in beiden Pruefungen und Projektion ins Bild (ohne Blender)."""
import math

import pytest

from .stadt_attrappe import bildort
from .stadt_attrappe import laufe
from .test_stadt_bewegung import FPS, WELT, WORTE, bilder, e, fig, szene
from .test_stadt_block import bau  # noqa: F401  (Fixture)
from .test_stadt_nebel import stadt, stadt_sets  # noqa: F401

import stadt_glas as glas  # noqa: E402

from autopilot import dreid, stadt_story  # noqa: E402

B, H = 720, 1280


def keller(figs, req, bew=None, **kw):
    return szene(figs, req, bew, set_="cellar", zeit=kw.pop("zeit", "tag"), **kw)


def kueche(figs, req=(), bew=None, **kw):
    return szene(figs, list(req), bew, set_="kitchen", zeit="tag", **kw)


def regal(figs=(), kamera="detail", bew=None, **kw):
    return keller(list(figs), ["jar"], bew, viele="jar", kamera=kamera, **kw)


def zwei():
    return [fig("kid", "links"), fig("mother", "rechts")]


# ---------- Fehlerfaelle: stadt.normalisiere und stadt_story._pruefe_szene ----------
FAELLE = [
    (keller([fig("bruno")], ["jar"], stil=None), "jar: nur mit stil block"),
    (keller([fig("bruno")], ["pen"], stil=None), "pen: nur mit stil block"),
    (kueche([], ["jar"], viele="jar"), "nur im Set"),
    (regal(etiketten=["SUGAR", "TEA", "SALT"]), "etiketten: Liste von 1 bis 2"),
    (regal(etiketten=["X" * 25]), "etiketten: Liste von 1 bis 2"),
    (regal([fig()], etiketten=["SUGAR"]), "etiketten: nur mit viele jar und ohne Figuren"),
    (keller([fig()], ["jar"], glas_hell=True), "glas_hell"),
    (keller([fig()], ["jar"], glas="voll"), "glas: muss zu oder leer"),
    (kueche(zwei(), teller=5), "teller: ganze Zahl"),
    (kueche(zwei(), teller=True), "teller: ganze Zahl"),
    (keller([fig()], [], teller=2), "teller: nur im Set kitchen"),
    (kueche(zwei(), ["cake"], teller=2), "teller: nicht zusammen mit cake"),
    (keller([fig()], [], [e("glas", "jar")]), "glas: wer muss jar sein"),
    (keller([fig()], ["jar"], [e("glas", "jar")], glas="leer"), "nicht bei glas leer"),
    (szene([fig()], [], [e("dunkel", None)], set_="square"), "dunkel: nur in Innenraeumen"),
    (keller([fig()], ["jar"], [e("glas", "jar", "banana")]), "steht nicht im satz"),
    (keller([fig()], [], [e("dunkel", None, "banana")]), "steht nicht im satz"),
    (regal(bew=[e("da", "etikett2")], etiketten=["SUGAR"]), "etikett2"),
]


@pytest.mark.parametrize("s,teil", FAELLE)
def test_fehler_in_beiden_pruefungen(s, teil):
    story = [x for x in stadt_story._pruefe_szene(1, s, WELT) if teil in x]
    assert story, stadt_story._pruefe_szene(1, s, WELT)
    if "satz" not in teil:   # Woerter werden vor Blender zu t0: normalisiere sieht kein ab
        roh = {**s, "bewegung": [{**x, "t0": 1.0} for x in s["bewegung"]]} if "bewegung" in s else s
        with pytest.raises(ValueError) as err:
            stadt.normalisiere(roh)
        assert teil in str(err.value) and any(str(err.value) in x for x in story), "gleicher Fehlertext"


def test_gueltige_szenen_und_ohne_neue_felder_unveraendert():
    for s in (keller([fig(aktion="hold")], ["jar"], glas="leer"), regal(etiketten=["SUGAR", "TEA"], bew=[e("da", "etikett2")]),
              regal([fig(aktion="look_up")], "low", glas_hell=True), kueche(zwei(), teller=3),
              keller([fig(aktion="hold")], ["pen", "list"], [e("arm", "kid", None, ziel="vor")]), keller([fig()], [], [e("dunkel", None, None)])):
        assert not stadt_story._pruefe_szene(1, s, WELT)
        roh = {**s, "bewegung": [{**x, "t0": None if x["ab"] is None else 1.0} for x in s["bewegung"]]} if "bewegung" in s else s
        out = stadt.normalisiere(roh)
        assert all(out[k] == s[k] for k in ("glas", "etiketten", "glas_hell", "teller", "viele") if k in s)
    alt = stadt.normalisiere(kueche(zwei(), ["cup"]))
    assert not {"glas", "etiketten", "glas_hell", "teller"} & set(alt)


def test_etikettzeilen_und_schriftgroesse_fuer_jede_laenge():
    for text in ("X" * 24, "A " + "B" * 22, "TWELVE CHARS AND TWELVE", "TEA", "ABCDEFGHIJKLM", "SEA SALT: FINE"):
        teile = glas.zeilen(text)
        assert len(teile) <= 3 and max(map(len, teile)) <= 10 and "".join(teile).replace(" ", "") == text.replace(" ", "")


# ---------- Bild ----------
def px(bild, punkt):
    x, y = bildort(stadt, bild, punkt)
    return x * B, y * H


def innen(bild, punkt):
    x, y = bildort(stadt, bild, punkt)
    return 0.0 <= x <= 1.0 and 0.0 <= y <= 1.0


def test_glas_zu_und_leer(monkeypatch, bau):
    s = keller([fig(aktion="hold")], ["jar"])
    b = bilder(monkeypatch, s)[3]["orte"]
    assert {"req_jar", "glas_deckel", "glas_inhalt"} <= set(b)
    b = bilder(monkeypatch, {**s, "glas": "leer"})[3]["orte"]
    assert "req_jar" in b and not {"glas_deckel", "glas_inhalt"} & set(b)
    assert stadt.LICHTQUELLEN["jar"][0] == "glaslicht"


def test_glas_oeffnet_sich_und_bleibt_im_bild(monkeypatch, bau):
    s = keller([fig(aktion="hold")], ["jar"], [e("arm", "kid", None, ziel="vor"), e("glas", "jar")])
    b = bilder(monkeypatch, s)   # Wort "three" bei 1.0 s = Bild 12; Aufstieg bis 1.8 s
    assert {"glas_deckel", "glas_inhalt"} <= set(b[6]["orte"]) and "glas_flug" not in b[6]["orte"]
    hoehen = []
    for nr in range(13, 21):
        ort, _, skala = b[nr]["orte"]["glas_flug"]
        assert innen(b[nr], ort) and innen(b[nr], (ort[0], ort[1], ort[2] + 0.2 * skala[2])), nr
        hoehen.append(ort[2])
    assert hoehen == sorted(hoehen) and hoehen[-1] > 1.58 * stadt.GROESSE["kid"], "ueber den Kopf"
    assert not {"glas_flug", "glas_inhalt", "glas_deckel"} & set(b[30]["orte"]) and "req_jar" in b[30]["orte"]
    for nr in (3, 18, 33):
        o, _, sk = b[nr]["orte"]["req_jar"]
        assert innen(b[nr], o) and innen(b[nr], (o[0], o[1], o[2] + 0.55 * sk[2]))


def film(monkeypatch, s, i):
    """Die Szene als Nummer i (Kameraabweichung je Rest 0 bis 5); Rueckgabe: Bilder dieser Szene, ab 0 gezaehlt."""
    leer = keller([fig()], [])
    segs = []
    for k, q in enumerate([leer] * i + [s]):
        worte = [[w, 3.0 * k + t, 3.0 * k + t2] for w, t, t2 in WORTE]
        segs.append({"start": 3.0 * k, "dauer": 3.0, "szene": dreid.loese_handlungen(q, worte, 3.0 * k, 3.0 * k + 3.0)})
    job = {"art": "stadt", "fps": FPS, "aufloesung": [720, 1280], "samples": 4, "engine": "BLENDER_EEVEE_NEXT", "dauer": 3.0 * (i + 1),
           "frames": 3 * FPS * (i + 1), "rms": [0.0], "rms_hz": 60, "design": {}, "ausgabe": "x", "segs": segs, "von": 3 * FPS * i}
    return {nr - 3 * FPS * i: b for nr, b in laufe(stadt, monkeypatch, job).items()}


@pytest.mark.parametrize("i", range(6))
@pytest.mark.parametrize("texte", [["SUGAR", "X" * 24], ["GREEN TEA: FREE", "SEA SALT"], ["TEA"]])
def test_etiketten_vor_dem_glas_lesbar_und_ganz_im_bild(monkeypatch, bau, i, texte):
    b = film(monkeypatch, regal(etiketten=texte), i)
    for nr in (0, 9, 18, 27, 35):
        bild = b[nr]
        cp = bild["kamera"]
        kaesten = []
        for k, text in enumerate(texte):
            o, dreh, _ = bild["orte"][f"etikett{k}:{text}"]
            g = bild["orte"][f"etikettglas{k}"][0]
            quer, vor = (math.cos(dreh[2]), math.sin(dreh[2])), (math.sin(dreh[2]), -math.cos(dreh[2]))
            tief = lambda p: (p[0] - g[0]) * vor[0] + (p[1] - g[1]) * vor[1]   # vor der Glasmitte zur Kamera
            assert tief(o) - 0.02 > glas.ETIKETT_R and tief(cp) > tief(o), "Schild vor Huelle und Fuellung, Kamera davor"
            ecken_ = [px(bild, (o[0] + a * quer[0] * glas.ETIKETT_B / 2, o[1] + a * quer[1] * glas.ETIKETT_B / 2,
                                o[2] + c * glas.ETIKETT_H / 2)) for a in (-1, 1) for c in (-1, 1)]
            xs, ys = [p[0] for p in ecken_], [p[1] for p in ecken_]
            assert 0.05 * B <= min(xs) and max(xs) <= 0.95 * B, (i, nr, min(xs), max(xs))
            assert 0.40 * H <= min(ys) and max(ys) <= 0.75 * H
            assert px(bild, o)[1] - px(bild, (o[0], o[1], o[2] + glas.versal(glas.zeilen(text))))[1] >= 28
            glas_x = [px(bild, (g[0] + a * quer[0] * glas.ETIKETT_R, g[1] + a * quer[1] * glas.ETIKETT_R, g[2]))[0] for a in (-1, 1)]
            deckel = px(bild, (g[0], g[1], g[2] + 0.63 * glas.ETIKETT_JAR_H))[1]
            assert 0.03 * B <= min(glas_x) and max(glas_x) <= 0.97 * B and deckel > 0.33 * H, "Glas ganz im Bild, unter den Untertiteln"
            kaesten.append((min(xs), max(xs), min(glas_x), max(glas_x)))
        if len(kaesten) == 2:
            a, c = kaesten
            assert a[1] < c[0] and a[3] < c[2], "nebeneinander, keins vor dem anderen"
    assert 2 * glas.ETIKETT_R < glas.ETIKETT_JAR_H, "hoeher als breit"


def test_zweites_schild_erst_auf_das_wort(monkeypatch, bau):
    b = bilder(monkeypatch, regal(etiketten=["SUGAR", "TEA"], bew=[e("da", "etikett2")]))
    assert "etikett1:TEA" not in b[6]["orte"] and "etikett1:TEA" in b[24]["orte"] and "etikettglas1" in b[6]["orte"]


def koepfe_frei(bild, rand):
    """Koepfe samt Haar (Breite aus stadt.HALB, Scheitel aus OBEN) mit Rand im Bild."""
    out = {}
    for name, (f, _, _) in bild["orte"].items():
        if name.startswith("block_"):
            fid = name[6:]
            g = stadt.GROESSE[fid]
            for a in (-1, 1):
                x, y = px(bild, (f[0] + a * stadt.HALB[fid] * g, f[1] - 0.45 * g, f[2] + (stadt.OBEN[fid] - 0.5) * g))
                assert rand * B <= x <= (1 - rand) * B, (fid, x)
            out[fid] = px(bild, (f[0], f[1], f[2] + stadt.OBEN[fid] * g))[1]
            assert out[fid] > 0.2 * H, (fid, out[fid])
    return out


def paar(n):
    return [[], [fig("kid", "mitte", "look_up")], [fig("kid", "links", "talk"), fig("shopkeeper", "rechts", "hold")]][n]


@pytest.mark.parametrize("i", range(6))
@pytest.mark.parametrize("n", [0, 1, 2])
@pytest.mark.parametrize("kamera", ["wide", "medium", "low"])
def test_regal_helles_glas_oben_und_koepfe_ganz(monkeypatch, bau, kamera, n, i):
    zeit = ("tag", "abend", "nacht")[i % 3]
    figs = paar(n)
    s = keller(figs, ["jar", "list"] if n == 2 else ["jar"], None, viele="jar", kamera=kamera, glas_hell=True, zeit=zeit)
    b = film(monkeypatch, s, i)
    for nr in (0, 18, 35):
        o = b[nr]["orte"]["regal_hell"][0]
        mitte = (o[0], o[1], o[2] + 0.28 * glas.HELL_GR)
        x, y = px(b[nr], mitte)
        assert 0.14 * H <= y <= 0.22 * H and 0.1 * B < x < 0.9 * B, (x, y / H)
        scheitel = koepfe_frei(b[nr], 0.04)
        assert len(scheitel) == n and all(v > px(b[nr], (o[0], o[1], o[2]))[1] for v in scheitel.values()), "Glas frei"
        ox = o[0] - glas.REGAL[glas.HELL_PLATZ][0]
        assert 0.0 < px(b[nr], (ox, glas.REGAL_Y - 0.45, glas.DECKE_Z))[1] < 0.14 * H, "Decke ueber der obersten Reihe"


@pytest.mark.parametrize("n", [1, 2])
def test_regal_medium_naeher_als_wide(monkeypatch, bau, n):
    hoch = {}
    for kamera in ("medium", "wide"):
        b = bilder(monkeypatch, regal(paar(n), kamera))[0]
        f = b["orte"]["block_kid"][0]
        hoch[kamera] = px(b, f)[1] - px(b, (f[0], f[1], f[2] + 2.0))[1]
    assert hoch["medium"] > 1.1 * hoch["wide"], hoch


def test_regal_alle_bretter_voll():
    assert len(glas.REGAL) == 40 and len(glas.REGAL_Z) == 5
    assert glas.REGAL_HB - max(glas.REGAL_X) - 0.17 * glas.REGAL_GR < 0.2, "kein leeres Brettende"
    assert glas.DECKE_Z - glas.REGAL_Z[-1] - 0.56 * glas.HELL_GR < 0.2, "Decke direkt darueber"


@pytest.mark.parametrize("i", range(6))
@pytest.mark.parametrize("kamera", ["wide", "medium"])
def test_teller_zaehlbar_und_frei(monkeypatch, bau, kamera, i):
    b = film(monkeypatch, kueche(zwei(), teller=4, kamera=kamera), i)
    for nr in (0, 18, 35):
        orte = b[nr]["orte"]
        spannen = []
        for k in range(4):
            o = orte[f"teller{k}"][0]
            links, rechts = (px(b[nr], (o[0] + s * glas.TELLER_R, o[1], o[2]))[0] for s in (-1, 1))
            hinten, vorn = (px(b[nr], (o[0], o[1] + s * glas.TELLER_R, o[2] + 0.05))[1] for s in (1, -1))
            assert 0 <= links < rechts <= B and 0 < hinten < vorn < H
            assert rechts - links >= 50 and vorn - hinten >= 14, "gross genug zum Zaehlen"
            spannen.append((links, rechts))
            cp = b[nr]["kamera"]
            ziel = tuple(a + c for a, c in zip(cp, b[nr]["blick"]))
            for name, (f, _, _) in orte.items():
                if name.startswith("block_"):
                    assert stadt.tiefe(cp, ziel, o) + glas.TELLER_R < stadt.tiefe(cp, ziel, f), "Teller steht vor der Figur"
        assert len(koepfe_frei(b[nr], 0.04)) == 2
        spannen.sort()
        assert all(a[1] < c[0] for a, c in zip(spannen, spannen[1:])), "einzeln"


def test_stift_in_der_hand_und_zettel_in_der_anderen(monkeypatch, bau):
    s = keller([fig("shopkeeper", aktion="hold")], ["pen", "list"], kamera="low")
    b = bilder(monkeypatch, s)[12]
    stift, zettel = b["orte"]["req_pen"][0], b["orte"]["req_list"][0]
    assert innen(b, stift) and innen(b, zettel) and (stift[0] > zettel[0]) and stift[2] > 0.3


def test_dunkel_weich_bis_zum_ende(monkeypatch, bau):
    b = bilder(monkeypatch, keller([fig()], [], [e("dunkel", None)]))
    werte = [b[nr]["dunkel"][0] for nr in sorted(b)]
    assert werte[0] == werte[11] == 0.0 and werte == sorted(werte) and 0.0 < werte[24] < 1.0 and werte[-1] > 0.99
    b = bilder(monkeypatch, keller([fig()], [], [e("dunkel", None, None)]))
    assert b[0]["dunkel"][0] == 0.0 and b[35]["dunkel"][0] > 0.99
    assert "dunkel" not in bilder(monkeypatch, keller([fig()], []))[20]


def test_auftrag_behaelt_die_neuen_felder():
    from pathlib import Path
    text = (Path(__file__).parents[1] / "probe" / "bildton_job.py").read_text()
    assert all(f'"{k}"' in text for k in ("glas", "etiketten", "glas_hell", "teller"))


@pytest.mark.parametrize("tempo", [None, {}])
def test_film_mit_allem_nichts_bleibt_stehen(monkeypatch, bau, tempo):
    teile = [keller([fig(aktion="hold")], ["jar"], [e("glas", "jar")]), regal(etiketten=["SUGAR"]), kueche(zwei(), teller=2),
             keller([fig()], [], [e("dunkel", None)]), keller([fig(aktion="hold")], ["jar"])]
    segs = []
    for k, s in enumerate(teile):
        worte = [[w, 3.0 * k + t, 3.0 * k + t2] for w, t, t2 in WORTE]
        segs.append({"start": 3.0 * k, "dauer": 3.0, "szene": dreid.loese_handlungen(s, worte, 3.0 * k, 3.0 * k + 3.0)})
    job = {"art": "stadt", "fps": FPS, "aufloesung": [720, 1280], "samples": 4, "engine": "BLENDER_EEVEE_NEXT", "dauer": 15.0,
           "frames": 15 * FPS, "rms": [0.0], "rms_hz": 60, "design": {}, "ausgabe": "x", "segs": segs}
    if tempo is not None:
        job["tempo"] = tempo
    b = laufe(stadt, monkeypatch, job)
    neu = lambda nr: {n for n in b[nr]["orte"] if n.startswith(("glas_", "regal_", "etikett", "teller"))}
    assert neu(3) == {"glas_deckel", "glas_inhalt"} and "teller0" in neu(80) and neu(80) == {"teller_tisch", "teller0", "teller1"}
    assert not neu(118) and "dunkel" in b[143] and "dunkel" not in b[150] and neu(150) == {"glas_deckel", "glas_inhalt"}
    assert neu(50) == {"regal_platz", "etikettglas0", "etikett0:SUGAR"}
