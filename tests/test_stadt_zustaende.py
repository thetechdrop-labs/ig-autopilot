"""Drei Zustaende im Feld `bewegung`: Telefon an/aus (klingel ziel), Foto umgedreht (text am photo), Mund zu (mimik mund)."""
from types import SimpleNamespace as N

import pytest

from .stadt_attrappe import Ding, laufe
from .test_stadt_bewegung import NACHHER, VORHER, WORTE, FPS, bilder, e, fig, szene
from .test_stadt_block import bau  # noqa: F401  (Fixture)
from .test_stadt_nebel import stadt, stadt_sets  # noqa: F401

from autopilot import dreid, stadt_story

WELT = stadt_story.lade_welt()


def pruefe(s):
    return stadt_story._pruefe_szene(1, s, WELT)


def telefon(*bew, **kw):
    return szene([], ["phone"], list(bew), kamera="detail", **kw)


def foto(*bew, **kw):
    return szene([], ["photo"], list(bew), kamera="detail", **kw)


def klingel(ziel, ab="three"):
    return e("klingel", "phone", ab, ziel=ziel)


def da(bild, praefix):
    return sorted(n for n in bild["orte"] if n.startswith(praefix))


def test_bildschirm_aus_ab_wort(monkeypatch, bau):
    b = bilder(monkeypatch, telefon(klingel("aus"), aufschrift={"phone": "7:30"}))
    assert da(b[VORHER], "bew_") == ["bew_klingel"] and da(b[VORHER], "schrift")
    assert da(b[NACHHER], "bew_") == ["bew_aus"] and not da(b[NACHHER], "schrift")   # Licht haengt an bew_klingel


def test_bildschirm_an_ohne_wackeln(monkeypatch, bau):
    b = bilder(monkeypatch, telefon(klingel("an")))
    assert da(b[VORHER], "bew_") == ["bew_aus"] and da(b[NACHHER], "bew_") == ["bew_klingel"]
    ruhig = bilder(monkeypatch, telefon())   # wie dasselbe Telefon ohne Eintrag
    assert all(b[k]["orte"]["req_phone"] == ruhig[k]["orte"]["req_phone"] for k in b)


def test_aus_ab_null_und_nachbarszene(monkeypatch, bau):
    zwei = [telefon(klingel("aus", None)), telefon()]
    segs = [{"start": 3.0 * k, "dauer": 3.0, "szene": dreid.loese_handlungen(s, WORTE, 0.0, 3.0)} for k, s in enumerate(zwei)]
    job = {"art": "stadt", "fps": FPS, "aufloesung": [720, 1280], "samples": 4, "engine": "BLENDER_EEVEE_NEXT", "dauer": 6.0,
           "frames": 6 * FPS, "rms": [0.0], "rms_hz": 60, "design": {}, "ausgabe": "x", "segs": segs}
    b = laufe(stadt, monkeypatch, job)
    assert all(da(b[k], "bew_") == ["bew_aus"] for k in range(0, 3 * FPS))
    assert all(da(b[k], "bew_") == [] for k in range(3 * FPS, 6 * FPS))


def test_klingel_ohne_ziel_wie_bisher(monkeypatch, bau):
    b = bilder(monkeypatch, telefon(e("klingel", "phone")))
    assert da(b[0], "bew_") == [] and da(b[NACHHER], "bew_") == ["bew_klingel"]
    assert len({b[k]["orte"]["req_phone"][1] for k in range(14, 30)}) > 3


@pytest.mark.parametrize("bew,teil", [
    ([klingel("an"), e("klingel", "phone", "five")], "mit und ohne ziel"),
    ([klingel("hell")], "ziel muss an oder aus"),
    ([klingel("aus"), e("text", "phone", "five", text="7:31")], "nicht zusammen mit text"),
])
def test_klingel_mischungen(bew, teil):
    assert any(teil in g for g in pruefe(telefon(*bew)))


def test_neue_formen_werden_angenommen():
    for s in (telefon(klingel("an"), klingel("aus", "five")), foto(e("text", "photo", None, text="")),
              foto(e("text", "photo", text="A" * 24), aufschrift={"photo": "A"}),
              szene([fig()], [], [e("mimik", "kid", ausdruck="scared", mund="zu")])):
        assert not [g for g in pruefe(s) if "bewegung" in g]
    assert any("0 bis 24" in g for g in pruefe(foto(e("text", "photo", text="A" * 25))))


def test_foto_leer_ab_dem_ersten_bild(monkeypatch, bau):
    b = bilder(monkeypatch, foto(e("text", "photo", None, text=""), aufschrift={"photo": "HOME"}))
    assert all(da(b[k], "bew_rueck") and not da(b[k], "schrift") for k in b)


def test_foto_gleicher_text_vorn_und_hinten(monkeypatch, bau):
    b = bilder(monkeypatch, foto(e("text", "photo", text="HOME"), aufschrift={"photo": "HOME"}))
    assert da(b[VORHER], "schrift") == ["schrift0"] and not da(b[VORHER], "bew_rueck")
    assert da(b[NACHHER], "schrift") == ["schrift1"] and da(b[NACHHER], "bew_rueck")
    assert all(len(da(b[k], "schrift")) == 1 for k in b)


@pytest.mark.parametrize("figs,req,kw", [([fig(aktion="hold")], ["photo"], {}), ([fig()], ["box", "photo"], {"auf": "box"})])
def test_foto_in_der_hand_und_auf_dem_karton(monkeypatch, bau, figs, req, kw):
    b = bilder(monkeypatch, szene(figs, req, [e("text", "photo", text="HOME")], **kw))
    assert not da(b[VORHER], "bew_rueck") and da(b[NACHHER], "bew_rueck") and da(b[NACHHER], "schrift")


def test_foto_detail_buchstaben_lesbar(monkeypatch, bau):
    b = bilder(monkeypatch, foto(e("text", "photo", text="HOME")))
    ohne = bilder(monkeypatch, foto(e("text", "photo", text="")))
    assert b[NACHHER]["kamera"] != ohne[NACHHER]["kamera"] or b[NACHHER]["linse"] != ohne[NACHHER]["linse"]


@pytest.mark.parametrize("mund,sprecher", [("zu", "kid"), ("auf", None)])
def test_mund_falsch(mund, sprecher):
    s = szene([fig()], [], [e("mimik", "kid", ausdruck="scared", mund=mund)], sprecher=sprecher)
    assert any("mimik: mund" in g for g in pruefe(s))


def aufrufe(monkeypatch, s):
    """Je Bild die Zusatzargumente von figuren.bewege."""
    gesehen = []
    leute = N(baue_figur=lambda n, w=None, farbe=None: {"name": n, "gr": stadt.GROESSE[n], "wurzel": Ding(), "lt": 0.0},
              bewege=lambda f, t, *a, **k: gesehen.append((t, k)), lidschlag=lambda *a: 0.0)
    s = dreid.loese_handlungen(s, WORTE, 0.0, 3.0)
    job = {"art": "stadt", "fps": FPS, "aufloesung": [720, 1280], "samples": 4, "engine": "BLENDER_EEVEE_NEXT", "dauer": 3.0,
           "frames": 3 * FPS, "rms": [0.0], "rms_hz": 60, "design": {}, "ausgabe": "x", "segs": [{"start": 0.0, "dauer": 3.0, "szene": s}]}
    laufe(stadt, monkeypatch, job, leute=leute)
    return gesehen


def test_mund_zu_ab_wort(monkeypatch):
    g = aufrufe(monkeypatch, szene([fig("max")], [], [e("mimik", "max", ausdruck="scared", mund="zu")], stil=None))
    assert "mund_zu" not in g[VORHER][1] and g[NACHHER][1]["mund_zu"] is True
    g = aufrufe(monkeypatch, szene([fig("max")], [], [e("mimik", "max", ausdruck="scared")], stil=None))
    assert not any("mund_zu" in k for _, k in g)


def test_mund_zu_blockfigur(bau):
    import stadt_figuren
    f = bau.baue("kid")
    stadt_figuren.bewege(f, 1.0, "scared", "idle", False, 0.0)
    assert f["mund"][1].scale[2] > 0.002
    stadt_figuren.bewege(f, 1.0, "scared", "idle", False, 0.0, mund_zu=True)
    assert f["mund"][1].scale[2] <= 0.002 and any(not o.hide_render for t in f["mund"][0].values() for o in t)
