"""Szenenfeld `wetter` (Nebel, milchige Fenster) ohne Blender: Feldpruefung, Stellwerte, Handler mit nachgebautem bpy."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from autopilot import dreid, reel, stadt_stimme, stadt_story

ORDNER = Path(__file__).resolve().parents[1] / "autopilot" / "dreid_blender"
sys.path.insert(0, str(ORDNER))
import stadt  # noqa: E402
import stadt_sets  # noqa: E402

WELT = stadt_story.lade_welt()


def szene(**kw):
    return {"satz": "The road is quiet.", "set": "house_front", "zeit": "nacht", "menge": False, "requisiten": [],
            "figuren": [{"id": "bruno", "ausdruck": "neutral", "aktion": "idle", "platz": "mitte"}],
            "kamera": "medium", "sprecher": None, **kw}


# ---------- Feld im Renderer ----------
def test_ohne_wetter_und_klar_bleibt_die_szene_wie_bisher(capsys):
    alt = stadt.normalisiere(szene())
    assert "wetter" not in alt and stadt.normalisiere(szene(wetter="klar")) == alt
    assert capsys.readouterr().out == ""


def test_unbekanntes_wetter_warnt_und_ist_klar(capsys):
    for roh in ("schnee", ["nebel"], 3):
        assert "wetter" not in stadt.normalisiere(szene(wetter=roh))
    assert "schnee" in capsys.readouterr().out


def test_fenster_nur_am_haus(capsys):
    assert stadt.normalisiere(szene(wetter="fenster"))["wetter"] == "fenster"
    assert "wetter" not in stadt.normalisiere(szene(wetter="fenster", set="bedroom"))
    assert "WARNUNG" in capsys.readouterr().out


# ---------- Feld im Drehbuch ----------
@pytest.mark.parametrize("kw", [{}, {"wetter": "klar"}, {"wetter": "nebel"}, {"wetter": "fenster"},
                                {"wetter": "nebel", "set": "bedroom"}])
def test_pruefe_szene_erlaubt(kw):
    assert not [f for f in stadt_story._pruefe_szene(1, szene(**kw), WELT) if "wetter" in f]


@pytest.mark.parametrize("kw", [{"wetter": "schnee"}, {"wetter": None}, {"wetter": ["nebel"]},
                                {"wetter": "fenster", "set": "bedroom"}])
def test_pruefe_szene_lehnt_ab(kw):
    assert [f for f in stadt_story._pruefe_szene(1, szene(**kw), WELT) if "wetter" in f]


def test_beide_seiten_kennen_dieselben_werte():
    assert stadt_story.WETTER == stadt.WETTER


def test_stimm_pruefsumme_haengt_nicht_am_wetter():
    ohne = {"serie": "town", "szenen": [szene(), szene()]}
    mit = {"serie": "town", "szenen": [szene(wetter="nebel"), szene(wetter="fenster")]}
    assert stadt_stimme.pruefsumme(ohne) == stadt_stimme.pruefsumme(mit)


def test_wetter_bleibt_vom_folgen_json_bis_in_den_blender_job(tmp_path, monkeypatch):
    monkeypatch.setattr(dreid, "rms_kurve", lambda wav: [0.0])
    segs = reel.stadt_segmente({"szenen": [szene(wetter="nebel"), szene(wetter="fenster")]})
    for k, s in enumerate(segs):
        s.update(start=float(k), dauer=1.0)
    job = dreid.job_aus("stadt", segs, 2.0, tmp_path / "v.wav", {}, {"render_fps": 30, "aufloesung": [720, 1280], "samples": 16},
                        tmp_path, "BLENDER_EEVEE_NEXT")
    assert [s.get("wetter") for s in stadt.szenen_liste(json.loads(json.dumps(job)))] == ["nebel", "fenster"]


def test_schema_bietet_wetter_an_und_neue_folge_laesst_klar_weg():
    assert '"wetter"' in Path(stadt_story.__file__).read_text(encoding="utf-8")
    plan = {"id": "t01", "serie": "town", "linie": "town", "folge": 1, "teil": 1, "teile": 1, "schluss": "resolved",
            "bogen": None, "bogen_teile": []}
    d = {"titel": "x", "caption": "y", "hashtags": [], "szenen": [szene(wetter=w) for w in ("klar", None, "", "nebel")]}
    sz = stadt_story._baue_folge(d, plan, [])["szenen"]
    assert [s.get("wetter", "-") for s in sz] == ["-", "-", "-", "nebel"]


# ---------- Stellwerte ----------
def test_nebel_beginnt_hinter_dem_vordergrund_und_ist_drinnen_duenner():
    for zeit in stadt.ZEITEN:
        aussen = stadt.nebel_werte({"wetter": "nebel", "zeit": zeit}, False, 4.0)
        innen = stadt.nebel_werte({"wetter": "nebel", "zeit": zeit}, True, 4.0)
        assert 4.0 < aussen["start"] < aussen["ende"] and aussen["dichte"] >= 0.85
        assert 0 < innen["dichte"] < 0.7 and innen["schleier"] < 0.1 and aussen["schleier"] < 0.1
        assert stadt.nebel_werte({"wetter": "nebel", "zeit": zeit}, False, 20.0)["start"] == aussen["start"] + 16.0


def test_ohne_nebel_ist_die_mischung_null():
    for s in ({"zeit": "tag"}, {"zeit": "nacht", "wetter": "fenster"}):
        w = stadt.nebel_werte(s, False, 9.0)
        assert w["dichte"] == 0 and w["schleier"] == 0


def test_nebel_punkte_tuer_hinter_figuren_zaehlt_nicht():
    figur, tuer, schluessel = (0.0, 0.0, 1.2), ("door_closed", (0.0, 2.9, 0.5)), ("key", (0.5, -0.8, 0.3))
    assert stadt.nebel_punkte([figur], [tuer, schluessel], None, (9, 9, 9)) == [figur, schluessel[1]]
    assert stadt.nebel_punkte([], [tuer], None, (9, 9, 9)) == [tuer[1]]
    assert stadt.nebel_punkte([figur], [schluessel], (1, 1, 1), (9, 9, 9)) == [(1, 1, 1)]
    assert stadt.nebel_punkte([], [], None, (9, 9, 9)) == [(9, 9, 9)]


# ---------- Handler mit nachgebautem bpy ----------
class Fach(dict):
    def __missing__(self, k):
        self[k] = SimpleNamespace(default_value=None, is_linked=False, links=[])
        return self[k]


class Knoten:
    def __init__(self, art):
        self.bl_idname, self.inputs, self.outputs, self.node_tree = art, Fach(), Fach(), None
        self.color_ramp, self.clamp = MagicMock(), False


class Knotenliste(list):
    def new(self, art):
        self.append(Knoten(art))
        return self[-1]

    def get(self, name):
        return next((k for k in self if k.bl_idname.endswith(name.replace(" ", ""))), None)


def baum():
    return SimpleNamespace(nodes=Knotenliste(), links=MagicMock(), interface=MagicMock())


def material():
    nt = baum()
    p, aus = nt.nodes.new("PrincipledBSDF"), nt.nodes.new("ShaderNodeOutputMaterial")
    ein = aus.inputs["Surface"]
    ein.is_linked, ein.links = True, [SimpleNamespace(from_socket=p.outputs["BSDF"])]
    return SimpleNamespace(use_nodes=True, node_tree=nt, diffuse_color=None)


class V(tuple):
    def __new__(cls, p):
        return super().__new__(cls, p)

    x, y, z = (property(lambda s, i=i: s[i]) for i in range(3))
    length = property(lambda s: sum(c * c for c in s) ** 0.5)

    def __sub__(self, o):
        return V([a - b for a, b in zip(self, o)])

    def to_track_quat(self, *a):
        return MagicMock()


def lauf(monkeypatch, szenen, bilder, engine="BLENDER_EEVEE_NEXT"):
    """main() mit nachgebautem bpy; liefert je Bild den gestellten Zustand. Szene k gilt in Sekunde k."""
    welt = SimpleNamespace(node_tree=baum())
    stoff, fenster, gruppen, zustand = material(), material(), [], {}
    bpy = MagicMock()
    bpy.data.worlds.new.return_value = welt
    bpy.data.materials = [stoff, fenster]
    bpy.data.node_groups.new.side_effect = lambda *a: gruppen.append(baum()) or gruppen[-1]
    bpy.data.objects.new.side_effect = lambda *a: MagicMock()
    bpy.app.handlers.frame_change_pre = []
    sc = MagicMock()
    sc.render.engine, sc.eevee.taa_render_samples, sc.use_nodes = engine, 16, False
    job = {"fps": 1, "dauer": float(len(szenen)), "engine": engine,
           "segs": [{"start": float(k), "szene": s} for k, s in enumerate(szenen)]}

    def rendere(_job):
        for bild in bilder:
            sc.frame_current = bild
            bpy.app.handlers.frame_change_pre[0](sc)
            nebel = None
            if gruppen:
                g = {k.bl_idname: k for k in gruppen[0].nodes}
                himmel = welt.node_tree.nodes[-1]
                nebel = (tuple(g["ShaderNodeMapRange"].inputs[i].default_value for i in (1, 2, 3, 4)),
                         g["ShaderNodeEmission"].inputs["Color"].default_value, himmel.inputs[0].default_value)
            zustand[bild] = (nebel, fenster.node_tree.nodes[0].inputs["Base Color"].default_value)

    def leer(pos, *a, **k):
        o = MagicMock()
        o.location.x = pos[0]
        return o

    monkeypatch.setattr(stadt, "bpy", bpy)
    monkeypatch.setattr(stadt_sets, "bpy", bpy)
    monkeypatch.setattr(stadt, "Vector", V, raising=False)
    monkeypatch.setattr(stadt, "figur", MagicMock(), raising=False)
    figuren = MagicMock()
    figuren.baue_figur.side_effect = lambda *a: {"wurzel": MagicMock(), "gr": 1.0}
    monkeypatch.setattr(stadt, "figuren", figuren, raising=False)
    monkeypatch.setattr(stadt.mg, "lade_job", lambda: job)
    monkeypatch.setattr(stadt.mg, "basis", lambda *a, **k: sc)
    monkeypatch.setattr(stadt.mg, "rendere", rendere)
    monkeypatch.setattr(stadt_sets, "SET_BAUER", {n: MagicMock() for n in stadt.SETS})
    monkeypatch.setattr(stadt_sets, "REQ_BAUER", {n: MagicMock() for n in stadt.REQUISITEN})
    for name in ("leer", "kasten", "tisch", "spiegelrahmen", "aufschrift"):
        monkeypatch.setattr(stadt_sets, name, leer if name == "leer" else MagicMock())
    monkeypatch.setattr(stadt_sets, "_ZMAT", {"@fenster": fenster})
    stadt.main()
    return zustand, SimpleNamespace(sc=sc, gruppen=gruppen, stoff=stoff)


FOLGE = [szene(wetter="nebel"), szene(), szene(wetter="fenster"), szene(wetter="nebel", zeit="tag", set="bedroom"),
         szene(zeit="tag", wetter="fenster"), szene(zeit="tag")]


def test_zustand_haengt_nur_an_der_aktuellen_szene(monkeypatch):
    bilder = list(range(len(FOLGE)))
    ganz, _ = lauf(monkeypatch, FOLGE, bilder)
    rueckwaerts, _ = lauf(monkeypatch, FOLGE, bilder[::-1])
    assert rueckwaerts == ganz
    for k in bilder:   # Einstieg mitten im Film (Naht zwischen zwei Rechnern)
        assert lauf(monkeypatch, FOLGE, [k])[0][k] == ganz[k]
    nebel = {k: ganz[k][0] for k in bilder}
    assert nebel[0][0][3] >= 0.85 and nebel[0][2] >= 0.85 and 0 < nebel[3][0][3] < 0.7
    for k in (1, 2, 4, 5):   # ohne Nebel: Mischfaktor ueberall 0
        assert nebel[k][0][2:] == (0.0, 0.0) and nebel[k][2] == 0.0
    fenster = [ganz[k][1] for k in bilder]
    assert fenster[2] == stadt.lin(stadt_sets.MILCHGLAS[2][0]) and fenster[4] == stadt.lin(stadt_sets.MILCHGLAS[0][0])
    for k, zeit in ((0, 2), (1, 2), (5, 0)):
        assert fenster[k] == stadt.lin(stadt_sets.ZEITFARBEN["@fenster"][zeit][0])


def test_nebelbeginn_folgt_der_kamera(monkeypatch):
    nah, _ = lauf(monkeypatch, [szene(wetter="nebel", kamera="close")], [0])
    weit, _ = lauf(monkeypatch, [szene(wetter="nebel", kamera="wide")], [0])
    assert min(nah[0][0][0][0], weit[0][0][0][0]) > 1 and nah[0][0][0][0] != weit[0][0][0][0]


def test_film_ohne_nebel_bekommt_keine_knoten(monkeypatch):
    zustand, x = lauf(monkeypatch, [szene(), szene(wetter="fenster")], [0, 1])
    assert not x.gruppen and len(x.stoff.node_tree.nodes) == 2 and x.sc.use_nodes is False
    assert [zustand[k][0] for k in (0, 1)] == [None, None]


def test_film_mit_nebel_haengt_die_gruppe_je_material_einmal_ein(monkeypatch):
    _, x = lauf(monkeypatch, FOLGE, [0, 1])
    assert len(x.gruppen) == 1 and x.sc.use_nodes is False
    assert [k.bl_idname for k in x.stoff.node_tree.nodes].count("ShaderNodeGroup") == 1


def test_workbench_ohne_nebel_mit_warnung(monkeypatch, capsys):
    zustand, x = lauf(monkeypatch, FOLGE, list(range(len(FOLGE))), engine="BLENDER_WORKBENCH")
    assert not x.gruppen and all(z[0] is None for z in zustand.values())
    assert "Workbench" in capsys.readouterr().out
