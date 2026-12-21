"""mg im Workbench-Zweig: Farben je Material (diffuse_color), Hintergrund ueber world.color; EEVEE/CYCLES-Zweig unberuehrt (ohne echtes bpy)."""
from types import SimpleNamespace as NS

from autopilot.dreid_blender import mg


def _knoten(kind, **eingaenge):
    return NS(bl_idname=kind, inputs={k: NS(default_value=v) for k, v in eingaenge.items()})


def _mat(*knoten):
    return NS(use_nodes=True, node_tree=NS(nodes=list(knoten)), diffuse_color=(0.8, 0.8, 0.8, 1.0), metallic=0.9, roughness=0.1)


def _szene():
    sh = NS()
    return NS(display=NS(shading=sh), view_settings=NS(exposure=0.0), world=None)


def test_workbench_look_setzt_farbe_und_hintergrund(monkeypatch):
    orange = mg.lin("#FF8A2B")
    emi = _mat(_knoten("ShaderNodeEmission", Color=orange, Strength=4.0))
    pbr = _mat(_knoten("ShaderNodeBsdfPrincipled", **{"Base Color": mg.lin("#FFFFFF")}))
    ohne = NS(use_nodes=False, node_tree=None, diffuse_color=(0.8, 0.8, 0.8, 1.0))
    welt = NS(color=(0, 0, 0))
    bpy = NS(data=NS(materials=[emi, pbr, ohne], worlds=NS(new=lambda n: welt)))
    monkeypatch.setattr(mg, "bpy", bpy)
    sc = _szene()
    mg.workbench_look(sc, {"akzent": "#FF8A2B"})
    sh = sc.display.shading
    assert sh.light == "STUDIO" and sh.color_type == "MATERIAL"
    assert emi.diffuse_color[0] > emi.diffuse_color[2] + 0.3          # orange bleibt orange
    assert pbr.diffuse_color[0] > 0.9 and pbr.diffuse_color[3] == 1.0   # Hook-Text weiss
    assert ohne.diffuse_color == (0.8, 0.8, 0.8, 1.0)                  # Material ohne Nodes: unberuehrt
    assert sc.world is welt and welt.color[0] > welt.color[2] > 0.0     # dunkler, akzentgetoenter Hintergrund
    assert max(welt.color) < 0.05


def test_basis_engine_zweige_unveraendert():
    """EEVEE-/CYCLES-Zweig von basis(): weiterhin dieselben Einstellungen (Quelltext-Pruefung, kein Workbench-Aufruf darin)."""
    import inspect
    q = inspect.getsource(mg.basis)
    assert "workbench_look" not in q and "sc.eevee.taa_render_samples = int(job[\"samples\"])" in q
    assert "cy.max_bounces = 3" in q and "BLENDER_EEVEE_NEXT" in q
