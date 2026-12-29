"""Einmachglas, Glasregal, Teller, Stift und Dunkelwerden: Fehlerfaelle in beiden Pruefungen und Projektion ins Bild (ohne Blender)."""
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
        assert len(teile) <= 2 and max(map(len, teile)) <= 16 and "".join(teile).replace(" ", "") == text.replace(" ", "")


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


def test_regal_etiketten_lesbar_und_zweites_erst_auf_das_wort(monkeypatch, bau):
    texte = ["SUGAR", "X" * 24]
    b = bilder(monkeypatch, regal(etiketten=texte, bew=[e("da", "etikett2")]))
    zweites = f"etikett1:{texte[1]}"
    assert zweites not in b[6]["orte"] and zweites in b[24]["orte"]
    assert 25 <= len(glas.REGAL) <= 40 and 3 <= len(glas.REGAL_Z) <= 5
    for nr in (24, 35):
        for k, text in enumerate(texte):
            o = b[nr]["orte"][f"etikett{k}:{text}"][0]
            oben, unten = (px(b[nr], (o[0], o[1], o[2] + d * glas.ETIKETT_H / 2))[1] for d in (1, -1))
            assert 0.40 * H <= oben < unten <= 0.75 * H, (k, oben, unten)
            cap = glas.versal(glas.zeilen(text))
            assert px(b[nr], o)[1] - px(b[nr], (o[0], o[1], o[2] + cap))[1] >= 28
            for s in (-1, 1):
                assert 0 <= px(b[nr], (o[0] + s * glas.ETIKETT_B / 2, o[1], o[2]))[0] <= B


@pytest.mark.parametrize("kamera", ["low", "medium", "wide"])
def test_helles_glas_im_bild_und_frei_ueber_der_figur(monkeypatch, bau, kamera):
    b = bilder(monkeypatch, regal([fig("kid", "mitte", "look_up")], kamera, glas_hell=True))
    assert "regal_platz" not in b[3]["orte"]
    for nr in (0, 18, 35):
        o = b[nr]["orte"]["regal_hell"][0]
        unten, oben = (o[0], o[1], o[2]), (o[0], o[1], o[2] + 0.56 * glas.HELL_GR)
        assert innen(b[nr], unten) and innen(b[nr], oben) and px(b[nr], oben)[1] > 0.2 * H, "unter den Untertiteln"
        f = b[nr]["orte"]["block_kid"][0]
        scheitel = px(b[nr], (f[0], f[1], f[2] + stadt.OBEN["kid"] * stadt.GROESSE["kid"]))[1]
        assert px(b[nr], unten)[1] < scheitel - 10, "Figur verdeckt das Glas nicht"


@pytest.mark.parametrize("kamera", ["wide", "medium"])
def test_teller_zaehlbar_und_frei(monkeypatch, bau, kamera):
    b = bilder(monkeypatch, kueche(zwei(), teller=4, kamera=kamera))
    for nr in (0, 18, 35):
        orte = b[nr]["orte"]
        spannen = []
        for k in range(4):
            o = orte[f"teller{k}"][0]
            links, rechts = (px(b[nr], (o[0] + s * glas.TELLER_R, o[1], o[2]))[0] for s in (-1, 1))
            hinten, vorn = (px(b[nr], (o[0], o[1] + s * glas.TELLER_R, o[2] + 0.05))[1] for s in (1, -1))
            assert 0 <= links < rechts <= B and 0 < hinten < vorn < H
            assert rechts - links >= 70 and vorn - hinten >= 18, "gross genug zum Zaehlen"
            spannen.append((links, rechts))
            cp = b[nr]["kamera"]
            ziel = tuple(a + c for a, c in zip(cp, b[nr]["blick"]))
            for name, (f, _, _) in orte.items():
                if name.startswith("block_"):
                    assert stadt.tiefe(cp, ziel, o) + glas.TELLER_R < stadt.tiefe(cp, ziel, f), "Teller steht vor der Figur"
                    assert 0 < px(b[nr], (f[0], f[1], 1.4))[0] < B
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


@pytest.mark.parametrize("kamera", ["wide", "medium", "low", "detail"])
def test_alle_regalglaeser_im_bild(monkeypatch, bau, kamera):
    b = bilder(monkeypatch, regal(kamera=kamera))
    for nr in (0, 35):
        assert all(innen(b[nr], (x, y, z + d)) for x, y, z in glas.REGAL for d in (0.0, 0.56))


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
