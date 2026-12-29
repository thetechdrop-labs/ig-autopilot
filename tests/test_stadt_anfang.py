"""Anfang von Szene 1: `ab` in Sekunden und das Folgenfeld `regelzeile`. Ohne Blender; nur Platzhaltertexte."""
import pytest
from PIL import Image, ImageChops

from .stadt_attrappe import laufe
from .test_stadt_block import bau, stadt_figuren  # noqa: F401  (bau ist eine Fixture)
from .test_stadt_nebel import stadt, stadt_sets  # noqa: F401

from autopilot import dreid, reel, stadt_story
from autopilot.dreid_blender import stadt_bewegung as bew

SATZ = "one two three four five six."
WORTE = [[w, 0.3 * k, 0.3 * k + 0.25] for k, w in enumerate(SATZ.split())]


def szene(*eintraege, satz=SATZ):
    return {"satz": satz, "set": "bedroom", "zeit": "tag", "figuren": [{"id": "kid", "ausdruck": "happy", "aktion": "idle", "platz": "mitte"}],
            "menge": False, "requisiten": [], "kamera": "close", "sprecher": None, "stil": "block", "bewegung": list(eintraege)}


def mimik(ab, ausdruck="scared"):
    return {"art": "mimik", "wer": "kid", "ab": ab, "ausdruck": ausdruck}


@pytest.mark.parametrize("ab", [0, 0.0, 0.4, 2])
def test_zahl_ist_erlaubt_und_wird_sekunde(ab):
    s = szene(mimik(ab))
    assert bew.fehler(s) == []
    assert dreid.loese_handlungen(s, WORTE, 0.0, 3.0)["bewegung"][0]["t0"] == ab


@pytest.mark.parametrize("ab", [-0.1, True, False, float("nan"), float("inf")])
def test_falsche_zahl_ist_ein_fehler(ab):
    assert any("ab" in f for f in bew.fehler(szene(mimik(ab))))


def test_zahl_groesser_als_die_szene():
    with pytest.raises(dreid.DreidFehler, match="liegt nicht in der Szene"):
        dreid.loese_handlungen(szene(mimik(3.5)), WORTE, 0.0, 3.0)


def test_zahl_nur_in_szene_eins():
    welt = stadt_story.lade_welt()
    meldung = lambda i: [f for f in stadt_story._pruefe_szene(i, szene(mimik(0.4)), welt) if "nur in Szene 1" in f]
    assert meldung(1) == [] and len(meldung(2)) == 1


@pytest.mark.parametrize("zahl", [0.1, 0.9])
def test_wort_und_zahl_gemischt(zahl):
    s = szene(mimik("four", "sad"), mimik(zahl))   # "four" beginnt bei 0.9 s
    assert bew.fehler(s) == []
    out = dreid.loese_handlungen(s, WORTE, 0.0, 3.0)
    a, b = bew.eintraege(out, "mimik", "kid")
    assert b["t0"] - a["t0"] >= bew.DAUER - 1e-6 and a["t0"] == zahl
    assert bew.fehler(out) == []


def test_nur_woerter_bleiben_wie_bisher():
    out = dreid.loese_handlungen(szene(mimik("two", "sad"), mimik("three")), WORTE, 0.0, 3.0)
    assert [x["t0"] for x in out["bewegung"]] == [0.3, 0.6]


def renderer(tmp_path, satz=SATZ, dauer=2.0, worte=None, **folge):
    worte = WORTE if worte is None else worte
    Image.new("RGB", (108, 192), (128, 128, 128)).save(tmp_path / "f_0001.png")
    segs = [{"art": "intro", "start": 0.0, "dauer": dauer, "sprech": satz, "woerter": worte, "szene": szene(satz=satz)},
            {"art": "inhalt", "start": dauer, "dauer": 4.0, "sprech": "seven", "woerter": [["seven", dauer + 0.1, dauer + 0.5]],
             "szene": szene(satz="seven")}]
    return reel.StadtRenderer(segs, dauer + 4.0, tmp_path, 12, {"id": "x", "serie": "town", "folge": 1, "schluss": "none", "titel": "t", **folge})


def gleich(a, b):
    return ImageChops.difference(a.convert("RGB"), b.convert("RGB")).getbbox() is None


def test_ohne_feld_und_false_wie_bisher(tmp_path):
    a, b = renderer(tmp_path), renderer(tmp_path, regelzeile=False)
    assert a.regel is b.regel is None
    assert all(gleich(a.frame(t), b.frame(t)) for t in (0.0, 0.5, 1.2, 2.2))


def test_kurzer_satz_endet_mit_der_szene(tmp_path):
    r = renderer(tmp_path, regelzeile=True)
    assert r.regel[1] == 2.0 and gleich(r.frame(0.0), r.frame(1.9))
    assert r._story_wort(2.0) is None   # keines der sechs Woerter noch einmal
    assert r._story_wort(2.15) == "seven"


def test_langer_satz_ab_2_5_wort_fuer_wort(tmp_path):
    worte = [[w, 0.6 * k, 0.6 * k + 0.5] for k, w in enumerate(SATZ.split())]
    r = renderer(tmp_path, dauer=3.8, worte=worte, regelzeile=True)
    ohne = renderer(tmp_path, dauer=3.8, worte=worte)
    assert r.regel[1] == 2.5 and not gleich(r.frame(2.4), ohne.frame(2.4))
    assert gleich(r.frame(2.5), ohne.frame(2.5)) and r._story_wort(2.5) == "five"


def test_nur_der_erste_satz_und_nie_in_den_zweiten(tmp_path):
    satz = "one two three. four five six."
    worte = [[w, 0.4 * k, 0.4 * k + 0.35] for k, w in enumerate(satz.split())]
    r = renderer(tmp_path, satz=satz, dauer=3.0, worte=worte, regelzeile=True)
    assert r.regel[1] == pytest.approx(1.2)
    assert r._story_wort(1.2) == "four"
    eins = renderer(tmp_path, satz="one two three.", dauer=3.0, worte=worte[:3], regelzeile=True)
    assert gleich(r.regel[0], eins.regel[0])


@pytest.mark.parametrize("woerter", [3, 12, 14])
def test_hoechstens_drei_zeilen_im_bild(woerter):
    satz = " ".join(["wordword"] * woerter)
    zeilen, groesse = reel.stadt_regelzeilen(satz)
    assert 1 <= len(zeilen) <= 3 and " ".join(zeilen) == satz and groesse <= 104
    ebene = reel.stadt_regel({"start": 0.0, "dauer": 3.0, "woerter": [], "szene": {"satz": satz}})[0]
    links, oben, rechts, unten = ebene.getchannel("A").point(lambda a: 255 if a > 200 else 0).getbbox()
    assert links >= 40 and rechts <= reel.W - 40 and reel.STADT_KOPF_Y + 30 < oben and unten < 700


def test_satz_der_nie_lesbar_passt(tmp_path):
    satz = " ".join(["wordword"] * 80)
    assert reel.stadt_regelzeilen(satz) is None
    assert renderer(tmp_path, satz=satz, regelzeile=True).regel is None


def test_regelzeile_muss_wahrheitswert_sein():
    assert "regelzeile: muss true oder false sein" in stadt_story.pruefe_folge({"regelzeile": "ja"})


def test_augen_auf_nur_am_filmanfang():
    assert dreid.augen_auf(szene(mimik(0.4)), {}, 0.0) == {"augen_auf": 1.25}
    assert dreid.augen_auf(szene(mimik("two")), {"regelzeile": True}, 0.0) == {"augen_auf": 1.25}
    assert dreid.augen_auf(szene(mimik("two")), {}, 0.0) == {} and dreid.augen_auf(None, {"regelzeile": True}, 0.0) == {}


def lider(monkeypatch, bau, **zusatz):
    """Bedeckte Augenhoehe je Figur bei 0; 0,3; 0,5; 0,8; 1,2 s."""
    s = szene(mimik(0.4))
    s["figuren"] = [{"id": i, "ausdruck": "happy", "aktion": "idle", "platz": p} for i, p in (("kid", "links"), ("small_kid", "mitte"), ("teen", "rechts"))]
    s = {**dreid.loese_handlungen(s, WORTE, 0.0, 2.0), **zusatz}
    job = {"art": "stadt", "fps": 10, "aufloesung": [720, 1280], "samples": 4, "engine": "BLENDER_EEVEE_NEXT", "dauer": 2.0, "frames": 20,
           "rms": [0.0], "rms_hz": 60, "design": {}, "ausgabe": "x", "segs": [{"start": 0.0, "dauer": 2.0, "szene": s}]}
    zu = lambda: [0.0 if a["lid"].hide_render else a["lid"].scale[2] for f in bau.figuren[-3:] for a in f["teile"]["augen"]]
    bilder = laufe(stadt, monkeypatch, job, leute=stadt_figuren, nach_bild=zu)
    return [bilder[sorted(bilder)[k]]["mehr"] for k in (0, 3, 5, 8, 12)]


def test_kein_lidschlag_bis_1_2_s(monkeypatch, bau):
    grenze = lider(monkeypatch, bau, augen_auf=1.25)
    assert all(len(x) == 6 for x in grenze)
    assert max(v for x in grenze for v in x) < 0.06   # offen: hoechstens der schmale Lidrand von happy bzw. neutral


def test_ohne_feld_blinzelt_es_wie_bisher(monkeypatch, bau):
    assert max(v for x in lider(monkeypatch, bau) for v in x) > 0.1


def tuer(ziel, ab, **mehr):
    return {"art": "tuer", "wer": None, "ziel": ziel, "ab": ab, **mehr}


def an_der_tuer(*eintraege, **mehr):
    return {**szene(*eintraege), "set": "kitchen", "requisiten": ["door_open"], "kamera": "medium", **mehr}


def test_knall_ruetteln_riegel_in_dieser_folge():
    s = an_der_tuer(tuer("knall", 0.3, davor="kid"), tuer("ruetteln", 0.5, dauer=0.75), {"art": "riegel", "wer": None, "ziel": "zu", "ab": "five"},
                    {"art": "arm", "wer": "kid", "ziel": "zeigen", "auf": "door_open", "ab": 0.35},
                    {"art": "arm", "wer": "kid", "ziel": "runter", "ab": "five"})
    assert bew.fehler(s) == []
    out = dreid.loese_handlungen(s, WORTE, 0.0, 2.0)
    assert bew.fehler(out) == []
    assert [e["t0"] for e in out["bewegung"] if e["art"] in bew.TUER_ARTEN] == [0.3, 0.5, 1.2]
    norm = stadt.normalisiere(out)["bewegung"]
    assert norm[0]["davor"] == "kid" and norm[1]["dauer"] == 0.75


def test_ruetteln_mit_dauer_hoert_frueher_auf():
    import stadt_tueren
    lang, kurz = ([{"art": "tuer", "ziel": "ruetteln", "t0": 0.5, **m}] for m in ({}, {"dauer": 0.4}))
    ruhig = lambda liste, t: stadt_tueren.winkel(liste, False, t, 0.0)[:2] == (0.0, 0.0)
    assert not ruhig(lang, 1.2) and ruhig(kurz, 1.2) and not ruhig(kurz, 0.7)


@pytest.mark.parametrize("zusatz,meldung", [
    ({"davor": "teen"}, "davor braucht die einzige Figur"),
    ({"davor": "door"}, "davor braucht die einzige Figur"),
    ({"dauer": 0.5}, "dauer nur bei ziel ruetteln"),
])
def test_falsches_davor_oder_dauer_wird_gemeldet(zusatz, meldung):
    s = an_der_tuer(tuer("knall", 0.3, **zusatz))
    assert any(meldung in f for f in bew.fehler(s))
    with pytest.raises(ValueError, match="bewegung"):
        stadt.normalisiere({**s, "bewegung": [{**s["bewegung"][0], "t0": 0.3}]})


@pytest.mark.parametrize("mehr", [{"set": "square"}, {"kamera": "close"}, {"requisiten": []}])
def test_davor_nur_an_der_freien_tuer_in_der_kueche(mehr):
    assert any("davor nur im Set" in f for f in bew.fehler(an_der_tuer(tuer("knall", 0.3, davor="kid"), **mehr)))


@pytest.mark.parametrize("dauer", [0, 1.3, True, "1"])
def test_dauer_ausserhalb(dauer):
    assert any("dauer" in f for f in bew.fehler(an_der_tuer(tuer("ruetteln", 0.3, dauer=dauer))))


def kipp(ziel, ab):
    return {"art": "kippen", "wer": "robot", "ziel": ziel, "ab": ab}


def kipp_szene(*eintraege, **mehr):
    figs = [{"id": i, "ausdruck": "happy", "aktion": "idle", "platz": p} for i, p in (("bruno", "links"), ("robot", "rechts"))]
    return {**szene(*eintraege), "set": "square", "figuren": figs, "requisiten": [], "kamera": "medium", "stil": None, "bewegung": list(eintraege), **mehr}


def test_roboter_kippt_und_text_bleibt_am_schirm(monkeypatch):
    s = kipp_szene(kipp("schraeg", 0.3), {"art": "text", "wer": "robot", "text": "AB", "ab": 0.3}, {"art": "text", "wer": "robot", "text": "CD", "ab": 1.4},
                   kipp("um", "five"), {"art": "sprung", "wer": "bruno", "ab": 0.3})
    s.pop("stil")
    assert bew.fehler(s) == []
    s = dreid.loese_handlungen(s, WORTE, 0.0, 2.0)
    assert bew.kipp_winkel(s, 0.0) == 0 and bew.kipp_winkel(s, 1.0) == pytest.approx(bew.SCHRAEG)
    assert bew.kipp_winkel(s, 1.9) == pytest.approx(3.14159265 / 2)
    job = {"art": "stadt", "fps": 10, "aufloesung": [720, 1280], "samples": 4, "engine": "BLENDER_EEVEE_NEXT", "dauer": 2.0, "frames": 20,
           "rms": [0.0], "rms_hz": 60, "design": {}, "ausgabe": "x", "segs": [{"start": 0.0, "dauer": 2.0, "szene": s}]}
    bilder = laufe(stadt, monkeypatch, job)
    neig = [bilder[n]["orte"]["fig_robot"][1][1] for n in (0, 10, 19)]
    assert neig == pytest.approx([0.0, -bew.SCHRAEG, -3.14159265 / 2])
    assert len([n for n in bilder[19]["orte"] if n.startswith("schrift")]) == 1
    assert bilder[19]["orte"]["fig_bruno"][0][1] > bilder[0]["orte"]["fig_bruno"][0][1] + 1


def test_schritt_zur_seite():
    s = kipp_szene(kipp("um", "five"), {"art": "schritt", "wer": "bruno", "ab": "five"})
    s.pop("stil")
    assert bew.fehler(s) == []
    s = dreid.loese_handlungen(s, WORTE, 0.0, 2.0)
    t0 = s["bewegung"][1]["t0"]
    assert bew.schritt_versatz(s, "bruno", t0 - 0.1) == (0.0, 0.0) and bew.schritt_versatz(s, "robot", 2.0) == (0.0, 0.0)
    assert bew.schritt_versatz(s, "bruno", t0 + bew.SCHRITT_S) == pytest.approx((-bew.SCHRITT_KIPP, 0.0))
    tuerszene = an_der_tuer({**tuer("knall", 0.3), "davor": "kid"}, {"art": "schritt", "wer": "kid", "ab": "five"})
    assert not any("schritt" in f for f in bew.fehler(tuerszene))
    assert any("schritt: nur mit" in f for f in bew.fehler(szene({"art": "schritt", "wer": "kid", "ab": 0.3})))


@pytest.mark.parametrize("eintrag,mehr,meldung", [
    ({"art": "kippen", "wer": "bruno", "ziel": "um", "ab": 0.3}, {}, "nur die Figur robot"),
    (kipp("flach", 0.3), {}, "ziel muss schraeg, um"),
    (kipp("um", 0.3), {"kamera": "close"}, "kamera wide, medium"),
    (kipp("um", 0.3), {"figuren": []}, "steht nicht in der Szene"),
    ({"art": "sprung", "wer": "bruno", "ab": 0.3}, {}, "sprung: nur fuer die Figur neben"),
    ({"art": "wurf", "wer": "bruno", "ab": 0.3}, {}, "wurf: nur mit stil block"),
    ({"art": "wurf", "wer": "teen", "ab": 0.3}, {"stil": "block"}, "steht nicht in der Szene"),
])
def test_neue_art_falsch_gibt_klare_meldung(eintrag, mehr, meldung):
    assert any(meldung in f for f in bew.fehler(kipp_szene(eintrag, **mehr)))


def test_wurf_am_szenenende_wird_geklemmt():
    out = dreid.loese_handlungen(szene({"art": "wurf", "wer": "kid", "ab": 1.9}), WORTE, 0.0, 2.0)
    assert out["bewegung"][0]["t0"] == pytest.approx(2.0 - bew.WURF_S)


def test_wurf_fliegt_trifft_und_der_fleck_bleibt(monkeypatch, bau):
    s = dreid.loese_handlungen(szene({"art": "wurf", "wer": "kid", "ab": 0.3}), WORTE, 0.0, 2.0)
    job = {"art": "stadt", "fps": 20, "aufloesung": [720, 1280], "samples": 4, "engine": "BLENDER_EEVEE_NEXT", "dauer": 2.0, "frames": 40,
           "rms": [0.0], "rms_hz": 60, "design": {}, "ausgabe": "x", "segs": [{"start": 0.0, "dauer": 2.0, "szene": s}]}
    fleck = lambda: [not o.hide_render for o in bau.teile if o.farbe in stadt.block.TOMATE]
    bilder = laufe(stadt, monkeypatch, job, leute=stadt_figuren, nach_bild=fleck)
    assert ["wurf" in bilder[n]["orte"] for n in (0, 8, 12, 15, 39)] == [False, True, True, False, False]
    assert not any(bilder[12]["mehr"]) and bilder[13]["mehr"] and all(bilder[13]["mehr"]) and all(bilder[39]["mehr"])


def test_fleck_laesst_auge_und_mund_frei():
    x, _, z = stadt.block.FLECK_ORT
    auge_unten, auge_x = 0.6 - stadt.block.AUGE_H / 2, 0.265
    for dx, dz, b, h, farbe in stadt.block.FLECK:
        assert z + dz + h / 2 <= auge_unten and x + dx - b / 2 >= 0.17 and x + dx + b / 2 <= 0.6 and 0 <= farbe < len(stadt.block.TOMATE)
    assert {q[4] for q in stadt.block.FLECK} == {0, 1, 2}
