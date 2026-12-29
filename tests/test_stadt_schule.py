"""Blockfiguren ohne Blender: small_kid und tutor, die Bewegungsarten haar, alt, groesse und licht."""
import copy
import math

import pytest

from .stadt_attrappe import Ding, bildort, laufe
from .test_stadt_block import Figuren, Teil, bau, ecken, haengt_an  # noqa: F401  (bau ist eine Fixture)
from .test_stadt_nebel import stadt, stadt_sets  # noqa: F401

import stadt_bewegung  # noqa: E402
import stadt_block  # noqa: E402
import stadt_schule  # noqa: E402
import stadt_tueren  # noqa: E402

from autopilot import dreid, stadt_story  # noqa: E402

WELT = stadt_story.lade_welt()
SATZ = "one two three four five six seven eight"
WORTE = [[w, 0.35 * k, 0.35 * k + 0.3] for k, w in enumerate(SATZ.split())]
FPS = 12
SCHEITEL = 1.85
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
    monkeypatch.setattr(stadt_sets, "lichthof", lambda radius, eltern=None: Teil((0, 0, 0), eltern, form=((radius,) * 3,), farbe="hof"))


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


@pytest.mark.parametrize("kam", ["high", "low", "medium"])
def test_von_anfang_an_kleine_figur_steht_nicht_am_unteren_rand(monkeypatch, bau, kam):
    s = szene([fig(aktion="hold")], [e("groesse", "kid", 0.6, ab=None)], req=["letter"], kamera=kam)
    neu = lauf(monkeypatch, s)[0]
    monkeypatch.setattr(stadt_schule, "klein_blick", lambda *a: 0.0)
    alt = lauf(monkeypatch, s)[0]

    def hoch(b, n, name, z=0.0):   # Bildhoehe, 0 = oben
        (x, y, z0), _, gr = ort(b[n], name)
        return bildort(stadt, b[n], (x, y, z0 + z * gr[0]))[1]
    for n in neu:
        assert hoch(neu, n, "req_letter") < min(0.77, hoch(alt, n, "req_letter") - 0.05), "Zettel ueber dem verdeckten Rand"
        assert hoch(neu, n, "block_kid", SCHEITEL) > 0.33, "Kopf unter dem Untertitel"


@pytest.mark.parametrize("ab,ziel,soll", [(None, 0.6, 0.44), (None, 1.2, 0.0), ("three", 0.6, 0.0)])
def test_klein_blick_nur_ab_dem_ersten_bild(ab, ziel, soll):
    s = {"bewegung": [{"art": "groesse", "wer": "kid", "ziel": ziel, "t0": None if ab is None else 0.7}]}
    assert stadt_schule.klein_blick(s, "kid") == pytest.approx(soll)
    assert stadt_schule.klein_blick(s, "tutor") == 0.0


def test_runde_figur_als_kind_die_ganze_szene(monkeypatch, bau):
    figs = [fig("mum", "links"), fig("teacher", "rechts", "turn_away")]
    klein = [e("groesse", "teacher", 0.6, ab=None)]
    s = szene(figs, klein, set_="kitchen", stil=None)
    assert not stadt_bewegung.fehler(s)
    assert any("ab null" in x for x in stadt_bewegung.fehler(szene(figs, [e("groesse", "teacher", 0.6)], set_="kitchen", stil=None)))
    assert any("hold" in x for x in stadt_bewegung.fehler(szene([fig("teacher", aktion="hold")], klein, stil=None)))
    assert any("nur fuer" in x for x in stadt_bewegung.fehler(szene([fig("giant")], [e("groesse", "giant", 0.6, ab=None)], stil=None)))
    assert any("nur mit stil block" in x for x in stadt_bewegung.fehler(szene([fig("mum")], [e("haar", "mum", "grau")], stil=None)))
    assert [stadt_schule.faktor(s, w, t) for w in ("mum", "teacher") for t in (0.0, 2.9)] == [1.0, 1.0, 0.6, 0.6]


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


# ---------- Klasse, Stuhl, Turmuhr, Klassentuer (Hilfen) ----------
def klasse(figs, art="ruhig", kamera="medium", bew=None, **kw):
    return szene(figs, bew, klasse=True, klasse_art=art, kamera=kamera, **kw)


def teile_von(bau, halter):
    return [t for t in bau.teile if haengt_an(t, halter) and not t.hide_render and min(t.scale) > 0.01]


def bildpunkt_von(bild, p):
    cp = bild["kamera"]
    return stadt.bildpunkt(cp, tuple(a + b for a, b in zip(cp, bild["blick"])), bild["linse"], bild["ziel_f"], p)


def rahmen_von(bild, teile):
    """(links, oben, rechts, unten, kleinste Tiefe, groesste Tiefe) im Bild."""
    cp = bild["kamera"]
    ziel = tuple(a + b for a, b in zip(cp, bild["blick"]))
    punkte = [p for t in teile for p in ecken(t)]
    xy = [bildpunkt_von(bild, p) for p in punkte]
    tief = [stadt.tiefe(cp, ziel, p) for p in punkte]
    return min(x for x, _ in xy), min(y for _, y in xy), max(x for x, _ in xy), max(y for _, y in xy), min(tief), max(tief)


def verdeckt(bau, bild, kinder, haupt):
    """Quaderpaare, bei denen ein Teil eines Klassenkinds im Bild ueber einem Teil einer Hauptfigur liegt und naeher ist."""
    vorn = [rahmen_von(bild, [t]) for _, halter in haupt.values() for t in teile_von(bau, halter)]
    hinten = [rahmen_von(bild, [t]) for _, halter in kinder for t in teile_von(bau, halter)]
    assert vorn and hinten
    return [(k, f) for k in hinten for f in vorn if k[0] < f[2] and f[0] < k[2] and k[1] < f[3] and f[1] < k[3] and k[5] < f[4]]


def gemerkt(monkeypatch):
    """Merkt sich die gebauten Klassenkinder [(Figur, Halter)] und Hauptfiguren {Name: (Figur, Halter)}."""
    kinder, haupt, echt = [], {}, stadt_block.baue_figur

    def baue(name, wurzel=None, farbe=None, **kw):
        f = echt(name, wurzel, farbe, **kw)
        if wurzel is not None:   # die Fixture bau baut ohne Halter: fuer Bildpunkte wieder einhaengen
            f["wurzel"].parent, oben = wurzel, wurzel
            while getattr(oben, "parent", None) is not None:
                oben = oben.parent
            oben.parent = None
        if "anders" in kw:
            kinder.append((f, wurzel))
        else:
            haupt[name] = (f, wurzel)
        return f
    monkeypatch.setattr(stadt_block, "baue_figur", baue)
    return kinder, haupt


def bei_bild(monkeypatch, bau, s, n):
    """Ein Lauf nur fuer Bild n: die Teile haben danach die Lage dieses Bilds. Rueckgabe (Bild, kinder, haupt)."""
    with monkeypatch.context() as m:
        bau.teile.clear()
        kinder, haupt = gemerkt(m)
        s = dreid.loese_handlungen(s, WORTE, 0.0, 3.0)
        job = {"art": "stadt", "fps": FPS, "aufloesung": [720, 1280], "samples": 4, "engine": "BLENDER_EEVEE_NEXT", "dauer": 3.0,
               "frames": 3 * FPS, "von": n, "bis": n, "rms": [0.0], "rms_hz": 60, "design": {}, "ausgabe": "x",
               "segs": [{"start": 0.0, "dauer": 3.0, "szene": s}]}
        return laufe(stadt, m, job, leute=Figuren())[n], kinder, haupt


GRUPPEN = {"eine": [fig("tutor")], "zwei": [fig("tutor", "links"), fig("small_kid", "rechts")],
           "drei": [fig("kid", "links"), fig("tutor", "mitte"), fig("small_kid", "rechts")]}


# ---------- Klasse ----------
@pytest.mark.parametrize("art", stadt.bew.KLASSE_ARTEN)
@pytest.mark.parametrize("kamera", stadt.bew.KLASSE_KAMERAS)
@pytest.mark.parametrize("gruppe", list(GRUPPEN))
def test_klassenkinder_nie_vor_einer_hauptfigur(monkeypatch, bau, art, kamera, gruppe):
    bild, kinder, haupt = bei_bild(monkeypatch, bau, klasse(GRUPPEN[gruppe], art, kamera), NACHHER)
    assert len(kinder) == 8 and any(n.startswith("klasse") for n in bild["orte"])
    if (gruppe, kamera) != ("drei", "wide"):   # drei Figuren im Gesamtbild duerfen teils verdecken
        assert not verdeckt(bau, bild, kinder, haupt)


def test_klasse_ist_zu_sehen_und_verschieden(monkeypatch, bau):
    bild, kinder, _ = bei_bild(monkeypatch, bau, klasse(GRUPPEN["eine"], kamera="wide"), NACHHER)
    im_bild = 0
    for f, _halter in kinder:
        links, oben, rechts, unten, *_ = rahmen_von(bild, teile_von(bau, f["kopf"]))
        im_bild += 0 < (links + rechts) / 2 < 1 and 0 < (oben + unten) / 2 < 1
    assert im_bild >= 6
    assert len({(halter.location.x, halter.location.y) for _, halter in kinder}) == 8
    assert len({f["teile"]["braue"] and next(t.farbe for t in bau.teile if t.parent is f["kopf"] and t.location.z > 1.0) for f, _ in kinder}) >= 4


@pytest.mark.parametrize("art", ["hand", "froh"])
def test_klasse_hebt_am_wort_den_arm_oder_steht_auf(monkeypatch, bau, art):
    kinder, _ = gemerkt(monkeypatch)

    def stand(_):
        return [(max(abs(a.rotation_euler[1]) for a, _s in f["arme"]), f["beine"][0].rotation_euler[0], w.location.z) for f, w in kinder]
    b, _ = lauf(monkeypatch, klasse(GRUPPEN["eine"], art, klasse_ab="three"), stand)
    vor, nach = b[VORHER]["mehr"], b[NACHHER]["mehr"]
    assert len(vor) == 8 and all(x[0] < 1.0 and x[1] < -1.4 for x in vor)
    if art == "hand":
        assert all(x[0] > 2.0 and x[1] < -1.4 for x in nach)
    else:
        assert all(abs(x[1]) < 0.01 for x in nach) and all(n[2] != v[2] for n, v in zip(nach, vor))


def test_klasse_schlaff_kopf_unten_und_einige_grau(monkeypatch, bau):
    kinder, _ = gemerkt(monkeypatch)

    def stand(_):
        return [(f["kopf"].rotation_euler[0], f["kopf"].location.z - f["kopf_z"], not f["teile"]["grau"][0][1].hide_render) for f, _w in kinder]
    b, _ = lauf(monkeypatch, klasse(GRUPPEN["eine"], "schlaff"), stand)
    werte = b[NACHHER]["mehr"]
    assert all(n > 0.3 and z < -0.1 for n, z, _ in werte) and 3 <= sum(g for *_, g in werte) < 8


@pytest.mark.parametrize("art", ["ruhig", "hand", "froh"])
@pytest.mark.parametrize("grau", [True, None])
def test_klasse_grau_in_jeder_haltung(monkeypatch, bau, art, grau):
    kinder, _ = gemerkt(monkeypatch)

    def stand(_):
        return [bool(f["teile"].get("grau")) and not f["teile"]["grau"][0][1].hide_render for f, _w in kinder]
    b, _ = lauf(monkeypatch, klasse(GRUPPEN["eine"], art, **({"klasse_grau": True} if grau else {})), stand)
    for bild in (VORHER, NACHHER):
        n = sum(b[bild]["mehr"])
        assert n == len(kinder) if grau else n == 0


def test_licht_an_alle_auch_an_die_klasse(monkeypatch, bau, kugeln):
    b, _ = lauf(monkeypatch, klasse(GRUPPEN["zwei"], bew=[e("licht", "tutor", nach="alle", ab=None)]))
    punkte = [n for n in b[NACHHER]["orte"] if n.startswith("licht")]
    assert len(punkte) == 1 + 8 and len({b[NACHHER]["orte"][n][0] for n in punkte}) == 9


@pytest.mark.parametrize("kw,teil", [({"set": "kitchen"}, "nur im Set school"), ({"stil": None}, "nur mit stil block"),
                                     ({"kamera": "close"}, "nur kamera"), ({"menge": True}, "nicht zusammen mit"),
                                     ({"klasse_art": "wild"}, "klasse_art muss"), ({"klasse_ab": "three"}, "klasse_ab muss"),
                                     ({"klasse_art": "hand", "klasse_ab": "nine"}, "klasse_ab muss"), ({"klasse": 1}, "muss true"),
                                     ({"klasse_grau": 1}, "klasse_grau muss"), ({"klasse_grau": True, "klasse": None}, "muss true")])
def test_klasse_regeln(kw, teil):
    s = {**szene([fig("shopkeeper")], None, klasse=True), **kw}
    if s["stil"] is None:
        del s["stil"]
    assert any(teil in f for f in stadt_story._pruefe_szene(1, s, WELT))
    with pytest.raises(ValueError, match="klasse"):
        stadt.normalisiere(s)


# ---------- Sitzen und Aufstehen ----------
def beine(fid):
    return lambda gebaut: gebaut[fid]["beine"][0].rotation_euler[0]


@pytest.mark.parametrize("fid", stadt.bew.SITZER)
def test_setzen_auf_den_stuhl_und_aufstehen(monkeypatch, bau, fid):
    b, _ = lauf(monkeypatch, szene([fig(fid)], [e("sitz", fid)]), beine(fid))
    vor, nach = b[VORHER], b[NACHHER]
    sitz = 0.0 if stadt.GROESSE[fid] >= 1.0 else -1.45   # ab Kindgroesse: Beine gerade nach unten
    assert vor["mehr"] == 0 and nach["mehr"] == pytest.approx(sitz)
    assert nach["orte"][f"block_{fid}"][0][2] == pytest.approx(-stadt_schule.TIEFER * stadt.GROESSE[fid])
    assert nach["orte"]["stuhl0"][0][1] == pytest.approx(vor["orte"]["stuhl0"][0][1]), "der Stuhl bleibt stehen"
    ohne, _ = lauf(monkeypatch, szene([fig(fid)], None))
    assert all((b[n]["kamera"], b[n]["linse"]) == (ohne[n]["kamera"], ohne[n]["linse"]) for n in b), "die Kamera bleibt beim Stehenden"
    assert "stuhl1" not in nach["orte"]
    auf, _ = lauf(monkeypatch, szene([fig(fid)], [{"art": "aufstehen", "wer": fid, "ab": "three"}]), beine(fid))
    assert auf[0]["mehr"] == pytest.approx(sitz) and auf[NACHHER]["mehr"] == 0
    assert auf[0]["orte"][f"block_{fid}"][0][2] < 0 and auf[NACHHER]["orte"][f"block_{fid}"][0][2] == 0


def test_erst_sitzen_dann_aufstehen():
    gut = [e("sitz", "kid", ab="two"), {"art": "aufstehen", "wer": "kid", "ab": "six"}]
    assert not stadt_story._pruefe_szene(1, szene(PAAR, gut), WELT)
    schlecht = [e("sitz", "kid", ab="six"), {"art": "aufstehen", "wer": "kid", "ab": "two"}]
    assert any("erst sitz" in f for f in regeln(szene(PAAR, schlecht)))


@pytest.mark.parametrize("s,teil", [
    (szene(PAAR, [{"art": "aufstehen", "wer": "kid", "ab": None}]), "ab muss ein Wort"),
    (szene(PAAR, [{"art": "aufstehen", "wer": "kid", "ab": "two"}], set_="kitchen"), "nur mit stil block im Set school"),
    (szene(PAAR, [{"art": "aufstehen", "wer": "kid", "ab": "two"}], req=["sofa"]), "nur mit stil block im Set school"),
    (szene([fig("woman")], [e("sitz", "woman")]), "nur mit sofa"),
    (szene([fig("kid", aktion="walk")], [e("sitz", "kid")]), "walk")])
def test_stuhl_regeln(s, teil):
    assert any(teil in f for f in regeln(s))


def test_sofa_in_der_schule_bleibt_sofa():
    s = szene(PAAR, [{"art": "sitz", "wer": "kid", "t0": None}], req=["sofa"])
    assert not stadt.bew.stuhl(s) and stadt.bew.sitz_platz(s, "kid", 1.0)[0] == 1.0


# ---------- Eintraege je Szene ----------
def test_sechs_eintraege_mit_stil_block_vier_ohne():
    sechs = [e("mimik", "kid", ab=w, ausdruck="happy") for w in SATZ.split()[:6]]
    assert not stadt.bew.fehler(szene(PAAR, sechs))
    assert any("hoechstens 6" in f for f in regeln(szene(PAAR, sechs + [e("mimik", "kid", ab="seven", ausdruck="sad")])))
    rund = szene([fig("bruno")], [e("mimik", "bruno", ab=w, ausdruck="happy") for w in SATZ.split()[:5]], stil=None)
    assert any("hoechstens 4" in f for f in regeln(rund))


# ---------- Uhrturm ----------
def uhr(bew=None, figs=(), kamera="medium", **kw):
    return szene(list(figs), bew, set_="clock_tower", kamera=kamera, **{"zeit": "nacht", **kw})


def zeiger(von="8:10", ziel="8:00", ab="three"):
    return {"art": "zeiger", "wer": None, "von": von, "ziel": ziel, "ab": ab}


def test_zeiger_dreht_sichtbar_zurueck(monkeypatch, bau):
    s = dreid.loese_handlungen(uhr([zeiger()]), WORTE, 0.0, 3.0)
    t0 = s["bewegung"][0]["t0"]
    werte = [stadt_schule.uhrzeit(s, t0 + k * 0.1) for k in range(-1, 14)]
    assert werte[0] == 490 and werte[-1] == 480 and werte == sorted(werte, reverse=True) and 480 < werte[7] < 490
    assert stadt_schule.uhrzeit({"bewegung": [dict(zeiger("12:05", "11:55"), t0=0.0)]}, 9.0) % 720 == 715
    b, _ = lauf(monkeypatch, uhr([zeiger()]))
    assert "uhr" in b[VORHER]["orte"] and "uhr" in b[NACHHER]["orte"]


@pytest.mark.parametrize("fid", ["tutor", "kid"])
@pytest.mark.parametrize("kamera", stadt.bew.UHR_KAMERAS)
def test_uhr_frei_neben_der_figur(monkeypatch, bau, kamera, fid):
    bild, _, haupt = bei_bild(monkeypatch, bau, uhr([zeiger()], [fig(fid)], kamera), NACHHER)
    (mx, my, mz), r = stadt_schule.UHR, stadt_schule.UHR_R
    rand = [bildpunkt_von(bild, (mx + dx, my, mz + dz)) for dx, dz in ((-r, 0), (r, 0), (0, r), (0, -r))]
    links, oben, rechts, unten = min(x for x, _ in rand), min(y for _, y in rand), max(x for x, _ in rand), max(y for _, y in rand)
    assert links > 0.0 and rechts - links > 0.4 and oben > 0.25 and unten < 0.95, (links, oben, rechts, unten)
    f, _halter = haupt[fid]
    fx0, _, fx1, *_ = rahmen_von(bild, teile_von(bau, f["kopf"]))
    assert fx0 > rechts - 0.02 and fx1 <= 1.0, (rechts, fx0, fx1)


@pytest.mark.parametrize("s,teil", [
    (szene([], [zeiger()]), "nur im Set clock_tower"), (uhr([zeiger("8:70")]), "Uhrzeiten"), (uhr([zeiger(ziel="13:00")]), "Uhrzeiten"),
    (uhr([zeiger(von=None)]), "Uhrzeiten"), (uhr([{**zeiger(), "wer": "kid"}]), "wer muss null")])
def test_zeiger_regeln(s, teil):
    assert any(teil in f for f in regeln(s))


@pytest.mark.parametrize("kw", [{"figs": PAAR}, {"kamera": "close"}, {"stil": None}])
def test_uhrturm_grenzen(kw):
    s = uhr(**kw)
    assert any("clock_tower" in f for f in stadt_story._pruefe_szene(1, s, WELT))
    with pytest.raises(ValueError, match="clock_tower"):
        stadt.normalisiere(s)


@pytest.mark.parametrize("kamera", ["wide", "medium"])
def test_turm_auf_dem_platz_im_hintergrund(monkeypatch, bau, kamera):
    bild, _, haupt = bei_bild(monkeypatch, bau, szene([fig("tutor")], None, set_="square", turm=True, kamera=kamera), NACHHER)
    assert "turm" in bild["orte"]
    x, y = bildpunkt_von(bild, (stadt_schule.TURM[0], stadt_schule.TURM[1] - 0.9, stadt_schule.TURM_Z))
    assert 0.05 < x < 0.95 and 0.12 < y < 0.45, (x, y)
    assert y < rahmen_von(bild, teile_von(bau, haupt["tutor"][0]["kopf"]))[1], "die Uhr steht ueber dem Kopf"


@pytest.mark.parametrize("kw", [{"set": "street"}, {"turm": False}, {"stil": None}, {"kamera": "above"}])
def test_turm_nur_auf_dem_platz(kw):
    s = {**szene([fig("shopkeeper")], None, set_="square", turm=True), **kw}
    if s["stil"] is None:
        del s["stil"]
    assert any("turm" in f for f in stadt_story._pruefe_szene(1, s, WELT))
    with pytest.raises(ValueError, match="turm"):
        stadt.normalisiere(s)


# ---------- Klassentuer ----------
def tuer(ziel="auf", ab="two"):
    return {"art": "tuer", "wer": None, "ziel": ziel, "ab": ab}


HEREIN = {"art": "gehen", "wer": "tutor", "ziel": "herein", "ab": "four"}


@pytest.mark.parametrize("fid", ["tutor", "small_kid"])
def test_herein_durch_die_klassentuer(monkeypatch, bau, fid):
    s = szene([fig(fid)], [tuer(), {**HEREIN, "wer": fid}])
    assert not stadt_story._pruefe_szene(1, s, WELT)
    b, _ = lauf(monkeypatch, s)
    assert "tuer_klasse_tuer" in b[VORHER]["orte"] and f"block_{fid}" not in b[VORHER]["orte"]
    erst = next(n for n in sorted(b) if f"block_{fid}" in b[n]["orte"])
    start, ende = b[erst]["orte"][f"block_{fid}"][0], b[35]["orte"][f"block_{fid}"][0]
    assert start[0] > 1.0 and start[1] > 2.3 and ende == pytest.approx((stadt_schule.TUER_FIGUR_X, 0.0, 0.0), abs=0.05)
    x, _y = bildpunkt_von(b[35], (1.6, 3.18, 1.5))
    assert 0.5 < x < 0.95, "die Tuer ist im Bild"


@pytest.mark.parametrize("n", [16, 19, 22, 26, 35])
def test_herein_mit_klasse_nie_von_einem_kind_verdeckt(monkeypatch, bau, n):
    bild, kinder, haupt = bei_bild(monkeypatch, bau, klasse([fig("tutor")], bew=[tuer(), HEREIN]), n)
    assert len(kinder) == 6 and "klasse_tuer_seite" in bild["orte"] and "block_tutor" in bild["orte"]
    assert not verdeckt(bau, bild, kinder, haupt)


@pytest.mark.parametrize("bew", [[tuer()], [HEREIN]])
def test_klassentuer_nur_mit_stil_block(bew):
    bew = [{**x, "wer": "shopkeeper"} if x["art"] == "gehen" else x for x in bew]
    assert regeln(szene([fig("shopkeeper")], bew, stil=None))


def test_schule_mit_door_open_behaelt_die_freie_tuer():
    s = szene([fig("shopkeeper")], [tuer()], req=["door_open"])
    assert stadt_tueren.arten_der(stadt.normalisiere(dreid.loese_handlungen(s, WORTE, 0.0, 3.0))) == ["tuer"]


# ---------- Nachbesserung: Gesamtbild, Arme, Beine, Tafel, Lichtschein ----------
def frei(bau, bild, kinder, haupt):
    """Wie viele Koepfe der Klasse ganz im Bild sind und von keinem naeheren Teil einer anderen Figur beruehrt werden."""
    alle = [(h, rahmen_von(bild, [q])) for _, h in [*kinder, *haupt.values()] for q in teile_von(bau, h)]
    n = 0
    for f, halter in kinder:
        k = rahmen_von(bild, teile_von(bau, f["kopf"]))
        n += 0 <= k[0] and k[2] <= 1 and 0 <= k[1] and k[3] <= 1 and not any(
            h is not halter and q[0] < k[2] - 0.01 and k[0] + 0.01 < q[2] and q[1] < k[3] - 0.01 and k[1] + 0.01 < q[3] and q[5] < k[4]
            for h, q in alle)
    return n


@pytest.mark.parametrize("bewegung,zahl", [(None, 8), ([tuer()], 6)], ids=["voll", "tuer"])
@pytest.mark.parametrize("figs", [[], [fig("tutor", "links")], [fig("tutor", "mitte")], [fig("tutor", "rechts")], GRUPPEN["zwei"]],
                         ids=["ohne", "links", "mitte", "rechts", "zwei"])
def test_gesamtbild_zeigt_die_ganze_klasse(monkeypatch, bau, figs, bewegung, zahl):
    s = {**klasse(figs, "hand", "wide"), **({"bewegung": bewegung} if bewegung else {})}
    bild, kinder, haupt = bei_bild(monkeypatch, bau, s, NACHHER)
    assert len(kinder) == zahl and frei(bau, bild, kinder, haupt) == zahl
    mitten = [sum(rahmen_von(bild, teile_von(bau, f["kopf"]))[0:3:2]) / 2 for f, _ in kinder]
    for f in figs:
        links, oben, rechts, unten, *_ = rahmen_von(bild, teile_von(bau, haupt[f["id"]][1]))
        assert unten - oben <= 0.36 and 0 <= links and rechts <= 1
        assert max(p[1] for q in teile_von(bau, haupt[f["id"]][1]) for p in ecken(q)) < 0.6, "steht vor den vorderen Kulissentischen (Mitte y 0.6)"
        seite = f["platz"] == "rechts"
        assert (links + rechts) / 2 > max(mitten) if seite else (links + rechts) / 2 < min(mitten), f


def test_gesamtbild_ohne_figur_wird_angenommen():
    assert not stadt_story._pruefe_szene(1, klasse([], "hand", "wide"), WELT)


@pytest.mark.parametrize("kamera", ["wide", "medium"])
def test_gehobene_hand_liegt_ueber_dem_haar(monkeypatch, bau, kamera):
    bild, kinder, _ = bei_bild(monkeypatch, bau, klasse(GRUPPEN["eine"], "hand", kamera), NACHHER)
    for f, halter in kinder:
        aussen = -1 if halter.location.x < -0.1 else 1
        hand = next(h for h, (_, seite) in zip(f["pfoten"], f["arme"]) if seite == aussen)
        r = rahmen_von(bild, [hand])
        assert (r[1] + r[3]) / 2 < rahmen_von(bild, teile_von(bau, f["kopf"]))[1], "Handmitte ueber dem Haar"


def test_froh_steht_lacht_und_hebt_beide_arme(monkeypatch, bau):
    _, sitzend, _ = bei_bild(monkeypatch, bau, klasse(GRUPPEN["eine"], "ruhig", "wide"), NACHHER)
    unten = [h.location.z for _, h in sitzend]
    _, kinder, _ = bei_bild(monkeypatch, bau, klasse(GRUPPEN["eine"], "froh", "wide"), NACHHER)
    for (f, h), z in zip(kinder, unten):
        assert h.location.z > z + 0.3 and f["beine"][0].rotation_euler[0] == 0
        assert all(abs(a.rotation_euler[1]) > 2.0 for a, _ in f["arme"])
        assert f["lachen"].scale[2] > 0.04


@pytest.mark.parametrize("fid,neu", [("tutor", True), ("kid", True), ("small_kid", False)])
def test_sitzen_ab_kindgroesse_mit_fuessen_unten(monkeypatch, bau, fid, neu):
    _, _, haupt = bei_bild(monkeypatch, bau, szene([fig(fid)], [e("sitz", fid)], kamera="medium"), NACHHER)
    f, halter = haupt[fid]
    bein = f["beine"][0]
    if not neu:
        assert bein.rotation_euler[0] == pytest.approx(-1.45)
        return
    g = stadt.GROESSE[fid]
    fuss = min(p[2] for q in teile_von(bau, bein) for p in ecken(q))
    assert -0.02 < fuss < 0.08 * g and bein.rotation_euler[0] == 0 and bein.location.y < -0.3


@pytest.mark.parametrize("links", [False, True])
def test_tafel_endet_vor_der_schultuer(monkeypatch, links):
    kaesten = []
    for name in ("_raum", "_zimmerfenster", "bogen", "strang", "kegel", "kugel", "kette"):
        monkeypatch.setattr(stadt_sets, name, lambda *a, **kw: None)
    monkeypatch.setattr(stadt_sets, "kasten", lambda ort, mass, *a, **kw: kaesten.append((ort, mass)))
    monkeypatch.setitem(stadt_sets.AKT, "tafel_links", links)
    stadt_sets.set_school()
    rechts = max(o[0] + m[0] / 2 for o, m in kaesten if o[1] > 3.3 and o[0] < 3)
    rahmen = stadt_tueren.SCHUL_SCHWELLE[0] - (0.59 + 0.18) * stadt_tueren.SCHUL_GROSS[0]
    assert (rechts < rahmen) if links else rechts == pytest.approx(2.1)


def test_schultuer_hat_eine_eigene_kulisse():
    s = szene([fig("kid")], [tuer()])
    assert stadt.welt_name(s) == "school_tuer" and stadt.welt_name(szene([fig("kid")], None)) == "school"


def test_lichtpunkte_an_alle_starten_nacheinander_und_kommen_an():
    s = {"bewegung": [{"art": "licht", "wer": "tutor", "nach": "alle", "t0": 1.0}]}
    brust = {"tutor": ((0.0, 0.0, 1.0), 2.0), "kid": ((2.0, 0.0, 1.0), 2.0)}
    extra = [(x, 2.0, 1.0) for x in (-2.0, -1.0, 1.0)]
    anfang = stadt_schule._fluege(s, 1.0, brust, extra)
    assert sum(p is not None for p in anfang) == 1 and anfang[0][1] == 0
    assert all(p is not None for p in stadt_schule._fluege(s, 1.0 + stadt_schule.STAFFEL_S, brust, extra))
    ende = stadt_schule._fluege(s, 1.0 + stadt_schule.bew.FLUG_S + 1e-9, brust, extra)
    assert [p[1] for p in ende] == [1.0] * 4 and [p[0][0] for p in ende] == pytest.approx([2.0, -2.0, -1.0, 1.0])
    assert stadt_schule.STAFFEL_S <= 0.25


def test_lichtschein_je_bild_nach_hof_r_vor_klassen_kleiner(monkeypatch, bau, kugeln):
    assert (stadt_schule.HOF_R, stadt_schule.HOF_KLASSE, stadt_sets.HOF_DICHTE, stadt_sets.HOF_ABFALL) == (0.42, 0.7, 0.45, 3.0)
    hoefe = []
    monkeypatch.setattr(stadt_sets, "lichthof", lambda radius, eltern=None: hoefe.append(Teil((0, 0, 0), eltern, form=((radius,) * 3,), farbe="hof")) or hoefe[-1])
    lichter = [{"art": "licht", "wer": "kid", "nach": "tutor", "ab": "three"}]
    for s, radius in ((szene(PAAR, lichter), stadt_schule.HOF_R),
                      (klasse(PAAR, "ruhig", "wide", bewegung=lichter), stadt_schule.HOF_R * stadt_schule.HOF_KLASSE)):
        groesse = []
        for n in (12, NACHHER):
            del hoefe[:]
            bei_bild(monkeypatch, bau, s, n)
            groesse.append(hoefe[-1].scale[0] if len(hoefe) == 1 else hoefe[0].scale[0])
        assert 0.3 * radius <= groesse[0] < 0.9 * radius and groesse[1] == pytest.approx(radius)



def test_tutor_passt_unter_den_tuersturz(monkeypatch, bau):
    _, _, haupt = bei_bild(monkeypatch, bau, szene([fig("tutor")], None, kamera="medium"), NACHHER)
    kopf = max(p[2] for q in teile_von(bau, haupt["tutor"][1]) for p in ecken(q))
    assert kopf + 0.15 < 2.49 * stadt_tueren.SCHUL_GROSS[2]   # Unterkante Sturz = Tuerhoehe


# ---------- Befunde der Gegenpruefung ----------
@pytest.mark.parametrize("figs", [[], [fig("tutor")], [fig("tutor", "links"), fig("small_kid", "rechts")]], ids=["leer", "eine", "zwei"])
@pytest.mark.parametrize("anfang,vorher", [(True, None), (False, 2.0)], ids=["erste", "spaeter"])
@pytest.mark.parametrize("feld", [{"klasse": True, "klasse_art": "hand", "klasse_ab": "five"}, {"set_": "clock_tower"}], ids=["klasse", "uhr"])
def test_kein_schnitt_auf_ein_gesicht_ohne_bewegung(figs, anfang, vorher, feld):
    if "set_" in feld and len(figs) > 1:
        pytest.skip("Uhrturm: hoechstens eine Figur")
    s = szene(figs, None, kamera="wide", **feld)
    n = stadt.normalisiere(dreid.loese_handlungen(s, WORTE, 0.0, 3.0))
    n.setdefault("t0", 0.0)
    wahl = stadt._auswahl(n, 1, [0.0, 1.4, 2.2, 3.0], n["set"] == "school", vorher, anfang)
    assert len(wahl) == 3 and all(art == "basis" and 1.0 <= faktor <= 1.08 and fokus is None for art, faktor, _, fokus, _ in wahl)


def test_sitz_und_aufstehen_auf_den_letzten_woertern():
    worte = [["one", 0.0, 0.3], ["two", 2.2, 2.35], ["three", 2.4, 2.55]]
    s = szene([fig("tutor")], [{"art": "sitz", "wer": "tutor", "ab": "two"}, {"art": "aufstehen", "wer": "tutor", "ab": "three"}], satz="one two three")
    n = dreid.loese_handlungen(s, worte, 0.0, 2.6)
    hin, auf = (b["t0"] for b in n["bewegung"])
    assert hin < auf
    stadt.normalisiere(n)


def test_gebeugt_behaelt_den_ausgleich_von_look_up(monkeypatch, bau):
    def hoehe(aktion, alt):
        r, _ = lauf(monkeypatch, szene([fig("tutor", aktion=aktion)], [{"art": "alt", "wer": "tutor", "ziel": "an", "ab": None}] if alt else None),
                    lambda g: g["tutor"]["kopf"].location.z)
        return r[NACHHER]["mehr"]
    assert hoehe("look_up", True) - hoehe("look_up", False) == pytest.approx(hoehe("idle", True) - hoehe("idle", False), abs=0.01)


def test_wer_als_liste_gibt_eine_meldung():
    s = szene([fig("tutor")], [{"art": "sitz", "wer": "tutor", "ab": None}, {"art": "aufstehen", "wer": ["tutor"], "ab": "three"}])
    assert stadt_story._pruefe_szene(1, s, WELT)

@pytest.mark.parametrize("art,lang", [("ruhig", 1.0), ("hand", 3.6)])
def test_hand_bleibt_am_buendchen(monkeypatch, bau, art, lang):
    _, kinder, _ = bei_bild(monkeypatch, bau, klasse(GRUPPEN["eine"], art, "wide"), NACHHER)
    gemessen = []
    for f, halter in kinder:
        aussen = -1 if halter.location.x < -0.1 else 1
        arm, hand = next((a, h) for (a, seite), h in zip(f["arme"], f["pfoten"]) if seite == aussen)
        saum = next(q for q in teile_von(bau, arm) if q.form[0] == (0.22, 0.25, 0.07))
        assert saum.location.z - 0.07 / 2 == pytest.approx(stadt_schule.SAUM_Z)
        gemessen.append(arm.scale[2])
        assert (stadt_schule.SAUM_Z - hand.location.z) * arm.scale[2] == pytest.approx(stadt_schule.HAND_AB)   # Abstand im Bild gleich
    assert gemessen == pytest.approx([lang] * len(kinder))


# ---------- Bordstein und ein Schuh ----------
def kante(figs, kamera="medium", ab=None, req=(), **kw):
    return szene(figs, [e("sitz", "kid", ab=ab)], req, set_="street", kamera=kamera, **kw)


@pytest.mark.parametrize("kamera", ["high", "medium", "wide", "low"])
def test_sitzen_auf_dem_bordstein(monkeypatch, bau, kamera):
    s = kante([{**fig("kid", aktion="look_down"), "ausdruck": "sad", "ein_schuh": True}], kamera, req=["shoe"], zeit="nacht", wetter="nebel", weit=True)
    assert not stadt_story._pruefe_szene(1, s, WELT)
    bild, _, haupt = bei_bild(monkeypatch, bau, s, NACHHER)
    f, halter = haupt["kid"]
    assert halter.location[0] == pytest.approx(-stadt_schule.BORD_X) and not any(n.startswith("stuhl") for n in bild["orte"])
    assert all(b.rotation_euler[0] == pytest.approx(-1.45) for b in f["beine"])
    sichtbar = [q for q in teile_von(bau, halter) if not q.hide_render]
    assert min(p[2] for q in sichtbar for p in ecken(q)) > 0.0, "nichts steckt im Boden"
    for bein in f["beine"]:
        unten = min((p for q in teile_von(bau, bein) if not q.hide_render for p in ecken(q)), key=lambda p: p[2])
        assert 0.025 < unten[2] < 0.13 and unten[0] > -1.71, "Fuss auf der Fahrbahn"
    links, oben, rechts, unten, *_ = rahmen_von(bild, sichtbar)
    assert 0 <= links and rechts <= 1 and 0 <= oben and unten <= 1
    x, y = bildpunkt_von(bild, bild["orte"]["req_shoe"][0])
    assert 0 < x < 1 and 0 < y < 1


def test_bordstein_rechts_und_ab_wort(monkeypatch, bau):
    _, _, haupt = bei_bild(monkeypatch, bau, kante([fig("kid", "rechts")], ab="three"), VORHER)
    f, halter = haupt["kid"]
    assert tuple(halter.location)[::2] == (pytest.approx(stadt_schule.BORD_X), 0.0) and f["beine"][0].rotation_euler[0] == 0
    _, _, haupt = bei_bild(monkeypatch, bau, kante([fig("kid", "rechts")], ab="three"), NACHHER)
    f, halter = haupt["kid"]
    assert tuple(halter.location)[2] < 0 and halter.rotation_euler[2] < -0.5 and f["beine"][0].rotation_euler[0] == pytest.approx(-1.45)


@pytest.mark.parametrize("s,teil", [
    (kante([fig("kid"), fig("mother", "rechts")]), "hoechstens eine Figur"),
    (kante([fig("kid")], "close"), "nur kamera"),
    (kante([fig("kid", aktion="walk")]), "walk"),
    (szene([fig("bruno")], [e("sitz", "bruno")], set_="street", stil=None), "nur mit sofa")])
def test_bordstein_regeln(s, teil):
    assert any(teil in f for f in regeln(s))


@pytest.mark.parametrize("figur,stil", [("kid", None), ("mother", "block"), ("tutor", "block")])
def test_ein_schuh_nur_bei_blockkindern(figur, stil):
    s = szene([{**fig(figur), "ein_schuh": True}], None, set_="street", stil=stil)
    assert any("ein_schuh" in f for f in stadt_schule.bew.szenen_fehler(s))
    assert stadt_story._pruefe_szene(1, s, WELT)


def test_ein_schuh_schaltet_je_szene(monkeypatch, bau):
    ohne = szene([{**fig("kid"), "ein_schuh": True}], None, set_="street")
    assert not stadt_story._pruefe_szene(1, ohne, WELT) and not stadt_story._pruefe_szene(1, szene([{**fig(i), "ein_schuh": True} for i in ("small_kid", "teen")], None), WELT)
    for n, fehlt in ((5, True), (3 * FPS + 5, False)):
        with monkeypatch.context() as m:
            bau.teile.clear()
            _, haupt = gemerkt(m)
            segs = [{"start": 3.0 * k, "dauer": 3.0, "szene": dreid.loese_handlungen(q, WORTE, 0.0, 3.0)}
                    for k, q in enumerate((ohne, szene([fig("kid")], None, set_="street")))]
            job = {"art": "stadt", "fps": FPS, "aufloesung": [720, 1280], "samples": 4, "engine": "BLENDER_EEVEE_NEXT", "dauer": 6.0,
                   "frames": 6 * FPS, "von": n, "bis": n, "rms": [0.0], "rms_hz": 60, "design": {}, "ausgabe": "x", "segs": segs}
            laufe(stadt, m, job, leute=Figuren())
        f, _ = haupt["kid"]
        links, rechts = f["teile"]["schuhe"]
        socke = next(q for q in bau.teile if q.farbe == "#F4EFE6" and q.parent is f["beine"][1])
        assert [q.hide_render for q in links] == [False, False] and [q.hide_render for q in rechts] == [fehlt] * 2
        assert socke.hide_render is not fehlt and f["beine"][1].location.x > 0
        unten = lambda q: min(p[2] for p in ecken(q))
        assert unten(socke) == pytest.approx(unten(links[0]), abs=0.01), "steht auf dem Boden"
