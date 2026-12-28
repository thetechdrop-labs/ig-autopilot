"""Blockfiguren ohne Blender: small_kid und tutor, die Bewegungsarten haar, alt, groesse und licht."""
import copy
import math

import pytest

from .stadt_attrappe import Ding, laufe
from .test_stadt_block import Figuren, Teil, bau, ecken, haengt_an  # noqa: F401  (bau ist eine Fixture)
from .test_stadt_nebel import stadt, stadt_sets  # noqa: F401

import stadt_block  # noqa: E402
import stadt_schule  # noqa: E402

from autopilot import dreid, stadt_story  # noqa: E402

WELT = stadt_story.lade_welt()
SATZ = "one two three four five six seven eight"
WORTE = [[w, 0.35 * k, 0.35 * k + 0.3] for k, w in enumerate(SATZ.split())]
FPS = 12
VORHER, NACHHER = 2, 33   # vor "three" (0.7 s) und lange danach


def fig(fid="kid", platz="mitte", aktion="idle"):
    return {"id": fid, "ausdruck": "neutral", "aktion": aktion, "platz": platz}


def szene(figs, bew, req=(), set_="school", stil="block", **kw):
    s = {"satz": SATZ, "set": set_, "zeit": "tag", "figuren": figs, "menge": False, "requisiten": list(req), "kamera": "medium",
         "sprecher": None, **kw}
    if stil:
        s["stil"] = stil
    if bew is not None:
        s["bewegung"] = bew
    return s


def e(art, wer, ziel=None, ab="three", **kw):
    return {"art": art, "wer": wer, "ab": ab, **({"ziel": ziel} if ziel is not None else {}), **kw}


@pytest.fixture
def kugeln(bau, monkeypatch):
    monkeypatch.setattr(stadt_sets, "kugel", lambda pos, achsen, farbe, eltern=None, **kw: Teil(pos, eltern, form=(achsen,), farbe=farbe))


def lauf(monkeypatch, s, stand=None):
    """Bilder einer Szene; stand(figuren) wird je Bild als "mehr" mitgeschrieben. Die Blockfiguren laufen mit dem echten bewege."""
    s = dreid.loese_handlungen(s, WORTE, 0.0, 3.0)
    job = {"art": "stadt", "fps": FPS, "aufloesung": [720, 1280], "samples": 4, "engine": "BLENDER_EEVEE_NEXT", "dauer": 3.0,
           "frames": 3 * FPS, "rms": [0.0], "rms_hz": 60, "design": {}, "ausgabe": "x", "segs": [{"start": 0.0, "dauer": 3.0, "szene": s}]}
    gebaut, echt = {}, stadt_block.baue_figur

    def baue(name, wurzel=None, farbe=None, **kw):
        f = echt(name, wurzel, farbe, **kw)
        gebaut.setdefault(name, f)
        return f
    monkeypatch.setattr(stadt_block, "baue_figur", baue)
    try:
        return laufe(stadt, monkeypatch, job, leute=Figuren(), nach_bild=(lambda: stand(gebaut)) if stand else None), gebaut
    finally:
        monkeypatch.setattr(stadt_block, "baue_figur", echt)


def ort(bild, name):
    return bild["orte"].get(name)


def regeln(s, anfang="bewegung"):
    """Beide Pruefungen lehnen ab; Rueckgabe: die Fehler von stadt_story."""
    with pytest.raises(ValueError, match=anfang):
        stadt.normalisiere(dreid.loese_handlungen(copy.deepcopy(s), WORTE, 0.0, 3.0))
    fehler = [f for f in stadt_story._pruefe_szene(1, s, WELT) if anfang in f]
    assert fehler
    return fehler


# ---------- neue Figuren ----------
def test_kleines_kind_ist_deutlich_kleiner_und_anders_angezogen(bau):
    klein, gross = stadt_block.MENSCH["small_kid"], stadt_block.MENSCH["kid"]
    assert stadt.GROESSE["small_kid"] / stadt.GROESSE["kid"] == pytest.approx(0.75)
    assert klein["kleid"] != gross["kleid"] and klein["hose"] != gross["hose"] and klein["haar"] != gross["haar"]


def test_lehrerin_hat_knoten_und_eigene_farben(bau):
    f = bau.baue("tutor")
    andere = [stadt_block.MENSCH[n] for n in ("woman", "mother")]
    assert all(stadt_block.MENSCH["tutor"][k] not in [a[k] for a in andere] for k in ("haar", "kleid"))
    oben = [t for t in bau.teile if t.parent is f["kopf"] and t.farbe == stadt_block.MENSCH["tutor"]["haar"] and t.location.z > 1.2]
    assert oben, "Haarknoten ueber dem Scheitel"


@pytest.mark.parametrize("fid", ["small_kid", "tutor"])
def test_neue_figuren_nur_mit_stil_block(fid):
    with pytest.raises(ValueError, match="nur mit stil block"):
        stadt.normalisiere(szene([fig(fid)], None, stil=None))
    assert any("nur mit stil block" in f for f in stadt_story._pruefe_szene(1, szene([fig(fid)], None, stil=None), WELT))
    assert not stadt_story._pruefe_szene(1, szene([fig(fid)], None), WELT)


# ---------- ohne die neuen Felder ----------
def test_ohne_neue_felder_keine_zusatzteile(monkeypatch, bau, kugeln):
    figs = [fig("small_kid", "links"), fig("tutor", "rechts")]
    b, gebaut = lauf(monkeypatch, szene(figs, None))
    ohne_teile = len(bau.teile)
    assert not any("grau" in f["teile"] or "oben" in f["teile"] for f in gebaut.values())
    assert not [n for n in b[VORHER]["orte"] if n.startswith("licht")]
    bau.teile.clear()
    monkeypatch.setattr(stadt_schule, "stelle", lambda *a, **k: None)
    monkeypatch.setattr(stadt_schule, "faktor", lambda *a, **k: 1.0)
    ohne, _ = lauf(monkeypatch, szene(figs, None))
    assert len(bau.teile) == ohne_teile and ohne == b


# ---------- haar ----------
@pytest.mark.parametrize("fid", stadt.bew.ALTERBAR)
def test_haar_wird_grau_und_brauen_gehen_mit(monkeypatch, bau, fid):
    def stand(gebaut):
        paare = gebaut[fid]["teile"]["grau"]
        return [(not a.hide_render, not b.hide_render) for a, b in paare]
    b, gebaut = lauf(monkeypatch, szene([fig(fid)], [e("haar", fid, "grau")]), stand)
    paare = gebaut[fid]["teile"]["grau"]
    assert b[VORHER]["mehr"] == [(True, False)] * len(paare) and b[NACHHER]["mehr"] == [(False, True)] * len(paare)
    halb = b[11]["mehr"]   # mitten im Uebergang
    assert (True, False) in halb and (False, True) in halb
    brauen = [br for br, _ in gebaut[fid]["brauen"]]
    assert sum(a.parent in brauen for a, _ in paare) == 2, "Brauen gehen mit"
    assert any(a.farbe != g.farbe for a, g in paare if a.parent is gebaut[fid]["kopf"])
    assert all(a.parent is g.parent and tuple(a.location) == tuple(g.location) and a.form == g.form for a, g in paare)


@pytest.mark.parametrize("bew,vorher,nachher", [([e("haar", "kid", "eigen")], True, False), ([e("haar", "kid", "grau", None)], True, True),
                                                ([e("haar", "kid", "grau", "two"), e("haar", "kid", "eigen", "six")], False, False)])
def test_haar_zustaende(monkeypatch, bau, bew, vorher, nachher):
    b, _ = lauf(monkeypatch, szene([fig()], bew), lambda g: not g["kid"]["teile"]["grau"][0][1].hide_render)
    assert (b[0]["mehr"], b[35]["mehr"]) == (vorher, nachher)


# ---------- alt ----------
def haltung(fid):
    def stand(gebaut):
        f = gebaut[fid]
        stock = f["teile"]["stock"][1]
        return dict(neigung=f["teile"]["oben"].rotation_euler[0], kopf_z=f["kopf"].location.z, nick=f["kopf"].rotation_euler[0],
                    stock=any(not o.hide_render for o in stock), beine=[tuple(x.rotation_euler) for x in f["beine"]])
    return stand


@pytest.mark.parametrize("fid", stadt.bew.ALTERBAR)
def test_alt_beugt_den_oberkoerper_mit_stock(monkeypatch, bau, fid):
    b, gebaut = lauf(monkeypatch, szene([fig(fid)], [e("alt", fid, "an")]), haltung(fid))
    vor, nach = b[VORHER]["mehr"], b[NACHHER]["mehr"]
    assert vor["neigung"] == 0 and not vor["stock"]
    assert nach["neigung"] == pytest.approx(stadt_schule.KIPP) and nach["stock"]
    assert nach["kopf_z"] < vor["kopf_z"] - 0.1
    assert nach["nick"] == pytest.approx(vor["nick"] - stadt_schule.KIPP, abs=0.1), "Gesicht bleibt zur Kamera"
    assert nach["beine"] == vor["beine"], "die Beine bleiben stehen"
    f = gebaut[fid]
    assert all(a.parent is f["teile"]["oben"] for a, _ in f["arme"]) and f["kopf"].parent is f["teile"]["oben"]
    assert not any(haengt_an(x, f["teile"]["oben"]) for x in f["beine"])


def test_alt_aus_richtet_wieder_auf(monkeypatch, bau):
    b, _ = lauf(monkeypatch, szene([fig("tutor")], [e("alt", "tutor", "aus")]), haltung("tutor"))
    assert b[VORHER]["mehr"]["neigung"] > 0.3 and b[NACHHER]["mehr"]["neigung"] == 0 and not b[NACHHER]["mehr"]["stock"]


@pytest.mark.parametrize("zusatz", ["halten", "arm"])
def test_alt_ohne_stock_wenn_die_figur_etwas_haelt(monkeypatch, bau, zusatz):
    bew = [e("alt", "woman", "an")] + ([e("arm", "woman", "hoch")] if zusatz == "arm" else [])
    figs = [fig("woman", aktion="hold" if zusatz == "halten" else "idle")]
    b, _ = lauf(monkeypatch, szene(figs, bew, req=["letter"] if zusatz == "halten" else []), haltung("woman"))
    assert not any(bild["mehr"]["stock"] for bild in b.values())
    if zusatz == "halten":   # das Blatt sinkt mit dem Oberkoerper, das Gesicht bleibt frei
        assert ort(b[NACHHER], "req_letter")[0][2] < ort(b[VORHER], "req_letter")[0][2] - 0.2


# ---------- groesse ----------
def test_groesse_schrumpft_am_boden_bei_gleicher_kamera(monkeypatch, bau):
    b, _ = lauf(monkeypatch, szene([fig()], [e("groesse", "kid", 0.6)]))
    vor, mitte, nach = (ort(b[n], "block_kid") for n in (VORHER, 11, NACHHER))
    assert nach[2][0] == pytest.approx(0.6 * vor[2][0]) and nach[2][0] < mitte[2][0] < vor[2][0]
    assert nach[0] == vor[0] and nach[0][2] == 0, "Fuesse bleiben am Boden"
    ohne, _ = lauf(monkeypatch, szene([fig()], None))
    assert all((b[n]["kamera"], b[n]["linse"]) == (ohne[n]["kamera"], ohne[n]["linse"]) for n in b), "die Kamera bleibt"


def test_groesse_nimmt_gehaltenes_mit(monkeypatch, bau):
    b, _ = lauf(monkeypatch, szene([fig(aktion="hold")], [e("groesse", "kid", 0.6)], req=["cup"]))
    vor, nach = ort(b[VORHER], "req_cup"), ort(b[NACHHER], "req_cup")
    assert nach[0][2] == pytest.approx(0.6 * vor[0][2], abs=0.02) and nach[2][0] == pytest.approx(0.6 * vor[2][0], abs=0.02)


# ---------- licht ----------
def test_licht_fliegt_im_bogen_von_brust_zu_brust(monkeypatch, bau, kugeln):
    figs = [fig("tutor", "links"), fig("small_kid", "rechts")]
    b, _ = lauf(monkeypatch, szene(figs, [e("licht", "tutor", nach="small_kid")]))
    bahn = [ort(b[n], "licht0") for n in range(36)]
    assert all(x is None for x in bahn[:9]) and all(x is not None for x in bahn[9:])
    start, ende = bahn[9][0], bahn[-1][0]
    assert start[0] < 0 < ende[0] and start[1] < 0 and ende[1] < 0, "vor der Brust"
    assert bahn[12][0][2] > (start[2] + ende[2]) / 2 + 0.1, "Bogen ueber der Geraden"
    for x in bahn[9:]:   # immer unter den Gesichtern
        assert x[0][2] + stadt_schule.LICHT_R < stadt.KOPF_Z * stadt.GROESSE["tutor"]
    assert ende[2] < 0.9 * stadt.GROESSE["small_kid"]


def test_licht_an_alle_je_eins_ohne_den_absender(monkeypatch, bau, kugeln):
    figs = [fig("tutor", "links"), fig("kid", "mitte"), fig("small_kid", "rechts")]
    b, _ = lauf(monkeypatch, szene(figs, [e("licht", "tutor", nach="alle", ab=None)]))
    assert sorted(n for n in b[0]["orte"] if n.startswith("licht")) == ["licht0", "licht1"]


def test_licht_extra_ziele_fuer_eine_klasse():
    brust = {"tutor": ((0.0, 0.0, 1.0), 1.5)}
    s = {"bewegung": [{"art": "licht", "wer": "tutor", "nach": "alle", "t0": None}]}
    assert len(stadt_schule._fluege(s, 0.0, brust, [(1.0, 2.0, 0.8), (-1.0, 2.0, 0.8)])) == 2


def test_licht_am_szenenende_fliegt_ganz():
    s = dreid.loese_handlungen(szene([fig("kid", "links"), fig("tutor", "rechts")], [e("licht", "kid", nach="tutor", ab="eight")]), WORTE, 0.0, 2.6)
    assert s["bewegung"][0]["t0"] == pytest.approx(2.6 - stadt.bew.FLUG_S)


# ---------- Regeln ----------
PAAR = [fig("kid", "links"), fig("tutor", "rechts")]


@pytest.mark.parametrize("eintrag", [e("haar", "shopkeeper", "grau"), e("alt", "shopkeeper", "an"), e("groesse", "shopkeeper", 0.7),
                                     e("licht", "shopkeeper", nach="alle")])
def test_neue_arten_nur_mit_stil_block(eintrag):   # shopkeeper gibt es auch rund: hier greift nur die neue Regel
    assert any("nur mit stil block" in f for f in regeln(szene([fig("shopkeeper"), fig("bruno", "rechts")], [eintrag], stil=None)))


@pytest.mark.parametrize("eintrag,teil", [
    (e("haar", "woman", "grau"), "steht nicht in der Szene"), (e("alt", "woman", "an"), "steht nicht in der Szene"),
    (e("groesse", "woman", 0.7), "steht nicht in der Szene"), (e("licht", "woman", nach="kid"), "steht nicht in der Szene"),
    (e("licht", "kid", nach="woman"), "nach muss"), (e("licht", "kid", nach="kid"), "nach muss"), (e("haar", "kid", "blau"), "ziel muss"),
    (e("alt", "kid", "ja"), "ziel muss"), (e("groesse", "kid", 0.4), "ziel muss"), (e("groesse", "kid", 1.0), "ziel muss"),
    (e("groesse", "kid", True), "ziel muss")])
def test_falsche_eintraege(eintrag, teil):
    assert any(teil in f for f in regeln(szene(PAAR, [eintrag])))


def test_nur_bestimmte_figuren_altern():
    assert any("nur fuer" in f for f in regeln(szene([fig("granddad")], [e("alt", "granddad", "an")])))


@pytest.mark.parametrize("art,ziel", [("haar", "grau"), ("alt", "an"), ("groesse", 0.7), ("licht", None)])
def test_zweimal_dasselbe_am_selben_wort(art, ziel):
    zusatz = {"nach": "tutor"} if art == "licht" else {}
    eintrag = e(art, "kid", ziel, **zusatz)
    assert any("zweimal" in f for f in regeln(szene(PAAR, [eintrag, dict(eintrag)])))


def test_hoechstens_zwei_haarwechsel_und_ausschluesse():
    drei = [e("haar", "kid", z, w) for z, w in (("grau", "one"), ("eigen", "three"), ("grau", "five"))]
    assert any("hoechstens 2" in f for f in regeln(szene(PAAR, drei)))
    beides = [e("groesse", "kid", 0.7), {"art": "sitz", "wer": "tutor", "ab": "one"}]
    assert any("nicht zusammen mit sitz" in f for f in regeln(szene(PAAR, beides, req=["sofa"])))
    assert any("nicht zusammen mit vorn" in f for f in
               stadt.bew.fehler(szene(PAAR, [e("alt", "kid", "an")], vorn="kid")))


def test_alle_neuen_arten_in_gueltigen_szenen():
    bew = [e("haar", "kid", "grau"), e("alt", "tutor", "an"), e("groesse", "kid", 0.7, "five"), e("licht", "tutor", nach="alle", ab="six")]
    assert {x["art"] for x in bew} == set(stadt.bew.BLOCK_ARTEN)
    s = szene(PAAR, bew)
    assert not stadt_story._pruefe_szene(1, s, WELT)
    out = stadt.normalisiere(dreid.loese_handlungen(s, WORTE, 0.0, 3.0))
    assert [x.get("ziel", x.get("nach")) for x in out["bewegung"]] == ["grau", "an", 0.7, "alle"]


@pytest.mark.parametrize("fid", ["shopkeeper", "tutor", "neighbour"])
def test_alt_die_hand_liegt_am_stock_und_das_gesicht_bleibt_frei(monkeypatch, bau, fid):
    def stand(gebaut):
        f = gebaut[fid]
        oben = f["teile"]["oben"]
        hand = [sum(c) / 8 for c in zip(*ecken(f["pfoten"][1], f["koerper"]))]
        kopf = next(t for t in bau.teile if t.parent is f["kopf"] and t.form[0] == stadt_block.KOPF)
        return hand, min(p[2] for p in ecken(kopf, f["koerper"])), oben.rotation_euler[0]
    b, _ = lauf(monkeypatch, szene([fig(fid)], [e("alt", fid, "an")]), stand)
    hand, kinn, neigung = b[NACHHER]["mehr"]
    griff = (stadt_schule.STOCK_X, stadt_schule.STOCK_Y, stadt_schule.STOCK_Z)
    assert neigung > 0 and math.dist(hand, griff) < 0.2, (hand, griff)
    assert kinn > griff[2], "der Stock bleibt unter dem Gesicht"
