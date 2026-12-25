"""config.stadt.optik (Stufe 1) ohne Blender: Schalter, Job, Tonwert, Lichter im nachgebauten bpy, Grundformen, Bildprobe."""
import importlib.util
import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from PIL import Image

from autopilot import dreid, reel

WURZEL = Path(__file__).resolve().parents[1]
from . import test_stadt_nebel as nb  # nachgebautes bpy
from .test_stadt_nebel import stadt, stadt_sets, szene
from .test_stadt_slot import folge

spec = importlib.util.spec_from_file_location("bildprobe", WURZEL / "probe" / "bildprobe.py")
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)

AN = {"tonwert": True, "licht": True, "nah": True}


def job(config):
    cfg = dreid.stadt_config(config)
    return dreid.job_aus("stadt", [{"szene": szene()}], 1.0, None, None, cfg, "x", "EEVEE")


@pytest.fixture(autouse=True)
def _ohne_ton(monkeypatch):
    monkeypatch.setattr(dreid, "rms_kurve", lambda w: [0.0])
    monkeypatch.setattr(stadt_sets, "OPTIK", {"rund": False, "glas": False})


# ---------- Schalter und Job ----------
@pytest.mark.parametrize("optik", [None, {}, "ja", {"tonwert": False, "licht": False, "nah": False},
                                   {"tonwert": "ja", "licht": 1, "nah": "ohne_linking", "nur_kante": True}])
def test_schalter_aus_job_unveraendert(optik):
    assert job({"stadt": {"optik": optik}}) == job({"stadt": {}}) and "optik" not in job({})


def test_nur_eingeschaltete_schalter_im_job():
    assert job({"stadt": {"optik": AN}})["optik"] == AN
    assert job({"stadt": {"optik": {"licht": "ohne_linking", "nah": False}}})["optik"] == {"licht": "ohne_linking"}


def test_config_datei_hat_alle_schalter_an():
    from autopilot.konfig import lade_config
    roh = lade_config(WURZEL / "config.yaml")["stadt"]
    assert roh["optik"] == {"tonwert": True, "licht": True, "nah": True}
    assert dreid.stadt_config({"stadt": roh})["optik"] == roh["optik"]


def test_alle_schalter_aus_ist_wie_ohne_optik():
    roh = {"optik": {"tonwert": False, "licht": False, "nah": False}}
    assert "optik" not in dreid.stadt_config({"stadt": roh})


# ---------- Tonwert ----------
def test_ohne_schalter_look_und_kurve_wie_bisher():
    for zeit in (*stadt.ZEITEN, None):
        assert reel.stadt_look(zeit, False) == (116, 0.6, 1.14)
    bild = Image.linear_gradient("L").resize((90, 160)).point(lambda v: v // 4)
    assert reel.stadt_tonwert(bild) == reel.stadt_tonwert(bild, *reel.stadt_look("nacht", False)[:2])


def test_nacht_bleibt_dunkler_unbekannt_ist_tag():
    bild = Image.new("L", (90, 160), 45)
    k = {z: reel.stadt_tonwert(bild, *reel.stadt_look(z, True)[:2])[45] for z in stadt.ZEITEN}
    assert 45 < k["nacht"] < k["abend"] < k["tag"]
    for zeit in ("frueh", None, 3):
        assert reel.stadt_look(zeit, True) == reel.stadt_look("tag", True) == (116, 0.6, 1.10)


@pytest.mark.parametrize("design, satt_outro", [(None, 1.14), ({"stadt_nach_zeit": True}, 1.08)])
def test_renderer_je_zeit_und_outro_wie_letzte_szene(monkeypatch, tmp_path, design, satt_outro):
    Image.new("RGB", (72, 128), (60, 40, 30)).save(tmp_path / "f_0000.png")
    segs = [{"art": "intro", "start": 0.0, "dauer": 1.0, "sprech": "", "woerter": [], "szene": szene()},
            {"art": "outro", "start": 1.0, "dauer": 1.0, "sprech": "", "woerter": [], "szene": None}]
    gesehen = []
    echt = reel.stadt_look
    monkeypatch.setattr(reel, "stadt_look", lambda *a: gesehen.append(echt(*a)) or gesehen[-1])
    r = reel.StadtRenderer(segs, 2.0, tmp_path, 1, {"serie": "town"}, design)
    r._szenenbild(1.5, 0)
    assert gesehen[-1][2] == satt_outro


# ---------- Licht ----------
def test_licht_werte():
    aus = stadt.licht_werte("nacht", {})
    assert (aus["gesicht"], aus["gesicht_schatten"], aus["aufheller"], aus["kante"], aus["laterne"]) == (30.0, False, 0.35, 0.0, 0.0)
    an = stadt.licht_werte("nacht", {"licht": True})
    assert (an["gesicht"], an["gesicht_schatten"], an["aufheller"], an["kante"], an["laterne"]) == (24.0, True, 0.2, 9.0, 28.0)
    frei = stadt.licht_werte("nacht", {"licht": "ohne_linking"})
    assert 0 < frei["kante"] < an["kante"]
    nur = stadt.licht_werte("nacht", {"licht": True, "nur_kante": True})
    assert nur == {**aus, "kante": 9.0}
    assert stadt.licht_werte("frueh", {"licht": True}) == stadt.licht_werte("tag", {"licht": True})
    for andere in ({"tonwert": True}, {"nah": True}):
        assert stadt.licht_werte("nacht", andere) == aus


def test_kante_ohne_empfaenger_aus():
    leer = szene(figuren=[], requisiten=[], menge=False)
    assert stadt.kante_an(2.4, leer) == 0.0 and stadt.kante_an(2.4, szene()) == 2.4


def bau(monkeypatch, szenen, optik=None, linking=True):
    """nb.lauf mit unterscheidbaren Lichtern, Sammlungen und Kamera; liefert je Bild die gestellten Werte."""
    lichter, sammlungen, bilder, stand = {}, {}, {}, {}
    echt = monkeypatch.setattr

    def licht(name, art):
        lichter[name] = MagicMock()
        return lichter[name]

    def sammlung(name):
        sammlungen[name] = MagicMock()
        sammlungen[name].objects.__iter__.return_value = iter([name])
        return sammlungen[name]

    def rendere(_job):
        for nr in range(len(szenen)):
            stand["sc"].frame_current = nr
            stand["bpy"].app.handlers.frame_change_pre[0](stand["sc"])
            bilder[nr] = {"gesicht": lichter["gesicht"].energy, "aufheller": lichter["aufheller"].energy,
                          "kante": lichter["kante"].energy if "kante" in lichter else None,
                          "laterne_aus": sammlungen["req_lantern"].hide_render if "req_lantern" in sammlungen else None,
                          "blende": stand["cam"].dof.aperture_fstop, "schaerfe": stand["cam"].dof.focus_distance}

    def kamera(*a):
        stand["cam"] = MagicMock()
        return stand["cam"]

    def setze(ziel, name, wert, **kw):   # die Attrappen aus nb.lauf beim Einsetzen ergaenzen
        if ziel is stadt and name == "bpy":
            wert.data.lights.new.side_effect = licht
            wert.data.collections.new.side_effect = sammlung
            wert.data.cameras.new.side_effect = kamera
            stand["bpy"] = wert
        elif ziel is stadt.mg and name == "rendere":
            wert = rendere
        elif ziel is stadt.mg and name == "basis":
            stand["sc"] = sc = wert()
            sc.render.engine, sc.use_nodes = "BLENDER_EEVEE_NEXT", False
        elif ziel is stadt.mg and name == "lade_job" and optik is not None:
            grund = wert()
            wert = lambda: {**grund, "optik": optik}
        echt(ziel, name, wert, **kw)

    with monkeypatch.context() as m:
        if not linking:
            m.setattr(stadt, "_kante_binden", lambda *a: False)
        echt = m.setattr
        monkeypatch_lauf = type("M", (), {"setattr": staticmethod(setze)})()
        bilder["nebelgruppen"] = len(nb.lauf(monkeypatch_lauf, szenen, [])[1].gruppen)
    return bilder, lichter, sammlungen


LATERNE = [szene(requisiten=["lantern"]), szene(), szene(figuren=[], requisiten=[])]


@pytest.mark.parametrize("optik", [None, {"tonwert": True}, {"nah": True}])
def test_ohne_lichtschalter_wie_bisher(monkeypatch, optik):
    bilder, lichter, sammlungen = bau(monkeypatch, LATERNE, optik)
    assert set(lichter) == {"sonne", "aufheller", "gesicht"} and lichter["gesicht"].use_shadow is False
    assert bilder[0]["gesicht"] == 30.0 and bilder[0]["aufheller"] == 0.35 and "kante_empfang" not in sammlungen


def test_licht_folgt_je_bild(monkeypatch):
    bilder, lichter, sammlungen = bau(monkeypatch, LATERNE, {"licht": True})
    assert [bilder[k]["kante"] for k in range(3)] == [9.0, 9.0, 0.0]
    assert [bilder[k]["laterne_aus"] for k in range(3)] == [False, True, True]
    assert 0.0 < lichter["laterne"].energy < 28.0 and lichter["laterne"].use_shadow is True and lichter["gesicht"].use_shadow is True
    assert sammlungen["req_lantern"].objects.link.call_count == 1
    gebunden = {c.args[0] for c in sammlungen["kante_empfang"].objects.link.call_args_list}
    assert gebunden == {"fig_bruno", "req_lantern"}   # weder Set noch Sockel
    assert bilder["nebelgruppen"] == 0


def test_nebel_und_licht_zugleich(monkeypatch):
    bilder = bau(monkeypatch, [szene(wetter="nebel", requisiten=["lantern"])], {"licht": True})[0]
    assert bilder["nebelgruppen"] == 1 and bilder[0]["kante"] == 9.0


@pytest.mark.parametrize("optik, linking", [({"licht": "ohne_linking"}, True), ({"licht": True}, False)])
def test_rueckfall_ohne_linking_schwaecher(monkeypatch, capsys, optik, linking):
    bilder, _, sammlungen = bau(monkeypatch, LATERNE, optik, linking)
    assert bilder[0]["kante"] == pytest.approx(9.0 * stadt.KANTE_FREI) and "kante_empfang" not in sammlungen
    assert ("Light Linking nicht verfuegbar" in capsys.readouterr().out) is not linking


def test_detail_nur_mit_nah_scharf(monkeypatch):
    s = [szene(figuren=[], requisiten=["cake"], kamera="detail"), szene(kamera="close")]
    alt = bau(monkeypatch, s)[0]
    neu = bau(monkeypatch, s, {"nah": True})[0]
    assert (alt[0]["blende"], neu[0]["blende"]) == (0.3, 1.2)
    assert neu[0]["schaerfe"] - alt[0]["schaerfe"] == pytest.approx(0.35)
    assert (neu[1]["blende"], neu[1]["schaerfe"]) == (alt[1]["blende"], alt[1]["schaerfe"])


# ---------- Grundformen ----------
@pytest.mark.parametrize("rund", [False, True])
def test_grundformen(monkeypatch, rund):
    bpy, bmesh = MagicMock(), MagicMock()
    monkeypatch.setattr(stadt_sets, "bpy", bpy)
    monkeypatch.setattr(stadt_sets, "bmesh", bmesh, raising=False)
    monkeypatch.setattr(stadt_sets, "mat", MagicMock())
    monkeypatch.setattr(stadt_sets, "_obj", lambda me, *a, **k: me)
    monkeypatch.setattr(stadt_sets, "_MESH", {})
    bpy.data.meshes.new.side_effect = lambda n: MagicMock()
    stadt_sets.OPTIK["rund"] = rund
    stadt_sets.kugel((0, 0, 0), (1, 1, 1), "#000000")
    assert bmesh.ops.create_uvsphere.call_args.kwargs["u_segments"] == (40 if rund else 24)
    stadt_sets.kugel((0, 0, 0), (1, 1, 1), "#111111", seg=8)
    assert bmesh.ops.create_uvsphere.call_args.kwargs["u_segments"] == (20 if rund else 8)
    me = stadt_sets.kegel((0, 0, 0), 1.0, 1.0, "#000000")
    assert bmesh.ops.create_cone.call_args.kwargs["segments"] == (32 if rund else 20)
    assert me.shade_smooth.called is rund and me.set_sharp_from_angle.called is rund
    assert stadt_sets.kegel((0, 0, 0), 1.0, 1.0, "#000000", seg=8).shade_smooth.called is False


# ---------- Bildprobe ----------
def test_probe_jobs_und_szenen():
    szenen = json.loads((WURZEL / "probe" / "szenen.json").read_text(encoding="utf-8"))
    assert [e["name"] for e in szenen] == ["a04_15", "b02_42", "b02_30", "a04_30", "a02_12", "e02_10"]
    assert all(e["szene"]["satz"] == "Placeholder." and "aufschrift" not in e["szene"] for e in szenen)
    jobs = probe.baue_jobs(szenen, "aus")
    assert "optik" not in jobs["ohne"] and jobs["mit"]["optik"] == AN and jobs["kante"]["optik"]["nur_kante"]
    assert jobs["kante"]["von"] == probe.bildnummer(len(szenen)) and jobs["kante"]["bis"] == jobs["ohne"]["bis"]


def test_probe_tonwert_und_linking_urteil():
    bild = Image.new("RGB", (90, 160), (40, 40, 60))
    hell = lambda im: im.convert("L").getpixel((0, 0))
    assert hell(probe.fertig(bild, "nacht", True)) < hell(probe.fertig(bild, "nacht", False))
    halb = bild.copy()
    halb.paste((200, 200, 200), (0, 0, 90, 80))
    assert probe.geaendert(bild, halb) == 0.5 and probe.geaendert(bild, bild) == 0.0
    assert probe.urteil(0.1, 0.5) == "Light Linking wirkt" and "NICHT" in probe.urteil(0.5, 0.5)
    assert "nicht beurteilbar" in probe.urteil(0.0, 0.0)


@pytest.mark.parametrize("an", [False, True])
def test_tonwert_schalter_wandert_mit_dem_plan(tmp_path, monkeypatch, an):
    """Vorrat: erzeuge_reel laeuft bis vor Blender, der Schalter steckt im design des Plans (stadt_vorrat bleibt unberuehrt)."""
    import numpy as np
    from autopilot import stadt_vorrat
    from autopilot.konfig import lade_config

    class Murmeln:
        def create(self, text, voice=None, speed=1.0, lang=None):
            t = np.arange(24000 * 2 * max(1, len(text.split()))) / 24000
            return (0.1 * np.sin(2 * np.pi * 170 * t)).astype(np.float32), 24000
    monkeypatch.setattr(reel, "lade_stimme", lambda root, config: reel.Stimme(Murmeln(), config["stimme"], "en-us"))
    cfg = lade_config(WURZEL / "config.yaml")
    cfg["stadt"] = {**cfg["stadt"], "optik": {"tonwert": an}}
    plan = stadt_vorrat.stimme_festlegen(folge(), cfg, {}, tmp_path, WURZEL)
    design = json.loads(json.dumps(plan["design"]))
    assert design.get("stadt_nach_zeit", False) is an
    Image.new("RGB", (72, 128)).save(tmp_path / "f_0000.png")
    assert reel.StadtRenderer(plan["segs"], plan["dauer"], tmp_path, 1, folge(), design).nach_zeit is an


def test_probe_bericht_aus_rohbildern(tmp_path, monkeypatch):
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    szenen = [{"name": "x", "szene": szene()}]
    nr = probe.bildnummer(1)
    for lauf in probe.LAEUFE:
        d = tmp_path / "roh" / lauf
        d.mkdir(parents=True)
        Image.new("RGB", (72, 128), (40, 40, 60)).save(d / f"f_{nr:04d}.png")
        (d / "zeiten.json").write_text(json.dumps({str(nr): 2.0 if lauf == "mit" else 1.6}), encoding="utf-8")
    probe.bericht(szenen, tmp_path)
    text = (tmp_path / "bilder" / "zeiten.md").read_text(encoding="utf-8")
    assert "| x | 1.6 | 2.0 | +25 % |" in text and "nicht beurteilbar" in text
    assert len(list((tmp_path / "bilder").glob("x_*.png"))) == len(list((tmp_path / "bilder" / "roh").glob("*.png"))) == 4


def test_laterne_ueberstrahlt_niemanden():
    assert stadt.glut_watt(28.0, (0.0, -0.8), []) == 28.0                         # ohne Figur voll
    nah = stadt.glut_watt(28.0, (0.0, -0.8, 0.0), [(0.0, 0.0, 1.0)])
    assert nah == pytest.approx(55 * 0.4 ** 2)                                    # direkt vor dem Bauch
    assert stadt.glut_watt(28.0, (0.0, -0.8), [(0.0, 0.0, 1.0), (3.0, 0.0, 1.0)]) == nah   # die naechste zaehlt
    assert nah < stadt.glut_watt(28.0, (0.6, -0.8), [(0.0, 0.0, 1.0)]) <= 28.0
    assert stadt.glut_watt(28.0, (2.0, 0.0), [(0.0, 0.0, 1.0)]) == 28.0
    assert stadt.glut_watt(28.0, (0.0, 0.0), [(0.0, 0.0, 1.0)]) > 0.0             # nie ganz aus
    assert stadt.glut_watt(0.0, (0.0, -0.8), [(0.0, 0.0, 1.0)]) == 0.0


def test_torte_leuchtet_nur_mit_licht(monkeypatch):
    szenen = [szene(requisiten=["cake"]), szene(requisiten=["lantern"])]
    _, lichter, _ = bau(monkeypatch, szenen, {"licht": True})
    assert 0.0 < lichter["kerzen"].energy <= stadt.LATERNE_W["nacht"] * 0.5 and 0.0 < lichter["laterne"].energy <= 28.0
    _, lichter, _ = bau(monkeypatch, szenen, {})
    assert "kerzen" not in lichter and "laterne" not in lichter
