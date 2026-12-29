"""Szenenfeld `bewegung` ohne Blender: je Art die Wirkung vorher/nachher, Zustand ab dem ersten Bild, Fehlerfaelle."""
import copy
import json
import math

import pytest

from .stadt_attrappe import bildort, laufe
from .test_stadt_block import bau, ecken  # noqa: F401  (bau ist eine Fixture)
from .test_stadt_nebel import stadt, stadt_sets  # noqa: F401

from autopilot import dreid, stadt_story

WELT = stadt_story.lade_welt()
SATZ = "one two three four five six"
WORTE = [[w, 0.5 * k, 0.5 * k + 0.4] for k, w in enumerate(SATZ.split())]
FPS = 12
VORHER, NACHHER = 3, 33   # Bildnummern vor und nach einem Wechsel bei "three" (1.0 s)


def fig(fid="kid", platz="mitte", aktion="idle", ausdruck="neutral"):
    return {"id": fid, "ausdruck": ausdruck, "aktion": aktion, "platz": platz}


def szene(figs, req, bew, set_="bedroom", stil="block", **kw):
    s = {"satz": SATZ, "set": set_, "zeit": "nacht", "figuren": figs, "menge": False, "requisiten": req, "kamera": "medium",
         "sprecher": None, **kw}
    if stil:
        s["stil"] = stil
    if bew is not None:
        s["bewegung"] = bew
    return s


def e(art, wer, ab="three", **kw):
    return {"art": art, "wer": wer, "ab": ab, **kw}


def bilder(monkeypatch, s):
    s = dreid.loese_handlungen(s, WORTE, 0.0, 3.0)
    job = {"art": "stadt", "fps": FPS, "aufloesung": [720, 1280], "samples": 4, "engine": "BLENDER_EEVEE_NEXT", "dauer": 3.0,
           "frames": 3 * FPS, "rms": [0.0], "rms_hz": 60, "design": {}, "ausgabe": "x", "segs": [{"start": 0.0, "dauer": 3.0, "szene": s}]}
    return laufe(stadt, monkeypatch, job)


def ort(bild, name):
    return bild["orte"].get(name)


def arme(bau, fid):
    f = [f for f in bau.figuren if f["name"] == fid][-1]
    return [tuple(a.rotation_euler) for a, _ in f["arme"]]


@pytest.mark.parametrize("fid,stil", [("kid", "block"), ("granddad", "block"), ("bruno", None)])
def test_telefon_ans_ohr_neben_dem_kopf(monkeypatch, bau, fid, stil):
    s = szene([fig(fid)], ["phone"], [e("arm", fid, ziel="ohr")], stil=stil)
    b = bilder(monkeypatch, s)
    vor, nach = ort(b[VORHER], "req_phone"), ort(b[NACHHER], "req_phone")
    assert nach[0][2] > vor[0][2] + 0.2   # hoch ans Ohr
    g = stadt.GROESSE[fid]
    kopf_halb = 0.5 * g
    assert abs(nach[0][0]) - 0.12 * nach[2][0] >= kopf_halb - 0.02, "Telefon liegt neben dem Gesicht"
    assert nach[0][2] < 1.58 * g < nach[0][2] + 0.44 * nach[2][2]   # in Ohrhoehe


def test_arm_bewegt_die_blockhand_und_geht_wieder_runter(monkeypatch, bau):
    b = {}
    for ziel in ("hoch", "vor", "runter"):
        bilder(monkeypatch, szene([fig()], [], [e("arm", "kid", None, ziel=ziel)]))
        b[ziel] = arme(bau, "kid")
    assert len({str(v) for v in b.values()}) == 3


def test_zeigen_waehlt_den_arm_zur_seite_des_gezeigten(monkeypatch, bau):
    werte = []
    for platz in ("links", "rechts"):
        andere = "rechts" if platz == "links" else "links"
        bilder(monkeypatch, szene([fig("kid", andere), fig("granddad", platz)], [],
                                  [e("arm", "kid", None, ziel="zeigen", auf="granddad")]))
        werte.append(arme(bau, "kid"))
    assert werte[0] != werte[1]


def test_text_zwei_stufen_und_aus(monkeypatch, bau):
    s = szene([], ["phone"], [e("text", "phone", "five", text="7:31"), e("text", "phone", "two", text="")],
              kamera="detail", aufschrift={"phone": "7:30"})
    b = bilder(monkeypatch, s)
    namen = [sorted(n for n in b[k]["orte"] if n.startswith(("schrift", "bew_"))) for k in (2, 15, 33)]
    assert namen[0] == ["schrift0"] and namen[1] == ["bew_aus"] and len(namen[2]) == 1 and namen[2][0] != "schrift0"
    assert ort(b[2], "req_phone")[0] == ort(b[15], "req_phone")[0]   # das Telefon selbst springt nicht


def test_da_und_weg(monkeypatch, bau):
    b = bilder(monkeypatch, szene([fig()], ["letter"], [e("da", "letter")]))
    assert ort(b[VORHER], "req_letter") is None and ort(b[NACHHER], "req_letter") is not None
    b = bilder(monkeypatch, szene([fig()], ["letter"], [e("weg", "letter")]))
    assert ort(b[VORHER], "req_letter") is not None and ort(b[NACHHER], "req_letter") is None


@pytest.mark.parametrize("nach,hoch", [("tisch", stadt_sets.TISCH_Z), ("boden", 0.0)])
def test_weg_ablegen(monkeypatch, bau, nach, hoch):
    b = bilder(monkeypatch, szene([fig("granddad", aktion="hold")], ["letter"], [e("weg", "letter", nach=nach)]))
    assert ort(b[VORHER], "req_letter")[0][2] > 0.6
    assert ort(b[NACHHER], "req_letter")[0][2] == pytest.approx(hoch)


def test_mimik_wechselt(monkeypatch, bau):
    b = bilder(monkeypatch, szene([fig("max")], [], [e("mimik", "max", ausdruck="scared")], stil=None))
    assert b[VORHER]["bewegt"] != [] and stadt.bew.mimik({"bewegung": [{"art": "mimik", "wer": "max", "t0": 1.0, "ausdruck": "sad"}]},
                                                         "max", "happy", 0.5) == ("happy", None)
    ausdruck, lid = stadt.bew.mimik({"bewegung": [{"art": "mimik", "wer": "max", "t0": 1.0, "ausdruck": "sad"}]}, "max", "happy", 1.3)
    assert ausdruck == "sad" and 0 < lid < 1


def test_klingel_wackelt_und_leuchtet(monkeypatch, bau):
    b = bilder(monkeypatch, szene([fig()], ["phone"], [e("klingel", "phone")]))
    assert len({ort(b[k], "req_phone")[1] for k in range(0, 10)}) == 1
    assert len({ort(b[k], "req_phone")[1] for k in range(14, 30)}) > 3
    assert all("bew_klingel" in b[k]["orte"] for k in range(12, 36))   # durchgehend hell, nie dunkel
    assert "bew_klingel" not in b[0]["orte"]


def test_klingel_leuchtet_ab_dem_ersten_bild_bis_das_telefon_am_ohr_ist(monkeypatch, bau):
    b = bilder(monkeypatch, szene([fig(aktion="hold")], ["phone"], [e("klingel", "phone", None), e("arm", "kid", ziel="ohr")]))
    assert all("bew_klingel" in b[k]["orte"] for k in range(0, 14))
    assert "bew_klingel" not in b[NACHHER]["orte"]
    liegt = bilder(monkeypatch, szene([], ["phone"], [e("klingel", "phone", None)], kamera="detail"))
    assert all("bew_klingel" in liegt[k]["orte"] for k in liegt)


def test_zwei_sitzen_nebeneinander_in_der_kueche(monkeypatch, bau):
    s = szene([fig("kid", "links"), fig("granddad", "rechts")], ["sofa"],
              [e("sitz", "kid", "two"), e("sitz", "granddad", "four")], set_="kitchen")
    b = bilder(monkeypatch, s)
    kid = [ort(b[k], "block_kid")[0] for k in (2, 15, 33)]
    opa = ort(b[33], "block_granddad")[0]
    assert kid[1][2] > kid[0][2] and abs(kid[1][0] - ort(b[33], "req_sofa")[0][0]) < 0.4   # erst in der Mitte
    assert kid[2][0] < kid[1][0] - 0.3, "rutscht zur Seite"
    assert opa[0] - kid[2][0] > 1.3 and ort(b[33], "req_sofa")[2][0] == stadt.bew.SOFA_BREIT
    teile = [f for f in bau.figuren if f["name"] == "kid"][-1]["beine"]
    assert teile[0].rotation_euler[0] == pytest.approx(-1.45)


def test_morgen(monkeypatch, bau):
    b = bilder(monkeypatch, szene([fig()], [], [e("morgen", None)]))
    assert b[VORHER]["morgen"] == [0.0] and b[NACHHER]["morgen"] == [1.0]


def test_ab_null_gilt_ab_dem_ersten_bild(monkeypatch, bau):
    b = bilder(monkeypatch, szene([fig()], ["phone"], [e("arm", "kid", None, ziel="ohr")]))
    assert ort(b[0], "req_phone") == ort(b[NACHHER], "req_phone")
    assert ort(b[0], "req_phone")[0][2] > 1.0


def test_wortzeit_und_ohne_feld_unveraendert():
    s = szene([fig()], ["phone"], [e("klingel", "phone", "four")])
    assert dreid.loese_handlungen(s, WORTE, 0.0, 3.0)["bewegung"] == [{"art": "klingel", "wer": "phone", "t0": 1.5}]
    ohne = szene([fig()], ["phone"], None)
    assert dreid.loese_handlungen(ohne, WORTE, 0.0, 3.0) is ohne
    assert "bewegung" not in stadt.normalisiere(ohne)


def test_gehen_erst_ab_dem_wort_und_das_telefon_bleibt_an_der_hand(monkeypatch, bau):
    b = bilder(monkeypatch, szene([fig(aktion="hold")], ["phone"], [e("arm", "kid", None, ziel="ohr"), e("gehen", "kid")]))
    weg = [ort(b[k], "block_kid")[0][:2] for k in (0, 6, 30)]
    assert weg[0] == weg[1] != weg[2]
    assert [b[k]["bewegt"][0][3] for k in (6, 30)] == ["hold", "walk"]
    abstand = [ort(b[k], "req_phone")[0][0] - ort(b[k], "block_kid")[0][0] for k in (6, 30)]
    assert abs(abstand[0] - abstand[1]) < 0.3


def test_zweite_hand(monkeypatch, bau):
    s = szene([fig(aktion="hold")], ["letter", "phone"], [e("arm", "kid", None, ziel="ohr")])
    b = bilder(monkeypatch, s)
    assert ort(b[9], "req_phone")[0][0] < -0.5 < 0.2 < ort(b[9], "req_letter")[0][0]   # Zettel rechts, Telefon links am Ohr
    rechts = bilder(monkeypatch, szene([fig(aktion="hold")], ["phone"], [e("arm", "kid", None, ziel="ohr", hand="links")]))
    assert ort(rechts[9], "req_phone")[0][0] < -0.5
    assert pruefe(szene([fig()], ["phone"], [e("arm", "kid", ziel="ohr", hand="beide")]))


def pruefe(s):
    return [f for f in stadt_story._pruefe_szene(1, s, WELT) if "bewegung" in f]


@pytest.mark.parametrize("s", [
    szene([fig()], [], [e("tanzen", "kid")]),
    szene([fig()], [], [e("arm", "granddad", ziel="hoch")]),
    szene([fig()], [], [e("arm", "kid", ziel="ohr")]),
    szene([fig()], [], [e("arm", "kid", ziel="zeigen", auf="kid")]),
    szene([fig()], ["phone"], [e("klingel", "phone", "seven")]),
    szene([fig()], ["phone"], [e("klingel", "phone", w) for w in ("one", "two", "three", "four", "five", "six", None)]),   # 7: mit stil block hoechstens 6
    szene([fig()], [], [e("sitz", "kid")]),
    szene([fig(), fig("granddad", "links"), fig("max", "rechts")], ["sofa"], [e("sitz", w) for w in ("kid", "granddad", "max")]),
    szene([fig()], [], [e("morgen", None)], set_="square"),
    szene([fig()], ["phone"], [e("text", "phone", text="a"), e("text", "phone", text="b")]),
])
def test_fehlerfaelle_in_beiden_pruefungen(s):
    assert pruefe(s)
    with pytest.raises((ValueError, dreid.DreidFehler)):
        stadt.normalisiere(dreid.loese_handlungen(copy.deepcopy(s), WORTE, 0.0, 3.0))


def test_gueltige_szene_ohne_fehler_und_probeszenen():
    assert not pruefe(szene([fig()], ["calendar"], [e("text", "calendar", text="")], aufschrift={"calendar": "7:30"}))
    probe = json.loads((stadt_sets_wurzel() / "probe" / "szenen_block.json").read_text(encoding="utf-8"))
    assert 1 <= len(probe) <= 14
    arten = set()
    for p in probe:
        assert not stadt.bew.fehler(p["szene"]) and p["szene"]["stil"] == "block" and "satz" not in p["szene"]
        arten |= {x["art"] for x in p["szene"]["bewegung"]}
    assert arten == set(stadt.bew.ARTEN) - set(stadt.bew.BLOCK_ARTEN) - {"aufstehen", "zeiger", "kippen", "sprung", "wurf", "schritt", "glas", "dunkel"}   # die stehen in test_stadt_schule, test_stadt_anfang bzw. test_stadt_glas


def stadt_sets_wurzel():
    from pathlib import Path
    return Path(__file__).resolve().parents[1]


def test_detail_schrift_gross_genug(monkeypatch, bau):
    for req, text in (("phone", "7:31"), ("calendar", "SAMPLE")):
        b = bilder(monkeypatch, szene([], [req], [e("text", req, text=text)], kamera="detail", aufschrift={req: "7:30"}))[NACHHER]
        o, _, sk = ort(b, "req_" + req)
        ziel = tuple(a + c for a, c in zip(b["kamera"], b["blick"]))
        _, _, z, breite, hoch = stadt_sets.AUFSCHRIFT_ORT[req][:5]
        cap = stadt.bew.cap_hoehe(text, breite, hoch) * sk[0]
        y = [stadt.bildpunkt(b["kamera"], ziel, b["linse"], b["ziel_f"], (o[0], o[1], o[2] + z * sk[2] + q * cap / 2))[1] for q in (-1, 1)]
        assert math.fabs(y[0] - y[1]) >= 0.05


def test_zwei_bewegungen_am_szenenende_behalten_ihre_reihenfolge():
    # beide Woerter liegen so spaet, dass der Beginn vorgezogen wird: nie zweimal derselbe Zeitpunkt, Reihenfolge der Woerter bleibt
    worte = [("one", 0.0, 0.5), ("five", 2.6, 2.75), ("six", 2.8, 3.0)]
    for dreh in (1, -1):
        liste = [e("arm", "kid", "five", ziel="vor"), e("arm", "kid", "six", ziel="ohr")][::dreh]
        neu = dreid.loese_handlungen(szene([fig()], ["phone"], liste), worte, 0.0, 3.0)["bewegung"]
        zeit = {b["ziel"]: b["t0"] for b in neu}
        assert zeit["vor"] < zeit["ohr"] < 3.0 and [b["ziel"] for b in neu] == [b["ziel"] for b in liste]
        stadt.normalisiere({**szene([fig()], ["phone"], []), "bewegung": neu})


def test_automatik_kennt_weder_block_noch_bewegung_noch_telefonklang():
    welt = stadt_story.lade_welt()
    plan = {"id": "a99", "serie": "town", "linie": "A", "folge": 99, "teil": 1, "teile": 1, "schluss": "none", "ohne_except": False}
    d = {"titel": "T", "caption": "C?", "hashtags": [], "szenen": [{"satz": "One.", "stil": "block", "bewegung": [e("morgen", None)]}]}
    assert not {"stil", "bewegung"} & set(stadt_story._baue_folge(d, plan, [])["szenen"][0])
    assert not {"klingeln", "ticken"} & set(stadt_story.KLAENGE_AUTOMATIK) and set(stadt_story.KLAENGE_AUTOMATIK) < set(stadt_story.KLAENGE)
    assert welt


def punkte_im_bild(b, punkte):
    return [bildort(stadt, b, p) for p in punkte]


@pytest.mark.parametrize("hand", ["links", "rechts"])
def test_nah_mit_telefon_am_ohr_kopf_und_telefon_ganz_im_bild(monkeypatch, bau, hand):
    b = bilder(monkeypatch, szene([fig(aktion="hold")], ["phone"], [e("arm", "kid", ziel="ohr", hand=hand)], kamera="close"))
    assert all(math.dist(b[k]["kamera"], b[k + 1]["kamera"]) < 0.03 for k in range(35))   # kein Ruck
    o, _, sk = ort(b[NACHHER], "req_phone")
    kind, _, g = ort(b[NACHHER], "block_kid")
    rand = [(o[0] + q * 0.12 * sk[0], o[1], o[2] + z * sk[2]) for q in (-1, 1) for z in (0.0, 0.44)]
    kopf = [(kind[0] + q * 0.6 * g[0], kind[1], kind[2] + 1.6 * g[2]) for q in (-1, 1)]
    assert all(0.0 <= x <= 1.0 and 0.0 <= y <= 1.0 for x, y in punkte_im_bild(b[NACHHER], rand + kopf))


def test_blockmund_neutral_fast_gerade_happy_klar():
    from stadt_figuren import MIMIK
    hoehe = {n: 0.032 * stadt.block.BLOCK_MUND.get(m[3], m[3]) for n, m in MIMIK.items()}
    assert 0 <= hoehe["neutral"] < 0.01 and hoehe["happy"] > 0.05


def test_liste_je_halter_ein_blatt(monkeypatch, bau):
    s = szene([fig("kid", "links", "hold"), fig("mother", "mitte", "hold"), fig("neighbour", "rechts", "hold")], ["list"],
              [e("arm", f, ziel="vor") for f in ("kid", "mother", "neighbour")], set_="street", kamera="wide", reihe=True, weit=True)
    b = bilder(monkeypatch, s)[NACHHER]
    orte = [v[0] for k, v in b["orte"].items() if k.startswith("req_list")]
    assert len(orte) == 3 and len({round(o[0], 1) for o in orte}) == 3
    assert stadt.MASSE["list"][2] > 1.5 * stadt.MASSE["letter"][2]


@pytest.mark.parametrize("stil", ["block", None])
def test_liste_in_beiden_pruefungen(monkeypatch, bau, stil):
    s = szene([fig("bruno", aktion="hold")], ["list"], None, stil=stil, aufschrift={"list": "SAMPLE PAGE"})
    assert not pruefe(s)
    assert ort(bilder(monkeypatch, s)[NACHHER], "req_list")


@pytest.mark.parametrize("figs,req", [([("kid", "hold")], ["calendar", "phone"]), ([("kid", "idle")], ["cup", "phone"])])
def test_telefon_steht_vor_dem_abheben_nie_lose_am_boden(monkeypatch, bau, figs, req):
    b = bilder(monkeypatch, szene([fig(f, aktion=a) for f, a in figs], req, [e("arm", "kid", ziel="ohr")]))
    for k in (0, VORHER, NACHHER):
        t = ort(b[k], "req_phone")
        assert t is None or t[0][2] > 0.15, (k, t)
    assert ort(b[NACHHER], "req_phone")[0][2] > 0.5


def test_tuer_ohne_bett_und_gehen_zur_tuer(monkeypatch, bau):
    s = szene([fig(aktion="hold")], ["door_open", "phone"], [e("gehen", "kid")], kamera="low")
    assert stadt.welt_name(s) == "bedroom_ohnebett" and stadt.welt_name({**s, "stil": None}) == "bedroom"
    b = bilder(monkeypatch, s)
    vor, nach = ort(b[VORHER], "block_kid"), ort(b[NACHHER], "block_kid")
    assert nach[0][1] > vor[0][1] + 0.2   # von der Kamera weg, zur Tuer
    assert 0.8 < abs(nach[1][2] - vor[1][2]) < 1.5   # Dreiviertelprofil, nicht Ruecken
    x, y = bildort(stadt, b[NACHHER], (nach[0][0], nach[0][1], nach[0][2] + 1.6 * nach[2][2]))
    assert 0.1 < x < 0.9 and 0.1 < y < 0.9


def test_schulterblick_zwei_sitzende(monkeypatch, bau):
    s = szene([fig("kid", "rechts", "look_left"), fig("granddad", "links")], ["sofa"],
              [e("sitz", "granddad", None), e("sitz", "kid", None)], set_="kitchen", kamera="over_shoulder", sprecher="kid")
    b = bilder(monkeypatch, s)[NACHHER]
    kind, opa = ort(b, "block_kid"), ort(b, "block_granddad")
    x, _ = bildort(stadt, b, (kind[0][0], kind[0][1], kind[0][2] + 1.5 * kind[2][2]))
    for q in (-1, 1):   # Kopf des Kindes ganz im Bild
        assert 0.0 < bildort(stadt, b, (kind[0][0] + q * 0.57 * kind[2][0], kind[0][1], kind[0][2] + 1.5 * kind[2][2]))[0] < 1.0
    ox, _ = bildort(stadt, b, (opa[0][0], opa[0][1], opa[0][2] + 1.2 * opa[2][2]))
    assert 0.25 < x < 0.75 and (ox < 0.1 or ox > 0.9), "Grandad nur angeschnitten am Rand"
    innen = opa[0][0] - math.copysign(0.45 * opa[2][0], opa[0][0] - kind[0][0])
    assert 0.0 < bildort(stadt, b, (innen, opa[0][1], opa[0][2] + 1.2 * opa[2][2]))[0] < 1.0, "seine Schulter ist im Bild"
