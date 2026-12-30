"""Szenenfeld `umriss`, durchgestrichene Aufschrift ("=") und Lesbarkeit von elder/giant ohne Blender."""
import json
import math
import re
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from .stadt_attrappe import Ding, bildort
from .test_stadt_figuren_neu import WELT, Teil, bild, fig, film, nachbau
from .test_stadt_im_bett import echte_figuren, punkte, stumm, unter
from .test_stadt_nebel import stadt

import stadt_figuren  # noqa: E402  (Pfad setzt test_stadt_nebel)
import stadt_sets  # noqa: E402

from autopilot import stadt_story  # noqa: E402


def tuer(wer="bruno", andere=None, **kw):
    figuren = [fig(wer)] + ([fig(andere, "links")] if andere else [])
    return bild(**{"figuren": figuren, "set": "house_front", "zeit": "nacht", "kamera": "medium", "requisiten": ["door_open"], "sprecher": None,
                   "umriss": wer, **kw})


# ---------- umriss: Regeln ----------
@pytest.mark.parametrize("kw", [
    {"set": "bedroom"}, {"zeit": "tag"}, {"zeit": "abend"}, {"requisiten": []}, {"requisiten": ["door_closed"]},
    {"requisiten": ["door_open", "mirror"]}, {"requisiten": ["door_open", "sofa"]}, {"umriss": "nobody"}, {"umriss": "emma"}, {"umriss": None},
    *({"kamera": k} for k in ("close", "low", "detail", "over_shoulder", "tracking", "above", "high")),
    {"sprecher": "bruno"}, {"figuren": [fig("bruno", aktion="walk")]}, {"figuren": [fig("bruno"), fig("mum"), fig("max")]},
    {"figuren": [fig("bruno"), fig("mum")], "zuletzt": "mum"}, {"figuren": [fig("bruno"), fig("mum"), fig("max")], "reihe": True},
    {"requisiten": ["door_open", "box", "lantern"], "auf": "box"}, {"im_bett": "bruno"}, {"menge": True}, {"alle_laternen": True}])
def test_abgelehnt(kw):
    s = {**tuer(), **kw}
    with pytest.raises(ValueError):
        stadt.normalisiere(s)
    fehler = stadt_story._pruefe_szene(3, s, WELT)
    assert any(f.startswith("szene 3: ") and re.search("umriss|im_bett|auf ", f) for f in fehler), fehler


@pytest.mark.parametrize("kw", [
    {}, {"kamera": "wide"}, {"andere": "mum", "sprecher": "mum"}, {"andere": "mum", "requisiten": ["lantern", "door_open"]},
    *({"wer": n} for n in ("mayor", "elder", "giant", "stranger", "pup_a"))])
def test_erlaubt(kw):
    s = tuer(**kw)
    assert stadt.normalisiere(s)["umriss"] == s["umriss"]
    assert stadt_story._pruefe_szene(1, {**s, "satz": "a b"}, WELT) == []


def test_autor_kennt_die_felder_nicht_probe_schon():
    assert "umriss" not in stadt.normalisiere(bild([fig("bruno")], set="house_front"))
    for serie, linie in (("town", "A"), ("emma", "E")):
        prompt = json.dumps(stadt_story._prompt(WELT, stadt_story._plane(linie, [], WELT), []))
        assert not re.search(r"\bumriss\b", prompt + json.dumps(stadt_story.folge_schema(WELT, serie)))
    from probe import bildton_job
    assert "umriss" in bildton_job.SZENE_FELDER


# ---------- umriss: Bild ----------
def merkend():
    """Figurenmodul ohne Formen, das je Bau notiert, ob als Silhouette gebaut wurde."""
    modul, gebaut = stumm(), []
    alt = modul.baue_figur

    def baue(n, w=None, farbe=None):
        gebaut.append((n, bool(stadt.sets.AKT.get("ton"))))
        return alt(n, w, farbe)
    modul.baue_figur = baue
    return modul, gebaut


def test_folgeszene_wieder_normal(monkeypatch):
    modul, gebaut = merkend()
    normal = tuer()
    del normal["umriss"]
    szenen, _, bilder = film(monkeypatch, [tuer(), normal, tuer(kamera="wide")], tempo=False, leute=modul)
    assert sorted(gebaut) == [("bruno", False), ("bruno", True)]
    for nr, b in bilder.items():
        i = min(int(nr / 5 // 4.0), len(szenen) - 1)   # je Szene 4 s
        da = set(b["orte"])
        if "umriss" in szenen[i]:
            assert {"umriss_bruno", "tuerlicht"} <= da and "fig_bruno" not in da
            assert b["orte"]["req_door_open"][2] == stadt.umriss_tuer("bruno")
        else:
            assert "fig_bruno" in da and not {"umriss_bruno", "tuerlicht"} & da
            assert b["orte"]["req_door_open"][2] == (0.56, 0.6, 0.56)


def test_ohne_feld_kein_tuerlicht(monkeypatch):
    s = tuer()
    del s["umriss"]
    *_, bilder = film(monkeypatch, [s], leute=stumm())
    assert all("tuerlicht" not in b["orte"] for b in bilder.values())


def test_eine_farbe_eigene_meshes(monkeypatch):
    bpy = MagicMock()
    monkeypatch.setattr(stadt_sets, "bpy", bpy)
    monkeypatch.setattr(stadt_sets, "bmesh", MagicMock(), raising=False)
    for name in ("_ZMAT_UMRISS", "_MESH"):
        monkeypatch.setattr(stadt_sets, name, {})
    monkeypatch.setattr(stadt_sets.figur, "matte", lambda farbe, rau=0.85: farbe)
    monkeypatch.setitem(stadt_sets.AKT, "ton", True)
    dunkel = stadt_sets.mat("#FFFFFF")
    assert stadt_sets.mat("@fenster") is dunkel and stadt_sets.mat("#2A1F1B") is dunkel
    stadt_sets._mesh("k", lambda bm: None, "#FFFFFF")
    stadt_sets.AKT["ton"] = False
    assert stadt_sets.mat("#FFFFFF") == "#FFFFFF"
    stadt_sets._mesh("k", lambda bm: None, "#FFFFFF")
    assert len(stadt_sets._MESH) == 2
    assert max(int(stadt_sets.UMRISS[i:i + 2], 16) for i in (1, 3, 5)) < 24


@pytest.mark.parametrize("andere", [None, "mum", "mayor"])
@pytest.mark.parametrize("kamera", ["wide", "medium"])
@pytest.mark.parametrize("wer", sorted(set(stadt.FIGUREN) - {"doll"}))   # doll: kein umriss (test_stadt_puppen)
def test_form_vor_der_oeffnung(monkeypatch, wer, kamera, andere):
    if andere == wer:
        andere = "bruno"
    if wer == "giant" and andere:
        andere = "bruno"   # neben dem giant stehen nur kleine Figuren
    teile, gebaut = echte_figuren(monkeypatch)
    *_, bilder = film(monkeypatch, [tuer(wer, andere, kamera=kamera, sprecher=andere)], tempo=False, leute=stadt_figuren)
    sx, sy, sz = stadt.umriss_tuer(wer)
    tx, ty = stadt.UMRISS_TUER
    for b in (bilder[0], bilder[max(bilder)]):
        def rahmen(name):
            f, halter = gebaut[name], b["orte"][("umriss_" if name == wer else "fig_") + name]
            eigene = [t for t in teile if unter(t, [f["wurzel"]]) and not unter(t, [f["schwanz"]] if isinstance(f["schwanz"], Teil) else [])]
            p = [bildort(stadt, b, q) for t in eigene if not t.hide_render and hasattr(t, "achsen") for q in punkte(t, halter)]
            return min(x for x, _ in p), max(x for x, _ in p), min(y for _, y in p), max(y for _, y in p)
        ecken = [bildort(stadt, b, (tx + q * 0.59 * sx, ty + 0.105 * sy, z)) for q in (-1, 1) for z in (0.0, 2.48 * sz)]
        links, rechts, oben = min(x for x, _ in ecken), max(x for x, _ in ecken), min(y for _, y in ecken)
        x0, x1, y0, y1 = rahmen(wer)
        assert links < x0 and x1 < rechts and oben < y0, (links, x0, x1, rechts, oben, y0)
        assert 0.0 <= links and rechts <= 1.0 and y1 <= 0.97
        assert y1 - y0 > 0.12   # auf Handygroesse erkennbar
        if andere:
            a0, a1, b0, b1 = rahmen(andere)
            assert a1 <= x0 + 0.01, (a1, x0)
            assert a0 >= 0.0 and b1 <= 1.0 and b0 >= stadt.GESICHT_OBEN - 0.02


def test_kein_schnitt_auf_das_gesicht(monkeypatch):
    s = tuer(andere="mum", sprecher="mum")
    *_, bilder = film(monkeypatch, [s], sekunden=8.0, leute=stumm())
    assert max(b["linse"] for b in bilder.values()) <= min(b["linse"] for b in bilder.values()) * 1.1


# ---------- Aufschrift "=" ----------
def test_aufschrift_bleibt_nur_bei_letter_und_photo():
    req = ["letter", "photo", "box"]
    voll = "A" * stadt.MAX_TEXT
    out = stadt._aufschrift({"letter": "=" + voll, "photo": "=TEST", "box": "=TEST"}, req)
    assert out == {"letter": "=" + voll, "photo": "=TEST", "box": "TEST"}
    assert stadt._schildtext("=TEST") == "TEST"
    assert stadt._aufschrift({"letter": "~TEST"}, req) == {"letter": "~TEST"}
    assert stadt._aufschrift({"letter": "="}, req) == {}
    ort = stadt_sets.AUFSCHRIFT_ORT["letter"]
    assert stadt.schild_ecken(ort, "=abcdef ghijk", (0, 0, 0)) == stadt.schild_ecken(ort, "abcdef ghijk", (0, 0, 0))


@pytest.mark.parametrize("aufschrift,gut", [
    ({"letter": "=TEST"}, True), ({"letter": "=" + "A" * 24}, True), ({"photo": "=TEST"}, True), ({"letter": "=" + "A" * 25}, False),
    ({"letter": "="}, False), ({"box": "=TEST"}, False), ({"letter": "=~TEST"}, False)])
def test_aufschrift_im_drehbuch(aufschrift, gut):
    s = bild([fig("bruno")], set="kitchen", requisiten=list(aufschrift), aufschrift=aufschrift, satz="a b", kamera="medium")
    fehler = [f for f in stadt_story._pruefe_szene(1, s, WELT) if "aufschrift" in f]
    assert not fehler if gut else fehler, fehler
    assert all("=" not in t for t in stadt_story._aufschriften(s)) or not gut


def male(monkeypatch, req, text):
    """aufschrift() mit nachgebauten Grundformen: (Kaesten, Schrifttext). Die Schrift ist 3.0 x 1.0 vor dem Skalieren."""
    kaesten, texte = [], []
    monkeypatch.setattr(stadt_sets, "bpy", MagicMock())
    monkeypatch.setattr(stadt_sets, "kasten", lambda pos, groesse, farbe, bevel=0.05, eltern=None, rot=None: kaesten.append((pos, groesse, farbe, rot)))
    monkeypatch.setattr(stadt_sets, "strang", lambda *a, **k: None)
    monkeypatch.setattr(stadt_sets, "_textkurve", lambda t, farbe, font=None: texte.append(t) or MagicMock())

    def obj(*a, **k):
        o = Ding()
        o.bound_box = [(-1.5, -0.5, 0), (1.5, 0.5, 0)]
        return o
    monkeypatch.setattr(stadt_sets, "_obj", obj)
    stadt_sets.aufschrift(req, text)
    return kaesten, texte


@pytest.mark.parametrize("req", ["letter", "photo"])
def test_roter_strich_vor_der_schrift(monkeypatch, req):
    x, y, z, b, h, farbe = stadt_sets.AUFSCHRIFT_ORT[req]
    (schild, strich), texte = male(monkeypatch, req, "=TEST")
    assert texte == ["TEST"] and schild[2] == farbe
    breite = 3.0 * min(b * 0.9 / 3.0, h * 0.82)
    assert strich[2] == stadt_sets.STRICH_FARBE and breite * 1.1 <= strich[1][0] <= b * 1.06
    assert strich[1][2] >= 0.15 * h and strich[0][1] < y - 0.018 and 0.05 < abs(strich[3][1]) < 0.4
    for ohne in ("TEST", "~TEST"):
        kaesten, _ = male(monkeypatch, req, ohne)
        assert len(kaesten) == 1


def test_zwei_zeilen_zwei_striche(monkeypatch):
    kaesten, texte = male(monkeypatch, "letter", "=abcdefg hijklmn")
    assert "\n" in texte[0] and len(kaesten) == 3


@pytest.mark.parametrize("req, hand", [("letter", True), ("photo", False), ("box", False)])
def test_handschrift_nur_im_brief(monkeypatch, req, hand):
    male(monkeypatch, req, "TEST")
    geladen = [a.args[0] for a in stadt_sets.bpy.data.fonts.load.call_args_list]
    assert (stadt_sets.HANDSCHRIFT in geladen) == hand
    assert Path(stadt_sets.HANDSCHRIFT).is_file() and Path(stadt_sets.HANDSCHRIFT).with_name("OFL.txt").is_file()


# ---------- elder und giant ----------
def helligkeit(farbe):
    r, g, b = (int(farbe[i:i + 2], 16) / 255 for i in (1, 3, 5))
    r, g, b = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in (r, g, b))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


@pytest.mark.parametrize("name", ["elder", "giant"])
def test_fell_dunkler_akzente_hell(name):
    p, rahmen = stadt_figuren.STECKBRIEF[name], [helligkeit(stadt_figuren.STECKBRIEF[n]["fell"]) for n in ("mayor", "mum")]
    fell = helligkeit(p["fell"])
    assert min(rahmen) <= fell <= max(rahmen)
    for farbe in (p["hell"], p["pfote"], p.get("braue", "#FFFFFF")):
        assert helligkeit(farbe) >= 2.5 * fell


def test_brille_dick_und_dunkel(monkeypatch):
    nachbau(monkeypatch)
    ringe = []
    alt = stadt_figuren.bogen
    monkeypatch.setattr(stadt_figuren, "bogen", lambda *a, **k: (ringe.append(a), alt(*a, **k))[1])
    stadt_figuren.baue_figur("elder")
    brille = [a for a in ringe if a[5] == stadt_figuren.BRILLE_ALT]
    assert len(brille) == 2 and all(a[2] >= 0.02 for a in brille)
    assert helligkeit(stadt_figuren.BRILLE_ALT) * 6 < helligkeit(stadt_figuren.STECKBRIEF["elder"]["fell"])


def test_zipfel_haengt_seitlich(monkeypatch):
    teile = nachbau(monkeypatch)
    stadt_figuren.baue_figur("giant")
    x, z, r = stadt_figuren.BOMMEL
    bommel = [t for t in teile if tuple(t.location) == (x, 0, z)]
    assert len(bommel) == 1
    assert x + r > 0.66 + 0.1 and z < 0.0   # neben dem Kopf, unter dem Muetzenrand
    assert x + r <= stadt.HALB["giant"] + 0.1
    hoehen = [p[1] for p in stadt_figuren.MUETZE]
    assert hoehen.index(max(hoehen)) not in (0, len(hoehen) - 1)   # erst hinauf, dann herunter
