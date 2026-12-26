"""Szenenfelder `viele` und `offen` ohne Blender: Feldpruefung, Weg bis in den Auftrag, Plaetze der vielen Stuecke, Handler je Bild."""
import json
import math
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from . import test_stadt_nebel as nb  # nachgebautes bpy, setzt den Pfad zu dreid_blender
from .test_stadt_nebel import stadt, stadt_sets, szene

from autopilot import dreid, reel, stadt_stimme, stadt_story  # noqa: E402

WELT = stadt_story.lade_welt()


def figur(fid, platz="mitte", aktion="idle"):
    return {"id": fid, "ausdruck": "neutral", "aktion": aktion, "platz": platz}


ZWEI = [figur("bruno", "links"), figur("mum", "rechts", "walk")]


def keller(**kw):
    return szene(**{"set": "cellar", "requisiten": [kw.get("viele", "lantern")], **kw})


def fertig(**kw):
    return {**stadt.normalisiere(keller(**kw)), "t0": 0.0, "t1": 4.0}


# ---------- Feld ----------
FALSCH = [
    ("viele", {"viele": "sofa", "requisiten": ["sofa"]}), ("viele", {"viele": ["letter"], "requisiten": ["letter"]}),
    ("viele", {"viele": None, "requisiten": ["letter"]}), ("viele", {"viele": "letter", "requisiten": ["key"]}),
    ("viele", {"viele": "lantern", "requisiten": []}), ("viele", {"viele": "lantern", "set": "square"}),
    ("viele", {"viele": "lantern", "set": "bedroom"}), ("viele", {"viele": "letter", "set": "street"}),
    ("offen", {"offen": "box", "requisiten": ["box"]}), ("offen", {"offen": "box", "requisiten": ["gift"]}),
    ("offen", {"offen": "gift", "requisiten": ["box"]}), ("offen", {"offen": True, "requisiten": ["gift"]}),
]


@pytest.mark.parametrize("feld,kw", FALSCH)
def test_falsches_feld_wird_abgelehnt(feld, kw):
    s = keller(**kw)
    with pytest.raises(ValueError, match=feld):
        stadt.normalisiere(s)
    fehler = stadt_story._pruefe_szene(3, s, WELT)
    assert any(f.startswith(f"szene 3: {feld}") for f in fehler), fehler


@pytest.mark.parametrize("kw", [{"viele": "lantern"}, {"viele": "lantern", "set": "kitchen"},
                                *({"viele": "letter", "set": n} for n in stadt_sets.INNEN),
                                {"offen": "gift", "requisiten": ["gift"]}, {"offen": "gift", "requisiten": ["gift"], "set": "square"}])
def test_richtiges_feld(kw):
    out = stadt.normalisiere(keller(**kw))
    assert all(out[k] == kw[k] for k in ("viele", "offen") if k in kw)
    assert not [f for f in stadt_story._pruefe_szene(1, keller(**kw), WELT) if "viele" in f or "offen" in f]


def test_ohne_felder_bleibt_die_szene_und_beide_seiten_sind_gleich():
    ohne = stadt.normalisiere(keller())
    assert not {"viele", "offen"} & set(ohne)
    mit = stadt.normalisiere(keller(viele="lantern"))
    assert {k: v for k, v in mit.items() if k != "viele"} == ohne
    assert stadt_story.VIELE_SETS == stadt.VIELE_SETS


def test_felder_bleiben_bis_in_den_blender_job_und_die_stimme_gleich(tmp_path, monkeypatch):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "probe"))
    import bildton_job
    monkeypatch.setattr(dreid, "rms_kurve", lambda wav: [0.0])
    folge = [keller(viele="lantern"), keller(offen="gift", requisiten=["gift"])]
    segs = reel.stadt_segmente({"szenen": folge})
    for k, s in enumerate(segs):
        s.update(start=float(k), dauer=1.0, woerter=[])
    job = dreid.job_aus("stadt", segs, 2.0, tmp_path / "v.wav", {}, {"render_fps": 30, "aufloesung": [720, 1280], "samples": 16},
                        tmp_path, "BLENDER_EEVEE_NEXT")
    for j in (job, bildton_job.oeffentlich(job)):
        sz = stadt.szenen_liste(json.loads(json.dumps(j)))
        assert [(s.get("viele"), s.get("offen")) for s in sz] == [("lantern", None), (None, "gift")]
    ohne = [{k: v for k, v in s.items() if k not in ("viele", "offen")} for s in folge]
    assert stadt_stimme.pruefsumme({"serie": "town", "szenen": folge}) == stadt_stimme.pruefsumme({"serie": "town", "szenen": ohne})


# ---------- Plaetze ----------
PLAETZE = [(setname, art, kam, figs)
           for art, setname in (("lantern", "cellar"), ("lantern", "kitchen"), *(("letter", n) for n in stadt_sets.INNEN))
           for kam, figs in (("medium", [figur("bruno")]), ("wide", ZWEI), ("high", ZWEI), ("detail", []))]


def im_bild(s, t):
    st = stadt.stellung(s, 0, t, True)
    basis = stadt.basis_bei(s, 0, None, t, True)
    a, ziel, cp, _ = stadt.kamera_stand(s, st, None, basis, [], t, True, tuple(basis["ziel"]))
    return (cp, ziel, a["linse"], a["ziel_f"]), st


@pytest.mark.parametrize("setname,art,kam,figs", PLAETZE)
def test_viele_stehen_frei_und_sind_zu_sehen(setname, art, kam, figs):
    s = fertig(set=setname, viele=art, kamera=kam, figuren=figs)
    orte = stadt.viele_orte(s, 0, True)
    assert orte == stadt.viele_orte(s, 0, True)
    assert 12 <= len(orte) <= (16 if art == "lantern" else 18)
    for x, y, z, _, g in orte:
        assert abs(x) < stadt.WAND_X and -3.0 < y < 3.5
        assert not any(x0 < x < x1 and y0 < y < y1 for x0, x1, y0, y1 in stadt.HINDERNISSE[setname])
        assert z == 0 or art == "lantern"
    for k in range(21):
        st = stadt.stellung(s, 0, 4.0 * k / 20, True)
        for f, (fx, fy, _) in zip(st["figs"], st["lage"]):
            assert all(math.hypot(x - fx, y - fy) > 0.35 * stadt.GROESSE[f["id"]] for x, y, *_ in orte)
    for t in (0.0, 2.0):
        cam, st = im_bild(s, t)
        mitten = [stadt.bildpunkt(*cam, (x, y, z + (0.3 * g if art == "lantern" else 0.0))) for x, y, z, _, g in orte]
        assert sum(0 < x < 1 and 0 < y < 1 for x, y in mitten) >= 12
        for _, _, _, gesicht in stadt.figur_flaechen(cam, st["figs"], st["lage"], st["hoch"]):
            assert not any(gesicht[0] < x < gesicht[2] and gesicht[1] < y < gesicht[3] for x, y in mitten)
        if not figs:   # Detail ohne Figuren: die Gruppe fuellt das Bild
            xs, ys = zip(*(p for p in mitten if 0 < p[0] < 1 and 0 < p[1] < 1))
            assert max(xs) - min(xs) > 0.45 and max(ys) - min(ys) > 0.45
    if art == "lantern":
        assert any(z for _, _, z, _, _ in orte) and any(not z for _, _, z, _, _ in orte)


def test_briefe_lassen_tuer_aufschrift_und_gesicht_frei():
    s = fertig(set="bedroom", viele="letter", requisiten=["door_closed", "letter"], aufschrift={"door_closed": "HOME"})
    x, y, sx = stadt.tuer_platz(s, 0, True)
    schild = [stadt.schild_ecken(stadt_sets.AUFSCHRIFT_ORT["door_closed"], "HOME", (x, y, 0.0))]
    orte = stadt.viele_orte(s, 0, True, schilder=schild)
    assert len(orte) >= 12
    strecken = stadt.tuer_strecken(x, y, sx, False)
    assert all(stadt._abstand((a, b), *strecken[0]) > 0.25 and b < y + 0.3 or abs(a - x) > 1.0 for a, b, *_ in orte)
    assert sum(math.hypot(a - x, b - y) < 2.0 for a, b, *_ in orte) >= 6   # vor allem an der Tuer
    for t in (0.0, 2.0):
        cam, st = im_bild(s, t)
        flaechen = [f[3] for f in stadt.figur_flaechen(cam, st["figs"], st["lage"], st["hoch"])] + [stadt.rechteck(cam, schild[0])]
        for a, b, _, dreh, g in orte:
            brief = stadt.rechteck(cam, stadt.quader(a, b, 0.0, 0.05, 0.26 * g, 0.18 * g, dreh))
            assert all(stadt.ueberdeckt(f, brief) <= 0.05 for f in flaechen)


def test_detail_ohne_figuren_mit_einstellungen_bleibt_nah():
    job = {"tempo": {}, "dauer": 8.0, "segs": [{"start": 0.0, "szene": keller(viele="lantern", kamera="detail", figuren=[])}]}
    szenen, einst = stadt.regie(job)
    assert einst and max(e["faktor"] for e in einst) <= 1.1
    assert len(stadt.viele_orte(szenen[0], 0, True, einst)) >= 12


# ---------- Handler mit nachgebautem bpy ----------
def film(monkeypatch, szenen, bilder):
    """main() mit nachgebautem bpy, Szene k gilt in Sekunde k. Je Bild: {Sammlung: (sichtbar, Ort)}."""
    sammlungen, lichter, stand, stand_ = {}, [], [], {}

    def sammlung(sc, name, ox=0.0):
        col = SimpleNamespace(hide_render=False, objects=MagicMock())
        w = SimpleNamespace(location=nb.V((ox, 0.0, 0.0)), rotation_euler=(0, 0, 0), scale=(1, 1, 1), parent=None)
        sammlungen[name] = (col, w)
        return col, w

    echt = monkeypatch.setattr

    def setze(ziel, name, wert, **kw):
        if ziel is stadt.mg and name == "rendere":
            def wert(job):
                for nr in bilder:
                    sc, bpy = stand_["sc"], stand_["bpy"]
                    sc.frame_current = nr
                    bpy.app.handlers.frame_change_pre[0](sc)
                    stand.append({n: (not c.hide_render, tuple(w.location)) for n, (c, w) in sammlungen.items()})
        elif ziel is stadt and name == "bpy":
            stand_["bpy"] = wert
            wert.data.lights.new.side_effect = lambda n, art: lichter.append((n, SimpleNamespace(energy=0.0))) or lichter[-1][1]
        elif ziel is stadt.mg and name == "basis":
            stand_["sc"] = wert()
        echt(ziel, name, wert, **kw)

    with monkeypatch.context() as m:
        echt = m.setattr
        m.setattr(stadt, "_sammlung", sammlung)
        for name in ("kleine_laterne", "req_letter", "req_gift_offen"):
            m.setattr(stadt_sets, name, MagicMock(), raising=False)
        nb.lauf(type("M", (), {"setattr": staticmethod(setze)})(), szenen, bilder)
    return stand, sammlungen, lichter


def sichtbar(z, anfang):
    return sum(an for n, (an, _) in z.items() if n.startswith(anfang))


@pytest.mark.parametrize("art", ["lantern", "letter"])
def test_viele_nur_in_der_szene_mit_feld(monkeypatch, art):
    szenen = [keller(viele=art), keller(requisiten=[art])]
    z, _, lichter = film(monkeypatch, szenen, [0, 1, 0])
    assert sichtbar(z[0], f"viele_{art}") >= 12 and not z[0][f"req_{art}"][0]   # die Gruppe ersetzt das Stueck
    assert sichtbar(z[1], "viele_") == 0 and z[1][f"req_{art}"][0]   # Folgeszene: wieder eins
    da = lambda stand: {n: v for n, v in stand.items() if v[0]}   # Verstecktes behaelt seinen alten Ort
    assert da(z[2]) == da(z[0])
    assert da(film(monkeypatch, szenen, [1])[0][0]) == da(z[1])
    assert sum(n == "viele" for n, _ in lichter) == (2 if art == "lantern" else 0)
    if art == "lantern":
        assert all(d.energy > 0 for n, d in lichter if n == "viele") and z[0]["viele_licht"][0]


def test_offene_kiste_nur_in_der_szene_mit_feld(monkeypatch):
    kiste = {"requisiten": ["gift"], "aufschrift": {"gift": "TEST"}}
    z, sammlungen, lichter = film(monkeypatch, [keller(offen="gift", **kiste), keller(**kiste)], [0, 1, 0])
    assert [(s["req_gift"][0], s["req_gift_offen"][0]) for s in z] == [(False, True), (True, False), (False, True)]
    assert all(s["schrift0"][0] for s in z)   # Aufschrift in beiden Zustaenden
    assert sammlungen["req_gift_offen"][1].parent is sammlungen["req_gift"][1]
    licht = [d for n, d in lichter if n == "kiste"]
    assert len(licht) == 1 and licht[0].energy > 0


def test_film_ohne_felder_bekommt_nichts_neues(monkeypatch):
    _, sammlungen, lichter = film(monkeypatch, [keller(requisiten=["gift", "letter"])], [0])
    assert not [n for n in sammlungen if n.startswith("viele") or "offen" in n]
    assert not [n for n, _ in lichter if n in ("viele", "kiste")]


def test_offene_kiste_und_bodenlaternen_leuchten_auch_am_tag(monkeypatch):
    gesehen = []
    monkeypatch.setattr(stadt_sets, "_mesh", lambda key, fuellen, farbe, *a, **k: gesehen.append(farbe))
    monkeypatch.setattr(stadt_sets, "_obj", lambda *a, **k: MagicMock())
    monkeypatch.setattr(stadt_sets, "bpy", MagicMock())
    monkeypatch.setattr(stadt_sets, "AKT", {"col": MagicMock(), "wurzel": None, "lichter": []})
    stadt_sets.req_gift_offen()
    assert "@leuchten" in gesehen
    assert all(glut >= 2 for _, glut in stadt_sets.ZEITFARBEN["@leuchten"]) and "@leuchten" not in stadt_sets.AUSSCHALTBAR
    gesehen.clear()
    stadt_sets.kleine_laterne(0, 0, 1.0, "@leuchten")
    assert "@leuchten" in gesehen and "@laterne" not in gesehen


def test_offene_kiste_passt_mit_deckel_ins_bild():
    cam = ((0.0, -5.0, 1.0), (0.0, 0.0, 0.5), 55, 0.66)
    rand = next(x / 100 for x in range(20, 100) if not stadt.requisit_im_bild(cam, "gift", (x / 100, 0.0, 0.0), 0.0))
    assert stadt.requisit_im_bild(cam, "gift", (rand - 0.05, 0.0, 0.0), 0.0)
    assert not stadt.requisit_im_bild(cam, "gift", (rand - 0.05, 0.0, 0.0), 0.0, mass=stadt.MASSE_OFFEN["gift"])


def test_offene_kiste_wird_nicht_gehalten(monkeypatch):
    halter = [figur("bruno", aktion="hold")]
    kiste = {"requisiten": ["gift", "lantern"], "figuren": halter, "set": "square"}
    z, _, _ = film(monkeypatch, [keller(offen="gift", **kiste), keller(**kiste)], [0, 1])
    assert z[0]["req_gift"][1][2] < 0.1 < z[1]["req_gift"][1][2]   # offen am Boden, zu in der Pfote


@pytest.mark.parametrize("zeit", stadt.ZEITEN)
def test_viele_in_der_ganzen_folge_mit_tuer_und_zwei_figuren(monkeypatch, zeit):
    s = keller(viele="lantern", requisiten=["lantern", "door_open"], kamera="wide", zeit=zeit,
               figuren=[figur("max", "rechts", "look_left"), figur("emma", "links")])
    z, _, lichter = film(monkeypatch, [s], [0])
    assert sichtbar(z[0], "viele_lantern") >= 12 and z[0]["req_door_open"][0]
    assert all(d.energy > 0 for n, d in lichter if n == "viele")
