"""Profilbilder (probe/profil.py) ohne Blender: Auftrag, optionale Felder, runder Ausschnitt, Ablauf mit nachgebautem bpy."""
import importlib.util
import json
import math
import sys
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import MagicMock

import pytest
from PIL import Image

WURZEL = Path(__file__).resolve().parents[1]


def lade(name):
    spec = importlib.util.spec_from_file_location(name, WURZEL / "probe" / f"{name}.py")
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


profil = lade("profil")
probe = lade("bildprobe")
BILDER = json.loads((WURZEL / "probe" / "profil.json").read_text(encoding="utf-8"))


def figur():
    teil = lambda: NS(scale=(1, 1, 1), location=NS(y=-0.5, z=0.87), rotation_euler=(0.1, 0.2, 0.3))
    mund = teil()
    mund.children = [NS(scale=(1, 1, 1), data=NS(vertices=[], update=lambda: None))]
    return {"kopf": teil(), "mund": ({}, mund), "augen": [(teil(), None, None, -1), (teil(), None, None, 1)],
            "brauen": [(teil(), -1), (teil(), 1)]}


def werte(f):
    augen = [a[0].scale for a in f["augen"]]
    brauen = [(b.location.y, b.location.z) for b, _ in f["brauen"]]
    return f["kopf"].rotation_euler, f["mund"][1].scale, augen, brauen


def test_auftrag_drei_quadratische_bilder_ohne_geschichte():
    job = profil.baue_job(BILDER[::-1], "aus")
    assert [b["name"] for b in job["profil"]][-1] == "profil_c" and sorted(b["name"] for b in job["profil"]) == ["profil_a", "profil_b", "profil_c"]
    assert job["aufloesung"][0] == job["aufloesung"][1] >= 1024 and profil.SAMPLES >= 64 and profil.SEG >= 40
    assert all(s["szene"]["satz"] == "Placeholder." and [f["id"] for f in s["szene"]["figuren"]] == ["bruno"] for s in job["segs"])
    a, b, c = BILDER
    assert 15 <= a["kopf"]["neigung"] <= 20 and a["kopf"]["gier"] and a["ausdruck"] == "happy" and a["zeit"] == "tag"
    assert b["zeit"] in ("abend", "nacht") and b["set"] == "street" and b["seitenlicht"] and job["optik"]["licht"]
    assert {k: v for k, v in c.items() if k not in ("name", "stoff")} == {k: v for k, v in a.items() if k != "name"}


def test_ohne_felder_bleibt_die_figur_wie_von_bewege():
    f, unberuehrt = figur(), figur()
    profil.posen(f, {"name": "x"})
    assert werte(f) == werte(unberuehrt)
    profil.posen(f, {k: v for k, v in BILDER[1].items() if k != "lachmund"})
    assert f["kopf"].rotation_euler == pytest.approx([math.radians(x) for x in (-3, -15, -14)])
    assert f["mund"][1].scale == tuple(BILDER[1]['mund']) and f["augen"][0][0].scale == (1.07,) * 3
    assert [b.location.z for b, _ in f["brauen"]] == pytest.approx([0.91, 0.96])


def test_lachmund_ohne_mundlinie_und_nur_einmal_verformt():
    linie, zunge = NS(hide_render=False), NS(scale=(0.7, 0.6, 0.4))
    ecke, unten = NS(co=NS(x=1.0, z=0.0)), NS(co=NS(x=0.0, z=-1.0))
    hoehle = NS(scale=(1, 1, 1), data=NS(vertices=[ecke, unten], update=lambda: None))
    fig = {"mund": ({1: [linie]}, NS(children=[zunge, hoehle], location=NS(y=-0.6, z=0.17)))}
    profil.lachmund(fig)
    profil.lachmund(fig)
    assert linie.hide_render and ecke.co.z == pytest.approx(0.4) and unten.co.z == -1.0
    assert fig["mund"][1].location.z == pytest.approx(0.205) and profil.lach_form(0.0, 1.0) < 0.1


def test_alle_punkte_im_runden_ausschnitt():
    punkte = [(200 + x, y, z) for x in (-0.9, 0.0, 0.8) for y in (-0.7, 0.3) for z in (1.2, 1.6, 2.15)]
    ort, _ = profil.kreis_rahmen(punkte)
    r = [math.hypot(x - ort[0], z - ort[2]) * profil.LINSE / 36 / (y - ort[1]) for x, y, z in punkte]
    assert max(r) == pytest.approx(profil.RAND / 2)


def test_feine_augen_nur_im_probelauf():
    sets, figuren, bmesh = MagicMock(), MagicMock(), MagicMock()
    profil.feiner(figuren, sets, bmesh)
    for seg, soll in ((8, 48), (10, 48), (64, 64)):
        figuren.kugel((0, 0, 0), (1, 1, 1), "#FFFFFF", seg=seg)
        assert sets.kugel.call_args.kwargs["seg"] == soll
    figuren.halbkugel((0, 0, 0), (1, 1, 1), "#A8642F")
    sets._mesh.call_args.args[1](MagicMock(verts=[]))
    assert bmesh.ops.create_uvsphere.call_args.kwargs["u_segments"] == profil.SEG


def test_fell_und_stoff_nur_auf_brunos_farben():
    lin = lambda h: tuple(int(h[i:i + 2], 16) / 255 for i in (1, 3, 5))
    mats = {h: MagicMock(diffuse_color=lin(h)) for h in ("#A8642F", "#E0303A", "#FFFFFF")}
    for h, m in mats.items():
        m.name = h
        m.node_tree.nodes.get.return_value.inputs = {"Normal": MagicMock(), "Sheen Weight": MagicMock(),
                                                     "Base Color": MagicMock(default_value=(0.4, 0.2, 0.1, 1.0))}
    teile = [NS(type="MESH", data=NS(materials=[m])) for m in (*mats.values(), mats["#A8642F"])] + [NS(type="EMPTY", data=None)]
    assert profil.fell_und_stoff(teile, lin) == 2 and not mats["#FFFFFF"].node_tree.nodes.new.called
    arten = [c.args[0] for c in mats["#A8642F"].node_tree.nodes.new.call_args_list]
    assert "ShaderNodeHueSaturation" in arten and len(arten) == 5   # Fell mit Farbschwankung, je Material einmal
    assert mats["#E0303A"].node_tree.nodes.new.call_count == 3


def test_ablauf_rendert_jedes_bild_einzeln(tmp_path):
    bpy, stadt, licht = MagicMock(), MagicMock(), MagicMock()
    stadt.lin = lambda h: (0.0, 0.0, 0.0, 1.0)
    stellen = MagicMock()
    bpy.app.handlers.frame_change_pre = [stellen]
    bpy.data.lights.new.return_value = licht
    bpy.data.collections.__getitem__.return_value.all_objects = []
    fig = figur()
    for g, *_ in fig["augen"]:
        g.matrix_world = NS(translation=(0.0, -0.4, 1.66))
    ecke = MagicMock()
    ecke.__matmul__ = lambda s, v: v
    fig["kopf"].children_recursive = [NS(type="MESH", hide_render=False, matrix_world=ecke, data=NS(vertices=[
        NS(co=(-0.9, 0.0, 1.2)), NS(co=(0.9, 0.0, 2.1))]))]
    sc = bpy.context.scene
    job = profil.baue_job(BILDER, tmp_path)
    profil.rendere(bpy, stadt, fig, job)
    assert stellen.call_count == bpy.ops.render.render.call_count == 3 and bpy.app.handlers.frame_change_pre == []
    assert sc.eevee.taa_render_samples == profil.SAMPLES and sc.render.filepath.endswith("profil_c")
    assert licht.energy == 60 and sc.camera.data.dof.focus_distance > 0


def test_endbilder_und_runder_ausschnitt(tmp_path):
    job = profil.baue_job(BILDER, tmp_path)
    Path(job["ausgabe"]).mkdir(parents=True)
    for b in job["profil"]:
        Image.new("RGB", (1080, 1080), (90, 120, 200)).save(Path(job["ausgabe"]) / f"{b['name']}.png")
    profil.bericht(job, tmp_path, probe.fertig)
    assert Image.open(tmp_path / "bilder" / "profil_a.png").size == (1080, 1080)
    klein = Image.open(tmp_path / "bilder" / "profil_b_kreis110.png")
    assert klein.size == (110, 110) and klein.getpixel((0, 0))[3] == 0 and klein.getpixel((55, 55))[3] == 255


def test_push_rendert_nur_die_profilbilder_in_einem_job():
    text = (WURZEL / ".github" / "workflows" / "stadt-bildprobe.yml").read_text(encoding="utf-8")
    assert text.count("probe/bildprobe.py --profil --blender") == 1 and text.count("probe/bildprobe.py --blender") == 0
    assert "matrix" not in text and text.count("runs-on:") == 1
