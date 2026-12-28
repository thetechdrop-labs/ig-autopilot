"""Handlungen der Serie stadt: Wort -> Zeit, Bewegungen, Schild, Halsband, Laternen, Kamera. Laeuft mit einer Attrappe statt Blender,
die den echten Szenen- und Figurencode ausfuehrt und je Bild alle sichtbaren Objekte festhaelt."""
import copy
import importlib.util
import json
import math
import sys
from pathlib import Path
from types import SimpleNamespace as N
from unittest.mock import MagicMock

import pytest

WURZEL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WURZEL / "autopilot" / "dreid_blender"))
import stadt  # noqa: E402
import stadt_figuren  # noqa: E402
import stadt_sets  # noqa: E402

from autopilot import dreid  # noqa: E402

from .stadt_attrappe import laufe  # noqa: E402

FPS = 30
TEMPO = {"max_s": 2.6, "erster_s": 1.4, "fahrt": 1.0, "ruhe": 1.8}


# ---------- Attrappe ----------
class Vek(list):
    """Ersatz fuer mathutils.Vector, veraenderbar wie Object.location."""
    x, y, z = (property(lambda s, i=i: s[i], lambda s, w, i=i: s.__setitem__(i, w)) for i in range(3))
    length = property(lambda s: math.sqrt(sum(a * a for a in s)))

    def __add__(self, b):
        return Vek(p + q for p, q in zip(self, b))

    def __sub__(self, b):
        return Vek(p - q for p, q in zip(self, b))

    def __truediv__(self, z):
        return Vek(p / z for p in self)

    def lerp(self, b, p):
        return Vek(q + (r - q) * p for q, r in zip(self, b))

    def to_track_quat(self, achse, _):
        return N(to_euler=lambda: Richtung(self))


class Richtung(tuple):
    """Drehung "Achse zeigt nach v" (to_track_quat)."""


class Ding:
    def __init__(self, name, daten):
        self.name, self.data, self.parent, self.hide_render, self.scale = name, daten, None, False, (1, 1, 1)
        self.location, self.rotation_euler = (0, 0, 0), (0, 0, 0)

    location = property(lambda s: s._ort, lambda s, w: setattr(s, "_ort", Vek(float(c) for c in w)))

    @property
    def bound_box(self):
        zeilen = self.data.body.split("\n")
        b, h = 0.602 * max(map(len, zeilen)), 0.73 + 0.95 * (len(zeilen) - 1)
        return [(-b / 2, -h / 2, 0), (b / 2, h / 2, 0)]


def matrix(o):
    """Weltmatrix (3x4) eines Objekts; Euler XYZ wie in Blender."""
    r = o.rotation_euler
    if isinstance(r, Richtung):
        n = math.sqrt(sum(c * c for c in r)) or 1.0
        c = [v / n for v in r]
        h = (1, 0, 0) if abs(c[0]) < 0.9 else (0, 1, 0)
        a = [h[1] * c[2] - h[2] * c[1], h[2] * c[0] - h[0] * c[2], h[0] * c[1] - h[1] * c[0]]
        n = math.sqrt(sum(v * v for v in a))
        a = [v / n for v in a]
        b = [c[1] * a[2] - c[2] * a[1], c[2] * a[0] - c[0] * a[2], c[0] * a[1] - c[1] * a[0]]
        dreh = [[a[i], b[i], c[i]] for i in range(3)]
    else:
        (cx, sx), (cy, sy), (cz, sz) = ((math.cos(w), math.sin(w)) for w in r)
        dreh = [[cz * cy, cz * sy * sx - sz * cx, cz * sy * cx + sz * sx], [sz * cy, sz * sy * sx + cz * cx, sz * sy * cx - cz * sx],
                [-sy, cy * sx, cy * cx]]
    m = [[dreh[i][k] * o.scale[k] for k in range(3)] + [o.location[i]] for i in range(3)]
    if o.parent is None:
        return m
    e = matrix(o.parent)
    return [[sum(e[i][j] * m[j][k] for j in range(3)) + (e[i][3] if k == 3 else 0.0) for k in range(4)] for i in range(3)]


def ort(o, p=(0, 0, 0)):
    return tuple(sum(z[k] * p[k] for k in range(3)) + z[3] for z in matrix(o))


class Sammlung:
    def __init__(self, name):
        self.name, self.hide_render, self.dinge = name, False, []
        self.objects, self.children = N(link=self.dinge.append), N(link=lambda c: None)


def buehne(job, setze, je_bild):
    """stadt.main() mit echten Sets und Figuren; ruft je_bild(nr, kamera, sammlungen) fuer jedes Bild von/bis/schritt."""
    kam, sammlungen, bpy, sc = {}, [], MagicMock(), MagicMock()
    bpy.app.handlers.frame_change_pre = []
    bpy.data.cameras.new = lambda name: N(dof=N())
    bpy.data.curves.new = lambda name, art: N(body="", materials=[])

    def neu(name, daten):
        o = Ding(name, daten)
        if name == "cam":
            kam["cam"] = o
        return o

    def neue_sammlung(name):
        sammlungen.append(Sammlung(name))
        return sammlungen[-1]
    bpy.data.objects.new, bpy.data.collections.new = neu, neue_sammlung
    sc.render.engine, sc.eevee.taa_render_samples = "BLENDER_EEVEE_NEXT", 12

    def rendere(job_):
        for nr in range(job_.get("von", 0), job_.get("bis", job_["frames"] - 1) + 1, job_.get("schritt", 1)):
            for h in bpy.app.handlers.frame_change_pre:
                h(N(frame_current=nr))
            je_bild(nr, kam["cam"], [c for c in sammlungen if not c.hide_render])
    for modul in (stadt, stadt_sets):
        setze(modul, "bpy", bpy)
        setze(modul, "Vector", Vek)
    setze(stadt_sets, "bmesh", MagicMock())
    setze(stadt_sets, "Matrix", MagicMock())
    setze(stadt_sets, "mat", lambda farbe, rau=0.85: farbe)
    setze(stadt_sets, "_mesh", lambda key, *a, **k: key)
    setze(stadt, "figur", N(stelle_engine_ein=None))
    setze(stadt, "mg", N(lade_job=lambda: job, basis=lambda j, glow: sc, Rms=stadt.mg.Rms, rendere=rendere))
    stadt.main()


def bilder(monkeypatch, job, **bereich):
    """{Bild: (Kamera, {Sammlung: Zustand aller sichtbaren Objekte})}"""
    out = {}

    def merke(nr, cam, da):
        out[nr] = ((tuple(cam.location), tuple(cam.rotation_euler), cam.data.lens, cam.data.shift_y),
                   {c.name: [(o.name, tuple(o.location), tuple(o.rotation_euler), tuple(o.scale)) for o in c.dinge if not o.hide_render] for c in da})
    buehne({**copy.deepcopy(job), **bereich}, lambda m, n, w: monkeypatch.setattr(m, n, w, raising=False), merke)
    return out


# ---------- Beispielfilm (eigene Saetze) ----------
def fig(fid="bruno", aktion="idle", platz="mitte"):
    return {"id": fid, "ausdruck": "sad", "aktion": aktion, "platz": platz}


def szene(*figuren, set="bedroom", kamera="medium", **kw):
    return {"set": set, "zeit": "nacht", "figuren": list(figuren), "requisiten": [], "kamera": kamera, "sprecher": None, **kw}


FILM = [
    ("the lamp hums tonight", szene(fig())),
    ("a sneeze shook her, down she went", szene(fig("mum"), fig("bruno", "look_left", "rechts"), set="kitchen", kamera="high", requisiten=["sofa"],
     handlungen=[{"art": "husten", "wort": "Sneeze", "wer": "mum"}, {"art": "sinken", "wort": "down", "wer": "mum"}])),
    ("some read Ada and some read Bob", szene(fig(), set="cellar", kamera="over_shoulder", requisiten=["collar", "lantern"],
     aufschrift={"collar": ["ADA", "ADA", "ADA", "BOB", "BOB"]})),
    ("loud chimes rolled over all of the roofs", szene(fig("mayor", "hold"), fig("teacher", platz="links"), set="square", kamera="wide", menge=True,
     requisiten=["bell", "lantern"], alle_laternen=True, handlungen=[{"art": "laeuten", "wort": "chimes"}])),
    ("with care he carved across Ada there", szene(fig(aktion="hold"), kamera="high", requisiten=["key", "collar"], aufschrift={"collar": {"oben": "ADA"}},
     handlungen=[{"art": "kratzen", "wort": "carved", "bis": "Ada", "wer": "bruno"}])),
    ("then added Bob below", szene(kamera="detail", requisiten=["collar"], aufschrift={"collar": {"oben": "ADA", "unten": "BOB"}},
     handlungen=[{"art": "schreiben", "wort": "added", "bis": "Bob"}])),
    ("he slid it down and looked again", szene(fig(), kamera="over_shoulder", requisiten=["mirror", "collar"],
     handlungen=[{"art": "anlegen", "wort": "slid", "bis": "down", "wer": "bruno"}])),
    ("so that was that", szene(fig(aktion="talk"), kamera="close", sprecher="bruno")),
]


def film(teile=FILM):
    segs, t = [], 0.0
    for satz, s in teile:
        w = [[wort, round(t + 0.32 * i, 3), round(t + 0.32 * i + 0.3, 3)] for i, wort in enumerate(satz.split())]
        d = round(0.32 * len(w) + 0.3, 3)
        segs.append({"start": t, "dauer": d, "woerter": w, "szene": dreid.loese_handlungen(s, w, t, round(t + d, 3))})
        t = round(t + d, 3)
    return {"fps": FPS, "dauer": t, "frames": int(t * FPS), "segs": segs, "rms": [0.4], "tempo": TEMPO}


def ohne_handlungen(teile=FILM):
    weg = ("handlungen", "alle_laternen", "aufschrift")
    return [(satz, {k: v for k, v in s.items() if k not in weg}) for satz, s in teile]


# ---------- Wort -> Zeit ----------
WORTE = [["Oh,", 1.0, 1.2], ["the", 1.2, 1.3], ["bell!", 1.3, 1.6], ["The", 1.7, 1.8], ["Bell", 1.8, 2.1], ["didn’t", 2.1, 2.4]]


def test_wort_wird_zeit_auch_beim_zweiten_vorkommen():
    def eine(**h):
        return dreid.loese_handlungen(szene(fig(), handlungen=[h]), WORTE, 1.0, 2.6)["handlungen"][0]
    assert eine(art="laeuten", wort="BELL") == {"art": "laeuten", "t0": 1.2, "t1": 2.6}
    assert eine(art="laeuten", wort="bell", n=2)["t0"] == 1.7
    assert eine(art="kratzen", wort="didn't", wer="bruno") == {"art": "kratzen", "t0": 2.0, "t1": 2.6, "wer": "bruno"}   # endet mit der Szene
    assert eine(art="schreiben", wort="the", bis="bell")["t1"] == 1.6
    assert eine(art="husten", wort="Oh", wer="bruno")["t0"] == 1.0   # nie vor der Szene


@pytest.mark.parametrize("h", [{"art": "laeuten", "wort": "gong"}, {"art": "laeuten", "wort": "bell", "n": 3}, {"art": "laeuten", "wort": "bell", "n": 0},
                               {"art": "laeuten"}, {"art": "husten", "wort": "bell", "wer": "mum"}, {"art": "sinken", "wort": "bell"},
                               {"art": "fliegen", "wort": "bell"}, {"art": "schreiben", "wort": "bell", "bis": "oh"}])
def test_fehler_vor_dem_rendern(h):
    with pytest.raises(dreid.DreidFehler):
        dreid.loese_handlungen(szene(fig(), handlungen=[h]), WORTE, 1.0, 2.6)


def test_szene_ohne_neue_felder_bleibt_dasselbe_objekt():
    s = szene(fig(), aufschrift={"collar": "ADA"}, requisiten=["collar"])
    assert dreid.loese_handlungen(s, WORTE, 1.0, 2.6) is s
    assert not {"handlungen", "halsbaender", "schild", "alle_laternen", "traegt"} & set(stadt.normalisiere(s))


def test_blender_verlangt_zeiten_und_bekannte_figur():
    for h in ({"art": "laeuten", "wort": "bell"}, {"art": "laeuten", "t0": 2.0, "t1": 1.0}, {"art": "husten", "t0": 1.0, "t1": 2.0, "wer": "mum"}):
        with pytest.raises(ValueError):
            stadt.normalisiere(szene(fig(), handlungen=[h]))


# ---------- Film ----------
def test_ohne_felder_kein_neues_teil_und_gleiche_kamera(monkeypatch):
    """Alte Szenen: Kamera, Figuren und Requisiten wie aus der bisherigen Attrappe, auch wenn andere Szenen Handlungen haben."""
    alt = bilder(monkeypatch, film(ohne_handlungen()), schritt=5)
    assert not any(n.startswith(("reihen", "schild_", "schluesselhand", "gestell", "band_", "laternen")) for _, da in alt.values() for n in da)
    neu = bilder(monkeypatch, film(), schritt=5)
    ende = film()["segs"][1]["start"] * FPS
    assert all(neu[nr] == alt[nr] for nr in alt if nr < ende)
    letzte = film()["segs"][-1]["start"] * FPS + 1
    assert all(neu[nr][0] == alt[nr][0] for nr in alt if nr > letzte)   # Kamera der unveraenderten Schlussszene


def test_einzelnes_bild_gleich_durchlauf(monkeypatch):
    job = film()
    alle = bilder(monkeypatch, job)
    for nr in range(3, job["frames"], 23):
        assert bilder(monkeypatch, job, von=nr, bis=nr)[nr] == alle[nr], nr


def test_halsband_bleibt_am_hals(monkeypatch):
    job = film()
    start = math.ceil(job["segs"][-1]["start"] * FPS)
    da = bilder(monkeypatch, job, von=start, bis=start)[start][1]
    ring = da["band_bruno"][0]
    assert ring[1] == (0, -0.01, pytest.approx(stadt_figuren.BAND_Z)) and ring[3] == (1.0, 1.0, 1.0)
    davor = bilder(monkeypatch, job, von=2, bis=2)[2][1]
    assert "band_bruno" not in davor


def test_laternen_nur_an_figuren_wenn_die_menge_aus_ist(monkeypatch):
    s = szene(fig("mayor"), fig("teacher", platz="links"), set="square", requisiten=["lantern"], alle_laternen=True)
    da = bilder(monkeypatch, film([("all is lit", s)]), bis=0)[0][1]
    assert sum(n.startswith("laternen") for n in da) == 2 and "req_lantern" not in da
    da = bilder(monkeypatch, film([("all is lit", {**s, "menge": True})]), bis=0)[0][1]
    gruppen = [o for n, o in da.items() if n.startswith("laternen")]
    assert len(gruppen) == 3 and max(map(len, gruppen)) > 5 * min(map(len, gruppen))


def test_schnitte_kurz_vor_dem_wort_und_nie_zu_lang():
    job = film()
    szenen, einst = stadt.regie(job)
    assert einst[0]["t0"] == 0.0 and einst[-1]["t1"] == job["dauer"]
    assert all(a["t1"] == b["t0"] for a, b in zip(einst, einst[1:])) and all(0.7 < e["t1"] - e["t0"] <= 3.1 for e in einst)
    ada, bob = (next(w[1] for w in job["segs"][2]["woerter"] if w[0] == n) for n in ("Ada", "Bob"))
    reihen = [e for e in einst if e["szene"] == 2]
    for t, seite in ((ada, -1), (bob, 1)):
        e = next(e for e in reihen if e["t0"] <= t < e["t1"])
        assert t - e["t0"] <= 1.0 and e["rahmen"]["ziel"][0] * seite > 0.5


def _im_bild(s, i, t, punkt):
    e = next(e for e in stadt.regie(film())[1] if e["szene"] == i and e["t0"] <= t < e["t1"])
    a = stadt.kamera_bild(e, s, None, None, t, True)
    cp = stadt.kamera_ort(a["ziel"], a["hoehe"], a["linse"], a["kam_h"], a["gier"])
    return stadt.bildpunkt(cp, a["ziel"], a["linse"], a["ziel_f"], punkt)


@pytest.mark.parametrize("i, art", [(4, "kratzen"), (5, "schreiben")])
def test_schluesselspitze_bleibt_in_der_bildmitte(i, art):
    s = stadt.regie(film())[0][i]
    h = stadt.handlung(s, art)
    for k in range(11):
        t = h["t0"] + (h["t1"] - h["t0"]) * k / 10
        x, y = _im_bild(s, i, t, stadt.schluessel_lage(s, t)[0])
        assert 0.15 < x < 0.85 and 0.35 < y < 0.7


# ---------- Bewegungen ----------
def test_kratzer_enden_an_der_spitze_und_wachsen_nur():
    vor = [0.0] * 5
    for k in range(101):
        x, z, anteile = stadt_sets.kratz_weg(k / 100)
        assert all(b >= a - 1e-9 for a, b in zip(vor, anteile))
        vor, j = anteile, min(4, sum(a >= 1 for a in anteile))
        (x0, z0), (x1, z1) = stadt_sets.kratz_punkt(j), stadt_sets.kratz_punkt(j + 1)
        assert (x, z) == (pytest.approx(x0 + (x1 - x0) * anteile[j]), pytest.approx(z0 + (z1 - z0) * anteile[j]))
    assert vor == [1.0] * 5


def test_buchstaben_entstehen_der_reihe_nach():
    zahl = [stadt_sets.schreib_weg(k / 50, 4)[2] for k in range(51)]
    assert zahl == sorted(zahl) and set(zahl) == {0, 1, 2, 3, 4} and zahl[-1] == 4


def test_drei_hustenstoesse_und_ruhe_davor_und_danach():
    werte = [stadt_figuren.husten(k / 200)[0] for k in range(201)]
    spitzen = [k for k in range(1, 200) if werte[k] > 0.99 and werte[k] > werte[k - 1] and werte[k] >= werte[k + 1]]
    assert len(spitzen) == 3 and werte[0] == werte[-1] == 0.0 and stadt_figuren.husten(1.0)[1] == 0.0


def test_glocke_schwingt_mindestens_zweimal_aus_und_haengt_vorher_still():
    assert stadt.glocke_winkel(-0.1) == 0.0
    w = [stadt.glocke_winkel(k / 100) for k in range(82)]
    weite = [abs(w[k]) for k in range(1, 81) if abs(w[k]) >= abs(w[k - 1]) and abs(w[k]) > abs(w[k + 1])]
    assert len(weite) >= 2 and min(weite) > 0.4


def test_pfote_trifft_das_ziel():
    for seite, ziel in ((1, (0.3, -1.1, 0.8)), (-1, (-0.7, -0.5, 1.95)), (-1, (0.0, -0.8, 1.0))):
        a = Ding("arm", None)
        a.location, a.rotation_euler = (seite * 0.36, -0.02, 0.96), (0.1, -0.05, 0)
        f = {"arme": [(a, seite)], "pfoten": [Ding("pfote", None)]}
        stadt_figuren._greife(f, seite, ziel, 1.0)
        assert ort(a, (seite * 0.11, -0.02, -0.43)) == pytest.approx(ziel, abs=0.01)


def test_mum_steht_vor_dem_sofa_und_sitzt_danach(monkeypatch):
    job = film()
    s = stadt.regie(job)[0][1]
    h = stadt.handlung(s, "sinken")
    vor, nach = (stadt.stellung(s, 1, t - s["t0"], True) for t in (h["t0"], h["t1"]))
    assert vor["lage"][0][1] < -0.8 and vor["hoch"][0] == 0.0 and nach["lage"][0][1] > -0.3
    assert vor["lage"][1] == nach["lage"][1]   # Bruno bleibt stehen


def test_sofa_steht_erst_heil_und_bricht_nach_der_landung():
    s = stadt.regie(film())[0][1]
    h = stadt.handlung(s, "sinken")
    landung = h["t0"] + 0.6 * (h["t1"] - h["t0"])
    assert [stadt.sofa_bruch(h, t) for t in (h["t0"] - 1, h["t0"], landung, landung + stadt.BRUCH_NACH)] == pytest.approx([0.0] * 4)
    assert stadt.sofa_bruch(h, landung + stadt.BRUCH_NACH + stadt.BRUCH_S) == pytest.approx(1.0)
    hoch = [stadt.stellung(s, 1, t - s["t0"], True)["hoch"][0] for t in (landung, landung + 1.0)]
    assert hoch[0] - hoch[1] == pytest.approx(stadt.SITZ_Z * (1 - stadt.SOFA_TIEF) + stadt.BRUCH_AB)   # die Figur sackt mit


def test_beim_bruch_sind_beide_figuren_im_bild():
    s = stadt.regie(film())[0][1]
    for dreh in (1, -1):
        d = {**s, "figuren": [{**f, "platz": {"links": "rechts", "rechts": "links"}.get(f["platz"], f["platz"])} if dreh < 0 else f for f in s["figuren"]]}
        a = stadt.handlung_schnitte(d, 1, True)[0][1]
        xs = [xy[0] for xy in stadt.stellung(d, 1, 0.0, True)["lage"]]
        halb = a["hoehe"] * 9 / 16 / 2
        assert all(abs(x - a["ziel"][0]) < halb - 0.3 for x in xs), (dreh, xs, a["ziel"], halb)


# ---------- Probe-Skripte ----------
def _skript(name):
    spec = importlib.util.spec_from_file_location(name, WURZEL / "probe" / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_oeffentlicher_auftrag_ohne_worte():
    job = film()
    for seg, (satz, s) in zip(job["segs"], FILM):
        seg.update(art="inhalt", sprech=satz)
        seg["szene"] = {**seg["szene"], "satz": satz, "vortrag": {"betont": ["Ada"]}}
    offen = _skript("bildton_job").oeffentlich({**job, "titel": "Geheim", "font": "x", "font_mono": "x"})
    text = json.dumps(offen)
    assert not any(satz in text for satz, _ in FILM) and "Geheim" not in text and "betont" not in text and "sneeze" not in text.lower()
    assert {w[0] for s in offen["segs"] for w in s["woerter"]} == {"w"}
    assert stadt.regie(offen)[1] == stadt.regie(job)[1]


def test_teile_decken_den_bereich_lueckenlos_ab():
    t = _skript("bildton_teil")
    for plan in ({"von": 942, "bis": 1555, "schritt": 6, "teile": 3}, {"von": 942, "bis": 1555, "schritt": 1, "teile": 17}):
        teile = [t.bilder(plan, k) for k in range(plan["teile"])]
        assert sum(teile, []) == list(range(942, 1556, plan["schritt"])) and max(map(len, teile)) - min(map(len, teile)) <= 1
    assert t.fehler_im_log("x\nTraceback (most recent call last):") and not t.fehler_im_log("Saved: f_0001.png")


def test_alte_attrappe_laeuft_weiter(monkeypatch):
    assert laufe(stadt, monkeypatch, film(ohne_handlungen()))


def test_grober_lauf_haelt_das_letzte_bild(tmp_path):
    s = _skript("bildton_schnitt")
    for nr in (6, 12):
        (tmp_path / f"f_{nr:04d}.jpg").write_bytes(b"")
    assert [int(p.stem[2:]) for p in s.bildliste(tmp_path, 15)] == [6] * 12 + [12] * 3
    assert _skript("bildton_job").bildbereich(31.38, 51.84, 30) == (942, 1555)
    assert s.ton_filter(30, 59, 30).startswith("atrim=start=1.000000:end=2.000000")


def test_menge_steht_nur_mit_laternen_im_bogen(monkeypatch):
    s = szene(fig("mayor"), set="square", menge=True)
    job = film([("all is lit", {**s, "alle_laternen": True}), ("then it is dark", s)])
    da = bilder(monkeypatch, job, schritt=20)
    alt = bilder(monkeypatch, film([("all is lit", s), ("then it is dark", s)]), schritt=20)
    letzte = max(da)
    assert da[letzte][1]["menge_square"] == alt[letzte][1]["menge_square"] and da[0][1]["menge_square"] != alt[0][1]["menge_square"]


def test_teile_lassen_ausgelassene_szenen_aus():
    spec = importlib.util.spec_from_file_location("bildton_teil", Path(__file__).resolve().parent.parent / "probe" / "bildton_teil.py")
    teil = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(teil)
    for schritt, teile in ((6, 3), (1, 17)):
        plan = {"von": 942, "bis": 1555, "schritt": schritt, "teile": teile, "ohne": [[1198, 1271]]}
        stuecke = [teil.bilder(plan, k) for k in range(teile)]
        assert [i for s in stuecke for i in s] == [i for i in range(942, 1556, schritt) if not 1198 <= i <= 1271]
        assert all(s and s[-1] - s[0] == (len(s) - 1) * schritt for s in stuecke)
        assert max(map(len, stuecke)) <= 2 * min(map(len, stuecke))


# ---------- Klatschen, Stuetzen, leerer Tisch, Blick ----------
def _geruest(name):
    """Koerper, Arme und Beine einer Figur wie in baue_figur, ohne den Rest."""
    w, dick = Ding("wurzel", None), stadt_figuren.STECKBRIEF[name].get("dick", 1.0)
    ko = Ding("koerper", None)
    ko.parent = w
    f = {"wurzel": w, "koerper": ko, "kopf": Ding("kopf", None), "p": stadt_figuren.STECKBRIEF[name], "arme": [], "pfoten": [], "beine": []}
    for sx in (-1, 1):
        for teile, o in (("arme", (sx * 0.36 * dick, -0.02, 0.96)), ("beine", (sx * 0.19 * dick, 0, 0.42))):
            d = Ding(teile, None)
            d.parent, d.location = ko, o
            f[teile].append((d, sx) if teile == "arme" else d)
        p = Ding("pfote", None)
        p.parent, p.location, p.scale = f["arme"][-1][0], (sx * 0.11, -0.02, -0.43), stadt_figuren.PFOTE
        f["pfoten"].append(p)
    return f


KLATSCHEN = szene(fig("teacher", platz="links"), fig("shopkeeper", platz="rechts"), set="square", menge=True, requisiten=["bell"], kamera="low",
                  handlungen=[{"art": "laeuten", "wort": "chimes"}, {"art": "klatschen", "wort": "cheer"}])


def test_jeder_klatscht_zweimal_in_einer_halben_sekunde_und_nicht_im_gleichen_takt():
    muster = set()
    for nr in range(12):
        offen = [stadt_figuren.klatsch_offen(k / FPS, nr) for k in range(18)]   # 0,57 s
        treffer = [k for k in range(1, 18) if offen[k] == 0.0 and offen[k - 1] > 0.0]
        assert len(treffer) >= 2 and max(offen[treffer[0]:treffer[1]]) > 0.8, nr
        muster.add(tuple(treffer))
    assert len(muster) >= 3


@pytest.mark.parametrize("name", [n for n in stadt.FIGUREN if n != "stranger"])
def test_pfoten_treffen_sich_sichtbar_vor_dem_koerper(name):
    """Jede Figur, jede Phase: vor Bauch und Schnauze, unter dem Kinn; Treffen in der Mitte, dazwischen weiter als der Bauch."""
    dick, r = stadt_figuren.STECKBRIEF[name].get("dick", 1.0), stadt_figuren.PFOTE[0] * stadt_figuren.KLATSCH_PFOTE
    weiten = []
    for k in range(5, 60):
        f = _geruest(name)
        stadt_figuren._handeln({**f, "augen": [], "mund": None}, {"klatschen": (k / 100, 0, 1.0, False)})
        f["koerper"].location = (0, 0, 0)
        links, rechts = (ort(p) for p in f["pfoten"])
        weiten.append(math.dist(links, rechts))
        assert links[1] < -0.34 * dick - 0.15 and 0.9 < links[2] < 1.06 and rechts[0] == pytest.approx(-links[0], abs=0.02)
        assert weiten[-1] > 2 * r - 0.03   # nie ineinander
    assert min(weiten) == pytest.approx(2 * r, abs=0.03) and max(weiten) / 2 > 0.4 * dick + r


def test_niemand_verdeckt_die_klatschenden_pfoten(monkeypatch):
    """Beide Erwachsenen und die drei Statisten vorn: alle Pfoten im Bild, kein Kopf davor."""
    job = film([("loud chimes and then we all cheer for the whole town", KLATSCHEN)])
    t0 = job["segs"][0]["szene"]["handlungen"][1]["t0"]
    pfoten, davor = [], []

    def je(nr, cam, da):
        cp = tuple(cam.location)
        for c in da:
            koepfe = [o for o in c.dinge if isinstance(o.data, tuple) and o.data[0] == "k" and o.scale[1] == 0.54]
            haende = [o for o in c.dinge if isinstance(o.data, tuple) and o.data[0] == "k" and o.parent in arme and not o.rotation_euler[1]]
            davor.extend((nr, id(k), matrix(k)) for k in koepfe)
            pfoten.extend((nr, id(h), ort(h), cp) for h in haende)
    arme = set()
    echt = stadt_figuren.baue_figur

    def bau(*a, **k):
        f = echt(*a, **k)
        arme.update(a_ for a_, _ in f["arme"])
        return f
    monkeypatch.setattr(stadt_figuren, "baue_figur", bau)
    buehne({**job, "von": math.ceil(t0 * FPS), "bis": math.ceil(t0 * FPS) + 17}, lambda *a: monkeypatch.setattr(*a, raising=False), je)
    geprueft = 0
    for nr, _, p, cp in pfoten:
        if p[1] > 0.0:   # hintere Reihe
            continue
        geprueft += 1
        ziel, _, linse, _, ziel_f, _ = stadt.AUSSCHNITT["klatschen"]
        x, y = stadt.bildpunkt(cp, ziel, linse, ziel_f, p)
        assert 0.03 < x < 0.97 and 0.34 < y < 0.95, (nr, p, x, y)
        for n2, _, m in davor:
            d = math.dist((m[0][3], m[1][3], m[2][3]), cp)
            if n2 != nr or d > math.dist(p, cp) - 0.2:
                continue
            anteil = d / math.dist(p, cp)
            punkt = [c + (q - c) * anteil for c, q in zip(cp, p)]
            r = math.sqrt(m[0][0] ** 2 + m[1][0] ** 2 + m[2][0] ** 2)
            assert math.dist(punkt, (m[0][3], m[1][3], m[2][3])) > 0.8 * r, (nr, p)
    assert geprueft == 18 * 10


def test_menge_klatscht_nur_ohne_wer_und_erst_ab_dem_wort(monkeypatch):
    satz = "loud chimes and then we all cheer for the whole town"
    ohne = {**KLATSCHEN, "handlungen": KLATSCHEN["handlungen"][:1] + [{**KLATSCHEN["handlungen"][1], "wer": "teacher"}]}
    t0 = film([(satz, KLATSCHEN)])["segs"][0]["szene"]["handlungen"][1]["t0"]
    alle, eine = (bilder(monkeypatch, film([(satz, s)])) for s in (KLATSCHEN, ohne))
    for nr in alle:
        assert (alle[nr][1]["menge_square"] == eine[nr][1]["menge_square"]) == (nr / FPS <= t0 - stadt_figuren.HEBEN), nr
        assert alle[nr][1]["fig_teacher"] == eine[nr][1]["fig_teacher"]


@pytest.mark.parametrize("zusatz", [{"alle_laternen": True, "requisiten": ["bell", "lantern"]}, {"figuren": []},
                                    {"figuren": [fig("stranger", "hold"), fig("teacher", "hold")]}])
def test_klatschen_ohne_absturz(monkeypatch, zusatz):
    assert bilder(monkeypatch, film([("loud chimes and then we all cheer for the town", {**KLATSCHEN, **zusatz})]), schritt=4)


def test_klatschen_ohne_pfoten_und_arme():
    f = _geruest("teacher")
    for weg in ({"pfoten": None}, {"arme": [], "pfoten": []}, {"laterne": True}):
        stadt_figuren._handeln({**f, "augen": [], "mund": None, **weg}, {"klatschen": (0.2, 1, 1.0, False)})


def _trag(a, b, c):
    return film([("three friends carry one of them all the way home", szene(
        fig(a, "walk"), fig(b, "walk", "links"), fig(c, "walk", "rechts"), set="house_front", kamera="tracking",
        handlungen=[{"art": "tragen", "wer": a, "wort": "carry"}]))])


def _punkte(o):
    """Oberflaechenpunkte einer Kugel."""
    w = [i * math.tau / 12 for i in range(12)]
    return [ort(o, (math.cos(a) * math.sin(b), math.sin(a) * math.sin(b), math.cos(b))) for a in w for b in w[:7]]


@pytest.mark.parametrize("namen", [("mayor", "pup_a", "pup_b"), ("mayor", "pup_b", "bruno"), ("bruno", "pup_a", "pup_b")])
def test_tragen_pfoten_an_der_stange_fuesse_am_boden_nichts_steckt_ineinander(monkeypatch, namen):
    job, figs = _trag(*namen), {}
    echt = stadt_figuren.baue_figur

    def bau(name, *a, **k):
        figs[name] = echt(name, *a, **k)
        return figs[name]
    monkeypatch.setattr(stadt_figuren, "baue_figur", bau)
    g, hub = stadt.GROESSE[namen[0]], []

    def je(nr, cam, da):
        kugeln = {c.name[4:]: [o for o in c.dinge if isinstance(o.data, tuple) and o.data[0] == "k"] for c in da if c.name.startswith("fig_")}
        wurzel = next(c for c in da if c.name == "trage").dinge[0]
        ab = matrix(wurzel)

        def auf(p):   # Welt -> Trage, Meter
            d = [a - z[3] for a, z in zip(p, ab)]
            return [sum(ab[i][j] * d[i] for i in range(3)) / g for j in range(3)]
        kopf = {n: [o for o in kugeln[n] if o.parent is figs[n]["kopf"]] for n in namen}
        for n in namen[1:]:
            for p in figs[n]["pfoten"]:
                _, y, z = auf(ort(p))
                assert math.hypot(y + g * stadt_sets.STANGE_Y, z) < 0.04, (nr, n)
            assert max(auf(p)[2] for o in kopf[n] for p in _punkte(o)) < -g * stadt_sets.STANGE_R, (nr, n)   # Kopf unter den Stangen
            assert -0.002 < min(p[2] for o in kugeln[n] if o.parent in figs[n]["beine"] for p in _punkte(o)) < 0.03
        rumpf = [o for o in kugeln[namen[0]] if o.parent is figs[namen[0]]["koerper"]]
        assert min(auf(p)[2] for o in rumpf for p in _punkte(o)) > 0.0, nr   # Rumpf auf dem Brett
        assert min(auf(p)[2] for o in kopf[namen[0]] for p in _punkte(o)) > -g * 0.03, nr
        nase = [a - b for a, b in zip(ort(figs[namen[0]]["kopf"], (0, -1, 0)), ort(figs[namen[0]]["kopf"]))]
        assert nase[1] < -0.6 * g and ort(figs[namen[0]]["kopf"], (0, 0, 1))[0] > ort(figs[namen[0]]["kopf"])[0]   # Gesicht zur Kamera, liegt
        hub.append(ort(figs[namen[2]]["kopf"])[2])
    buehne({**job, "schritt": 4}, lambda *a: monkeypatch.setattr(*a, raising=False), je)
    assert max(hub) - min(hub) > 0.08 * stadt.GROESSE[namen[2]]   # der Ruck


def test_tragen_und_klatschen_hinterlassen_nichts_in_der_naechsten_szene(monkeypatch):
    """Jeder Rechner rendert nur ein Stueck: das Bild danach darf nicht vom Bild davor abhaengen."""
    trag = szene(fig("mayor", "walk"), fig("pup_a", "walk", "links"), fig("pup_b", "walk", "rechts"), set="house_front", kamera="tracking",
                 handlungen=[{"art": "tragen", "wer": "mayor", "wort": "carry"}])
    ruhig = szene(fig("mayor"), fig("pup_b", platz="rechts"), set="house_front")
    job = film([("three friends carry one of them home", trag), ("then they all rest", ruhig), ("loud chimes and then we all cheer", KLATSCHEN),
                ("then it is quiet", {k: v for k, v in KLATSCHEN.items() if k != "handlungen"})])
    alle = bilder(monkeypatch, job, schritt=3)
    for nr in list(alle)[::5] + [max(alle)]:
        assert bilder(monkeypatch, job, von=nr, bis=nr)[nr] == alle[nr], nr


def test_trage_kommt_der_tuer_naeher_und_liegt_ab_dem_ersten_bild_drauf():
    s = stadt.regie(_trag("mayor", "pup_a", "pup_b"))[0][0]
    d = s["t1"] - s["t0"]
    wege = [stadt.stellung(s, 0, d * p, False)["lage"] for p in (0.0, 0.5, 1.0)]
    abst = [math.dist(w[0][:2], (-0.43, 2.9)) for w in wege]
    assert abst[0] > abst[1] > abst[2] and 0.2 < math.dist(wege[0][0][:2], wege[2][0][:2]) / d < 0.8
    assert stadt_figuren.trag_ruck(-1.0) == 0.0 and stadt_figuren.trag_ruck(0.17) > 0.9 and stadt_figuren.trag_ruck(1.0) == 0.0


@pytest.mark.parametrize("s", [szene(fig("mayor"), handlungen=[{"art": "tragen", "wort": "bell", "wer": "mayor"}]),
                               szene(fig("mayor"), fig(), fig("mum"), handlungen=[{"art": "tragen", "wort": "bell"}]),
                               szene(handlungen=[{"art": "klatschen", "wort": "bell"}]),
                               szene(fig(), handlungen=[{"art": "klatschen", "wort": "clap"}]),
                               szene(fig(), leerer_tisch=True)])
def test_neue_felder_falsch_benutzt_klarer_fehler(s):
    with pytest.raises(dreid.DreidFehler):
        dreid.loese_handlungen(s, WORTE, 1.0, 2.6)


def test_leerer_tisch_in_der_bildmitte_ab_szenenbeginn(monkeypatch):
    s = szene(set="school", kamera="wide")
    alt = bilder(monkeypatch, film([("one chair here stays empty", s)]), schritt=6)
    neu = bilder(monkeypatch, film([("one chair here stays empty", {**s, "leerer_tisch": True})]), schritt=6)
    assert all("klasse" in da and da["set_school"] == alt[nr][1]["set_school"] and "klasse" not in alt[nr][1] for nr, (_, da) in neu.items())
    a = stadt.AUSSCHNITT["tisch"]
    for e in stadt.regie(film([("one chair here stays empty while others read and draw and hum", {**s, "leerer_tisch": True})]))[1]:
        cp = stadt.kamera_ort(a[0], e["h"], a[2], a[3], a[5])
        for p in ((-0.46, 0, 0.62), (0.46, 0, 0.62), (0.12, stadt_sets.STUHL_Y + 0.14, 1.1)):   # Tisch und Stuhllehne
            x, y = stadt.bildpunkt(cp, a[0], a[2], a[4], p)
            assert 0.2 < x < 0.8 and 0.35 < y < 0.7


def test_schaut_blickt_die_ganze_szene_auf_die_figur():
    s = szene(fig("mayor", "talk", "rechts"), {**fig("bruno", "look_right", "links"), "schaut": "mayor"}, set="house_front", kamera="over_shoulder",
              sprecher="mayor")
    n = {**stadt.normalisiere(s), "t0": 0.0, "t1": 3.0}
    for lt in (0.0, 1.5, 2.9):
        (mx, my, _), (x, y, gier) = stadt.stellung(n, 9, lt, False)["lage"]
        d = math.dist((mx, my), (x, y))
        assert (math.sin(gier) * d, -math.cos(gier) * d) == pytest.approx((mx - x, my - y))
    with pytest.raises(ValueError):
        stadt.normalisiere(szene({**fig(), "schaut": "mum"}))


def test_szene_nach_den_neuen_feldern_behaelt_ihre_einstellungen():
    nach = ("they all went home after the long day was over", szene(fig(), fig("mum", platz="rechts"), set="school"))
    vor = szene(set="school", kamera="wide")
    a, b = (stadt.regie(film([("one chair here stays empty", s), nach]))[1] for s in (vor, {**vor, "leerer_tisch": True}))
    assert [e for e in a if e["szene"] == 1] == [e for e in b if e["szene"] == 1]
