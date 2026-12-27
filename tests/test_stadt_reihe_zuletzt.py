"""Szenenfelder `reihe` (alle in der vorderen Reihe) und `zuletzt` (eine Figur erst in der letzten Einstellung) ohne Blender."""
import json
from types import SimpleNamespace

import pytest

from .test_stadt_bildfehler import auftrag
from .test_stadt_nebel import stadt, szene
from .stadt_attrappe import Ding, laufe

from autopilot import dreid, reel, stadt_stimme, stadt_story  # noqa: E402

WELT = stadt_story.lade_welt()


def fig(fid, platz="mitte", aktion="idle"):
    return {"id": fid, "ausdruck": "neutral", "aktion": aktion, "platz": platz}


ZWEI = [fig("emma", "links"), fig("max", "rechts")]
DREI = [fig("mayor", "links"), fig("emma", "rechts"), fig("max", "hinten")]
VIER = [fig("bruno", "links"), fig("mum", "rechts"), fig("max", "hinten", "walk"), fig("teacher", "mitte")]
FUENF = VIER + [fig("emma", "links")]
HUSTEN = [{"art": "husten", "wer": "emma", "t0": 1.0, "t1": 2.0}]


def bild(figuren=DREI, **kw):
    return szene(**{"set": "square", "kamera": "wide", "figuren": figuren, **kw})


def lehnt_ab(s, feld):
    with pytest.raises(ValueError, match=feld):
        stadt.normalisiere(s)
    fehler = stadt_story._pruefe_szene(3, s, WELT)
    assert any(f.startswith(f"szene 3: {feld}") for f in fehler), fehler


def erlaubt(s, feld):
    out = stadt.normalisiere(s)
    assert out[feld] == s[feld]
    assert not [f for f in stadt_story._pruefe_szene(1, s, WELT) if f.startswith(f"szene 1: {feld}")]


# ---------- Feldpruefung ----------
@pytest.mark.parametrize("kw", [{"reihe": False}, {"reihe": 1}, {"reihe": "ja"}, {"reihe": None},
                                {"reihe": True, "figuren": ZWEI}, {"reihe": True, "figuren": FUENF},
                                {"reihe": True, "figuren": DREI + DREI[:1]}, {"reihe": True, "figuren": DREI[:2] + [fig("nobody")]},
                                {"reihe": True, "requisiten": ["mirror"]}, {"reihe": True, "requisiten": ["sofa"]},
                                {"reihe": True, "handlungen": HUSTEN}, {"reihe": True, "kamera": "detail"},
                                {"reihe": True, "kamera": "above"}])
def test_reihe_falsch(kw):
    lehnt_ab(bild(**kw), "reihe")


@pytest.mark.parametrize("figuren", [DREI, VIER])
def test_reihe_richtig(figuren):
    erlaubt(bild(figuren, reihe=True), "reihe")
    assert "reihe" not in stadt.normalisiere(bild(figuren))


def test_weit_ohne_requisit_nur_mit_reihe():
    lehnt_ab(bild(weit=True), "weit")
    lehnt_ab(bild(ZWEI, weit=True), "weit")
    erlaubt(bild(weit=True, reihe=True), "weit")
    erlaubt(bild(weit=True, reihe=True), "reihe")


def zuletzt_bild(figuren=ZWEI, z="max", **kw):
    return bild(figuren, **{"zuletzt": z, **kw})


@pytest.mark.parametrize("kw", [
    {"z": "nobody"}, {"z": "teacher"}, {"z": None}, {"z": True}, {"z": ["max"]},
    {"figuren": ZWEI[1:]}, {"figuren": []}, {"sprecher": "max"},
    {"weit": True, "requisiten": ["key"]}, {"reihe": True, "figuren": DREI}, {"requisiten": ["key"], "aufschrift": {"key": "7"}},
    {"handlungen": HUSTEN}, {"requisiten": ["mirror"]},
    {"kamera": "over_shoulder"}, {"kamera": "tracking"}, {"kamera": "detail"}, {"kamera": "above"},
    {"figuren": [fig("emma", aktion="turn_away"), fig("max")]}])
def test_zuletzt_falsch(kw):
    lehnt_ab(zuletzt_bild(**kw), "zuletzt")


@pytest.mark.parametrize("kamera", ["wide", "medium", "close", "low", "high"])
def test_zuletzt_richtig(kamera):
    erlaubt(zuletzt_bild(kamera=kamera, sprecher="emma"), "zuletzt")
    erlaubt(zuletzt_bild([fig("emma", aktion="turn_away"), fig("max"), fig("mum")], kamera=kamera), "zuletzt")
    assert "zuletzt" not in stadt.normalisiere(bild())


# ---------- reihe: Anordnung und Bild ----------
@pytest.mark.parametrize("figuren", [DREI, VIER, [fig("teacher"), fig("mayor"), fig("mum", "hinten", "walk"), fig("max", "hinten")]])
def test_reihe_alle_vorn_ohne_ueberlappung(figuren):
    plan = stadt.anordnung(stadt.normalisiere(bild(figuren, reihe=True)))
    assert [(p["d"], p["hoch"]) for p in plan] == [(0.0, 0.0)] * len(figuren)
    halb = [stadt.HALB[f["id"]] * stadt.GROESSE[f["id"]] for f in figuren]
    for a in range(len(plan)):
        for b in range(a):
            assert abs(plan[a]["u"] - plan[b]["u"]) >= halb[a] + halb[b]
    assert any(p["hoch"] > 0 for p in stadt.anordnung(stadt.normalisiere(bild(figuren))))   # ohne das Feld: Podest


def film(monkeypatch, szenen, sekunden=6.0, fps=10):
    """(Szenen, Einstellungen, Bilder) eines Laufs von main() mit der Attrappe."""
    job = auftrag(szenen, sekunden=sekunden)
    job["fps"], job["frames"] = fps, int(job["dauer"] * fps)
    with monkeypatch.context() as m:
        bilder = laufe(stadt, m, job)
    return (*stadt.regie(job), bilder)


@pytest.mark.parametrize("figuren", [DREI, VIER])
@pytest.mark.parametrize("kamera", ["wide", "medium"])
@pytest.mark.parametrize("ort", ["square", "kitchen"])
@pytest.mark.parametrize("weit", [False, True])
def test_reihe_koepfe_und_fuesse_im_bild(monkeypatch, figuren, kamera, ort, weit):
    s = bild(figuren, kamera=kamera, set=ort, reihe=True, **({"weit": True} if weit else {}))
    _, einst, bilder = film(monkeypatch, [s, s])
    geprueft = 0
    for nr, b in bilder.items():
        e = einst[stadt.index_bei(einst, nr / 10)]
        if weit:
            assert e["art"] == "basis" and e["fokus"] is None
        if e["fokus"] is not None:
            continue
        geprueft += 1
        ziel = [c + v for c, v in zip(b["kamera"], b["blick"])]
        for f in figuren:
            (x, y, hoch), g = b["orte"]["fig_" + f["id"]][0], stadt.GROESSE[f["id"]]
            for z in (0.0, stadt.OBEN[f["id"]] * g):
                px, py = stadt.bildpunkt(b["kamera"], ziel, b["linse"], b["ziel_f"], (x, y, hoch + z))
                assert 0.0 <= px <= 1.0 and 0.0 <= py <= 1.0, (nr, f["id"], z, px, py)
    assert geprueft


def test_reihe_mit_weit_faehrt_nicht_weg():
    """Weiter weg waere das Ende des Bodens zu sehen: gleiche Groesse, nur ein anderer Winkel."""
    s = bild(DREI, kamera="wide", reihe=True, weit=True)
    einst = stadt.regie(auftrag([s, s], sekunden=6.0))[1]
    teile = [e for e in einst if e["szene"] == 1]
    assert len(teile) > 1 and all(e["art"] == "basis" and 1.0 <= e["faktor"] <= 1.1 for e in teile)
    assert all(a["gier"] != b["gier"] for a, b in zip(teile, teile[1:]))


# ---------- zuletzt: Einstellungen und Sichtbarkeit ----------
BESETZUNG = [(ZWEI, "max", None), (ZWEI, "emma", "max"), (DREI, "max", "mayor"), (DREI, "emma", None),
             (VIER, "bruno", "mum"), (VIER, "max", None),
             ([fig("mum", aktion="turn_away"), fig("max", aktion="talk"), fig("bruno")], "max", None)]


@pytest.mark.parametrize("sekunden, mindestens", [(1.5, 1), (4.0, 2), (6.0, 3)])
@pytest.mark.parametrize("figuren, z, sprecher", BESETZUNG)
@pytest.mark.parametrize("kamera", ["wide", "medium", "close", "low", "high"])
def test_zuletzt_einstellungen(sekunden, mindestens, figuren, z, sprecher, kamera):
    s = zuletzt_bild(figuren, z, kamera=kamera, sprecher=sprecher)
    szenen, einst = stadt.regie(auftrag([s] * 7, sekunden=sekunden))
    anzahl = []
    for i in range(7):
        teile = [e for e in einst if e["szene"] == i]
        anzahl.append(len(teile))
        ende = teile[-1]
        assert ende["art"] == "basis" and ende["fokus"] is None and ende["gier"] == 0.0 and ende["faktor"] == 1.0
        arten = [e["art"] for e in teile[:-1]]
        assert arten == [("nah", "halb")[k % 2] for k in range(len(arten))][::-1]
        for e in teile:
            st = stadt.stellung(szenen[i], i, e["t0"] - szenen[i]["t0"], False)
            weg = stadt.ohne_podest(szenen[i], st, e)
            namen = [f["id"] for f in st["figs"]]
            if e is ende:
                assert weg == set()
                continue
            assert namen.index(z) in weg and e["fokus"] is not None and e["fokus"] not in weg
            assert namen[e["fokus"]] != z and st["figs"][e["fokus"]]["aktion"] != "turn_away"
    assert min(anzahl) == mindestens, anzahl


def test_zuletzt_ohne_tempo_bleibt_alles():
    s = stadt.normalisiere(zuletzt_bild())
    st = stadt.stellung(s, 0, 0.0, False)
    assert stadt.ohne_podest(s, st, None) == set()


def test_unsichtbare_figur_verdeckt_nichts():
    st = {"figs": [fig("emma"), fig("max")], "lage": [[0.0, 0.0, 0.0], [0.0, -1.0, 0.0]], "hoch": [0.0, 0.0]}
    a = stadt.figur_ausschnitt("nah", st, 0)
    assert stadt.stoerung(st, 0, a, 0.0) is None
    assert stadt.stoerung(st, 0, a, 0.0, "max") == 0.0


@pytest.mark.parametrize("figuren", [ZWEI, [fig("emma", "links"), fig("max", "rechts", "hold")], DREI])
def test_zuletzt_bild_fuer_bild(monkeypatch, figuren):
    haelt = any(f["aktion"] == "hold" for f in figuren)
    s = zuletzt_bild(figuren, "max", set="kitchen", kamera="medium", requisiten=["cup"] if haelt else [])
    _, einst, bilder = film(monkeypatch, [s, s])
    andere = {"fig_" + f["id"] for f in figuren if f["id"] != "max"}
    gesehen = set()
    for nr, b in bilder.items():
        e = einst[stadt.index_bei(einst, nr / 10)]
        nah = e["fokus"] is not None
        gesehen.add(nah)
        assert ("fig_max" in b["orte"]) is not nah, nr
        if nah:
            assert andere & set(b["orte"])
        else:
            assert andere <= set(b["orte"])
        if haelt:   # das Gehaltene geht mit seiner Figur
            assert ("req_cup" in b["orte"]) is not nah, nr
    assert gesehen == {True, False}


@pytest.mark.parametrize("unsichtbar", [None, "max"])
def test_halsband_und_handlaterne_gehen_mit_der_figur(monkeypatch, unsichtbar):
    monkeypatch.setattr(stadt, "figuren", SimpleNamespace(halsband_lage=lambda p: (0.0, 1.0)), raising=False)
    s = {"set": "square", "menge": False, "figuren": ZWEI, "alle_laternen": True, "traegt": {"emma": ("A", "B"), "max": ("C", "D")}}
    teile = {("laterne", f["id"]): (Ding(), Ding()) for f in ZWEI}
    teile.update({("band", fid, texte): (Ding(), Ding(), Ding()) for fid, texte in s["traegt"].items()})
    for t in teile.values():
        t[0].hide_render = True
    stadt._handlung_stellen(teile, s, 0, 0.0, 0.0, Ding(), Ding(), True, unsichtbar)
    assert {(k[0], k[1]): v[0].hide_render for k, v in teile.items()} == {(k[0], k[1]): k[1] == unsichtbar for k in teile}


# ---------- Weg bis in den Auftrag ----------
def test_stimme_bleibt_gueltig():
    ohne = {"serie": "town", "szenen": [{"satz": "a b"}]}
    for extra in ({"reihe": True}, {"zuletzt": "max"}):
        assert stadt_stimme.pruefsumme({"serie": "town", "szenen": [{"satz": "a b", **extra}]}) == stadt_stimme.pruefsumme(ohne)


def test_felder_kommen_bis_in_den_auftrag(monkeypatch, tmp_path):
    folge = {"serie": "town", "folge": 1, "titel": "t", "szenen": [{**bild(reihe=True), "satz": "a b"}, {**zuletzt_bild(), "satz": "a b"}]}
    monkeypatch.setattr(dreid, "rms_kurve", lambda wav: [])
    segs = [{**s, "start": 4.0 * k, "dauer": 4.0} for k, s in enumerate(reel.stadt_segmente(folge))]
    job = dreid.job_aus("stadt", segs, 8.0, tmp_path / "v.wav", {}, {"render_fps": 10, "aufloesung": [108, 192], "samples": 1},
                        tmp_path, "eevee", folge)
    a, b = stadt.szenen_liste(json.loads(json.dumps(job)))[:2]
    assert a["reihe"] is True and b["zuletzt"] == "max"


def test_bildton_auftrag_behaelt_die_felder():
    from probe import bildton_job
    assert {"reihe", "zuletzt"} <= set(bildton_job.SZENE_FELDER)
