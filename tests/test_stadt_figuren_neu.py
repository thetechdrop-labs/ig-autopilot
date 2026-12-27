"""Figuren `elder` und `giant` und Szenenfeld `auf` ohne Blender."""
import itertools
import json
import math
import re

from types import SimpleNamespace as N

import pytest

from .test_stadt_bildfehler import auftrag
from .test_stadt_nebel import stadt, stadt_sets, szene
from .stadt_attrappe import Ding, laufe

import stadt_figuren  # noqa: E402  (Pfad setzt test_stadt_nebel)

from autopilot import stadt_story  # noqa: E402

WELT = stadt_story.lade_welt()
AUSSEN = [s for s in stadt.SETS if s not in stadt_sets.INNEN]


def fig(fid, platz="mitte", aktion="idle", ausdruck="neutral"):
    return {"id": fid, "ausdruck": ausdruck, "aktion": aktion, "platz": platz}


RIESE = [fig("giant")]
ZU_ZWEIT = [fig("giant", "hinten"), fig("bruno", "rechts")]
ZU_DRITT = [fig("pup_a", "links"), fig("giant", "hinten"), fig("elder", "rechts")]
HUSTEN = [{"art": "husten", "wer": "giant", "t0": 1.0, "t1": 2.0}]


def bild(figuren=RIESE, **kw):
    return szene(**{"set": "square", "kamera": "wide", "figuren": figuren, **kw})


def auf_bild(requisiten=("box", "lantern"), figuren=(), **kw):
    return bild(list(figuren), **{"set": "kitchen", "kamera": "medium", "requisiten": list(requisiten), "auf": "box", **kw})


def lehnt_ab(s, anfang):
    with pytest.raises(ValueError, match=anfang):
        stadt.normalisiere(s)
    fehler = stadt_story._pruefe_szene(3, s, WELT)
    assert any(f.startswith(f"szene 3: {anfang}") for f in fehler), fehler


def erlaubt(s):
    out = stadt.normalisiere(s)
    assert [f["id"] for f in out["figuren"]] == [f["id"] for f in s["figuren"]]
    assert stadt_story._pruefe_szene(1, {"satz": "a b", **s}, WELT) == []
    return out


def film(monkeypatch, szenen, sekunden=4.0, fps=5, tempo=True, leute=None):
    job = auftrag(szenen, sekunden=sekunden)
    job["fps"], job["frames"] = fps, int(job["dauer"] * fps)
    if not tempo:
        del job["tempo"]
    with monkeypatch.context() as m:
        bilder = laufe(stadt, m, job, leute=leute)
    return (*stadt.regie(job), bilder)


# ---------- Namen und Regeln ----------
def test_namen_und_werte():
    assert {"elder", "giant"} <= set(stadt.FIGUREN) == set(stadt_figuren.STECKBRIEF)
    assert stadt.GROESSE == {n: p["gr"] for n, p in stadt_figuren.STECKBRIEF.items()}
    assert stadt.GANG == {n: p["gang"] for n, p in stadt_figuren.STECKBRIEF.items() if "gang" in p}
    assert stadt.RIESE_NEBEN and set(stadt.RIESE_NEBEN) == set(stadt_story.RIESE_NEBEN)
    assert stadt.AUF_DINGE == stadt_story.AUF_DINGE


@pytest.mark.parametrize("figuren", [[fig("elder")], [fig("elder", "links"), fig("mum", "rechts")], RIESE, ZU_ZWEIT, ZU_DRITT])
def test_figuren_erlaubt(figuren):
    erlaubt(bild(figuren))


@pytest.mark.parametrize("kw", [
    *({"set": s} for s in stadt_sets.INNEN),
    {"figuren": ZU_DRITT[:2] + [fig("emma")] + [fig("bruno")]}, {"figuren": [fig("giant"), fig("mum")]},
    {"figuren": ZU_DRITT, "reihe": True}, {"reihe": True}, {"handlungen": HUSTEN}, {"requisiten": ["sofa"]}, {"requisiten": ["mirror"]},
    {"figuren": [fig("giant", aktion="hold")], "requisiten": ["key"]}, {"kamera": "detail"},
    {"figuren": ZU_ZWEIT, "zuletzt": "bruno"}, {"alle_laternen": True},
    {"set": "school", "leerer_tisch": True},
    {"requisiten": ["collar"], "aufschrift": {"collar": ["a", "b"]}}])
def test_giant_verboten(kw):
    s = bild(**kw)
    with pytest.raises(ValueError):
        stadt.normalisiere(s)
    fehler = stadt_story._pruefe_szene(3, s, WELT)
    assert any(f.startswith("szene 3: giant: ") for f in fehler), fehler


def test_giant_schulter_wird_medium():
    s = bild(ZU_ZWEIT, kamera="over_shoulder")
    assert stadt.normalisiere(s)["kamera"] == "medium"


@pytest.mark.parametrize("kw", [
    {"requisiten": ["lantern"]}, {"requisiten": ["box"]}, {"requisiten": ["box", "key", "cup"]},
    {"requisiten": ["box", "lantern", "photo", "letter"]}, {"requisiten": ["box", "lantern", "mirror"]},
    {"requisiten": ["box", "lantern", "sofa"]}, {"requisiten": ["box", "lantern", "gift"], "offen": "gift"},
    {"requisiten": ["box", "lantern"], "viele": "lantern"}, {"auf": "cake"}, {"auf": True}, {"auf": "sofa"}, {"kamera": "above"},
    {"alle_laternen": True}, {"figuren": [fig("bruno", aktion="hold")], "requisiten": ["box", "lantern"]},
    {"figuren": [fig("bruno", aktion="hold")], "requisiten": ["lantern", "box"]}])
def test_auf_verboten(kw):
    lehnt_ab(auf_bild(**kw), "auf")


@pytest.mark.parametrize("requisiten, figuren", [
    (["box", "lantern"], []), (["box", "photo", "letter"], [fig("bruno")]), (["letter", "box", "cup"], [fig("bruno")]),
    (["lantern", "box", "photo", "letter"], [fig("bruno", aktion="hold")])])
def test_auf_erlaubt(requisiten, figuren):
    assert erlaubt(auf_bild(requisiten, figuren))["auf"] == "box"


def test_autor_bekommt_nichts_davon():
    for serie, linie in (("town", "A"), ("emma", "E")):
        text = json.dumps(stadt_story._prompt(WELT, stadt_story._plane(linie, [], WELT), []))
        assert not re.search(r"\b(elder|giant|auf)\b", text)
        schema = stadt_story.folge_schema(WELT, serie)
        felder = schema["properties"]["szenen"]["items"]["properties"]
        assert "auf" not in felder
        assert not re.search(r"\b(elder|giant)\b", json.dumps(schema))
    assert not {"elder", "giant"} & set(WELT["figuren"])   # daraus entsteht der Prompt


# ---------- Figurenmodul mit nachgebauten Grundformen ----------
class Ort(list):
    x, y, z = (property(lambda s, i=i: s[i], lambda s, v, i=i: s.__setitem__(i, v)) for i in range(3))


class Teil:
    def __init__(self, ort=(0, 0, 0), eltern=None, rot=None, skala=None, halb=0.0):
        self.location, self.parent, self.halb = ort, eltern, halb
        self.rotation_euler, self.scale, self.hide_render = tuple(rot or (0, 0, 0)), tuple(skala or (1, 1, 1)), False

    def __setattr__(self, name, wert):
        object.__setattr__(self, name, Ort(wert) if name == "location" else wert)


def nachbau(monkeypatch):
    teile = []

    def neu(*a, **kw):
        teile.append(Teil(*a, **kw))
        return teile[-1]
    formen = {
        "leer": lambda ort, eltern=None, rot=None, skala=None: neu(ort, eltern, rot, skala),
        "kugel": lambda pos, achsen, farbe, eltern=None, rot=None, seg=24, rau=0.85: neu(pos, eltern, rot, halb=achsen[2]),
        "halbkugel": lambda pos, achsen, farbe, eltern=None, rot=None: neu(pos, eltern, rot, halb=achsen[2]),
        "lachkugel": lambda pos, achsen, farbe, form, eltern=None: neu(pos, eltern),
        "kasten": lambda pos, groesse, farbe, bevel=0.05, eltern=None, rot=None: neu(pos, eltern, rot, halb=groesse[2] / 2),
        "kegel": lambda pos, r, h, farbe, r2=None, eltern=None, rot=None, seg=20: neu(pos, eltern, rot, halb=h / 2),
        "strang": lambda a, b, r, farbe, eltern=None: neu((0, 0, 0), eltern),
        "schlauch": lambda punkte, r, farbe, eltern=None, seg=6: neu((0, 0, 0), eltern),
        "schwanz": lambda punkte, radien, farbe, spitze=None, ab=0, eltern=None, seg=16: neu((0, 0, 0), eltern),
        "flaeche": lambda punkte, flaechen, farbe, eltern=None, pos=(0, 0, 0), key=None, dicke=0.0: neu(pos, eltern),
        "bogen": lambda pos, r, dicke, von, bis, farbe, eltern=None, rot=None: neu(pos, eltern, rot),
    }
    for name, form in formen.items():
        monkeypatch.setattr(stadt_figuren, name, form)
    return teile


def hoehe(t):
    """Oberkante eines Teils in Massen der Figur (ohne Drehungen)."""
    z, o = t.location[2] + t.halb * t.scale[2], t.parent
    while o is not None:
        z, o = o.location[2] + o.scale[2] * z, o.parent
    return z


@pytest.mark.parametrize("name", ["elder", "giant"])
def test_oben_deckt_jedes_teil(monkeypatch, name):
    teile = nachbau(monkeypatch)
    stadt_figuren.baue_figur(name, None)
    assert max(map(hoehe, teile)) <= stadt.OBEN[name]


@pytest.mark.parametrize("name", ["elder", "giant"])
def test_jede_mimik_mal_jede_aktion(monkeypatch, name):
    nachbau(monkeypatch)
    f = stadt_figuren.baue_figur(name, None)
    stadt_figuren.klecks(f)
    stadt_figuren.schlafstriche(f)
    aktionen = [a for a in stadt.AKTIONEN if name != "giant" or a != "hold"]
    for ausdruck, aktion, spricht, schlaf in itertools.product(stadt.AUSDRUECKE, aktionen, (False, True), (False, True)):
        for t in (0.0, 0.7, 3.2):
            f["lt"] = t
            stadt_figuren.bewege(f, t, ausdruck, aktion, spricht, 0.6, 1, schlaf=schlaf)
            assert all(math.isfinite(v) for v in (*f["kopf"].location, *f["kopf"].rotation_euler, *f["koerper"].location))


def test_elder_gebeugt_und_langsamer(monkeypatch):
    nachbau(monkeypatch)
    alt, mum = (stadt_figuren.baue_figur(n, None) for n in ("elder", "mum"))
    for f in (alt, mum):
        f["lt"] = 1.0
        stadt_figuren.bewege(f, 0.1, "neutral", "walk", False, 0.0)
    assert alt["kopf"].location[1] < mum["kopf"].location[1] == 0.0 and alt["kopf"].location[2] < mum["kopf"].location[2]
    assert alt["beine"][1].rotation_euler[0] < mum["beine"][1].rotation_euler[0]
    weg = {}
    for n in ("elder", "mum"):
        s = stadt.normalisiere(bild([fig(n, aktion="walk")]))
        weg[n] = math.dist(*(stadt.stellung(s, 0, t, False)["lage"][0][:2] for t in (0.0, 3.0)))
    assert weg["elder"] == pytest.approx(0.65 * weg["mum"])


@pytest.mark.parametrize("name", ["elder", "giant"])
def test_film_mit_echter_figur(monkeypatch, name):
    nachbau(monkeypatch)
    monkeypatch.setattr(stadt_figuren.stadt_sets, "OPTIK", {"rund": False, "glas": False})
    aktionen = [a for a in stadt.AKTIONEN if name != "giant" or a != "hold"]
    szenen = [bild([fig(name, aktion=a, ausdruck=stadt.AUSDRUECKE[k % 5])], sprecher=name) for k, a in enumerate(aktionen)]
    szenen.append(bild([fig(name)], schlaeft=[name]))
    _, _, bilder = film(monkeypatch, szenen, sekunden=1.0, leute=stadt_figuren)
    assert len(bilder) == 5 * len(szenen)


# ---------- giant ganz im Bild ----------
def rechteck(b, name):
    ort, _, skala = b["orte"]["fig_" + name]
    g, ziel = skala[0], tuple(a + c for a, c in zip(b["kamera"], b["blick"]))
    cam = (b["kamera"], ziel, b["linse"], b["ziel_f"])
    quer = math.atan2(ziel[0] - b["kamera"][0], ziel[1] - b["kamera"][1])
    return stadt.rechteck(cam, stadt.quader(ort[0], ort[1], ort[2], ort[2] + stadt.OBEN[name] * g, stadt.HALB[name] * g, 0.0, -quer))


def ganz_im_bild(bilder, einst, nur_mit_riese=False):
    raender = []
    for nr, b in bilder.items():
        if nur_mit_riese and "fig_giant" not in b["orte"]:
            continue
        r = rechteck(b, "giant")
        assert 0.0 <= r[0] and r[2] <= 1.0 and stadt.GESICHT_OBEN <= r[1] and r[3] <= 1.0, (nr, r)
        raender.append(r)
    assert raender
    return raender


@pytest.mark.parametrize("tempo", [True, False])
@pytest.mark.parametrize("kamera", ["wide", "medium", "low", "close", "high", "tracking"])
@pytest.mark.parametrize("figuren", [RIESE, ZU_ZWEIT, ZU_DRITT, [fig("giant", aktion="walk")],
                                     [fig("giant", "hinten", "walk"), fig("emma", "links", "walk")]])
def test_giant_ganz_im_bild(monkeypatch, kamera, figuren, tempo):
    s = bild(figuren, kamera=kamera, sprecher=figuren[-1]["id"])
    _, einst, bilder = film(monkeypatch, [s, s], tempo=tempo)
    ganz_im_bild(bilder, einst)
    if einst:
        assert all(e["fokus"] is None for e in einst)
    for b in bilder.values():
        assert b["orte"]["fig_giant"][0][2] == 0.0   # nie auf einem Podest


@pytest.mark.parametrize("kw", [*({"set": s} for s in AUSSEN), {"schlaeft": ["giant"]}, {"requisiten": ["lantern"]}, {"requisiten": ["photo"], "aufschrift": {"photo": "seven"}},
                                {"menge": True}])
def test_giant_ganz_im_bild_sets_und_dinge(monkeypatch, kw):
    s = bild(**kw)
    stumm = N(bewege=lambda *a, **k: None, lidschlag=stadt_figuren.lidschlag, schlafstriche=lambda f: [],
              baue_figur=lambda n, w=None, farbe=None: {"name": n, "gr": stadt.GROESSE[n], "wurzel": Ding()})
    _, einst, bilder = film(monkeypatch, [s], leute=stumm)
    ganz_im_bild(bilder, einst)


def test_giant_erst_am_ende(monkeypatch):
    s = bild(ZU_ZWEIT, zuletzt="giant")
    _, einst, bilder = film(monkeypatch, [s, s])
    assert any("fig_giant" not in b["orte"] for b in bilder.values())
    ganz_im_bild(bilder, einst, nur_mit_riese=True)


@pytest.mark.parametrize("figuren", [ZU_ZWEIT, ZU_DRITT])
def test_kleine_verdecken_die_augen_nicht(monkeypatch, figuren):
    _, _, bilder = film(monkeypatch, [bild(figuren)])
    for b in bilder.values():
        ort = b["orte"]["fig_giant"][0]
        ziel = tuple(a + c for a, c in zip(b["kamera"], b["blick"]))
        x, y = stadt.bildpunkt(b["kamera"], ziel, b["linse"], b["ziel_f"], (ort[0], ort[1], ort[2] + 1.66 * 2.0))
        for f in figuren:
            if f["id"] != "giant":
                r = rechteck(b, f["id"])
                assert not (r[0] <= x <= r[2] and r[1] <= y <= r[3]), f["id"]


# ---------- auf: Dinge auf dem Karton ----------
def lage_oben(b, dinge):
    """Unterkanten auf dem Deckel, ganz auf der Flaeche, nebeneinander."""
    (bx, by, bz), rot, skala = b["orte"]["req_box"]
    gross, dreh, spannen = skala[0], rot[2], []
    for r in dinge:
        (x, y, z), r_rot, r_skala = b["orte"]["req_" + r]
        k = r_skala[0]
        assert z + stadt.AUF_UNTEN[r] * k == pytest.approx(bz + stadt.BOX_OBEN * gross)
        quer = (x - bx) * math.cos(dreh) + (y - by) * math.sin(dreh)
        tief = -(x - bx) * math.sin(dreh) + (y - by) * math.cos(dreh)
        hb, ht, _ = stadt.MASSE[r]
        assert abs(quer) + hb * k <= 0.3 * gross and abs(tief) + ht * k <= 0.25 * gross
        assert r_rot[2] == pytest.approx(dreh)
        spannen.append((quer - hb * k, quer + hb * k))
    spannen.sort()
    assert all(a[1] <= b_[0] + 1e-9 for a, b_ in zip(spannen, spannen[1:]))


def test_masse_des_kartons():
    assert stadt.BOX_OBEN == pytest.approx(0.42 + 0.08 / 2)   # Deckel aus req_box


@pytest.mark.parametrize("kamera", ["wide", "medium", "close", "detail", "low", "high"])
@pytest.mark.parametrize("figuren", [[], [fig("bruno")], [fig("bruno", "links"), fig("emma", "rechts")]])
@pytest.mark.parametrize("dinge, text", [(["lantern"], False), (["photo", "letter"], True), (["lantern", "letter"], True)])
def test_auf_bild_fuer_bild(monkeypatch, kamera, figuren, dinge, text):
    aufschrift = {"aufschrift": {"box": "seven"}} if text else {}
    s = auf_bild(["box", *dinge], figuren, kamera=kamera, **aufschrift)
    _, _, bilder = film(monkeypatch, [s])
    for b in bilder.values():
        lage_oben(b, dinge)
    # Karton samt Obenauf als ein Ding: irgendwann ganz im Bild (ohne Figuren in jedem Bild)
    ganz = []
    for b in bilder.values():
        (bx, by, bz), rot, skala = b["orte"]["req_box"]
        cam = (b["kamera"], tuple(a + c for a, c in zip(b["kamera"], b["blick"])), b["linse"], b["ziel_f"])
        _, _, h = stadt.auf_lage(dinge, skala[0], 1.0 if figuren and kamera != "detail" else skala[0])
        r = stadt.rechteck(cam, stadt.quader(bx, by, bz, bz + h, 0.3 * skala[0], 0.29 * skala[0], rot[2]))
        ganz.append(r[0] >= 0.0 and r[2] <= 1.0 and r[1] >= stadt.GESICHT_OBEN and r[3] <= 1.0)
    assert all(ganz) if not figuren or kamera == "detail" else any(ganz), ganz


def test_auf_gehaltenes_bleibt_in_der_pfote(monkeypatch):
    s = auf_bild(["lantern", "box", "photo"], [fig("bruno", aktion="hold")])
    _, _, bilder = film(monkeypatch, [s])
    for b in bilder.values():
        lage_oben(b, ["photo"])
        assert b["orte"]["req_lantern"][0][2] == pytest.approx(0.73 * stadt.GROESSE["bruno"])


def test_auf_brief_mit_tasse_kein_stapel(monkeypatch):
    _, _, bilder = film(monkeypatch, [auf_bild(["box", "letter", "cup"], [fig("bruno")])])
    for b in bilder.values():
        lage_oben(b, ["letter"])


def test_bildton_auftrag_behaelt_auf():
    from probe import bildton_job
    assert "auf" in bildton_job.SZENE_FELDER
