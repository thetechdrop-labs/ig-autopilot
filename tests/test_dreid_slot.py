"""3D-Slots (P3): Schalter DREID_AN, ein Versuch je Slot, Fehler rc 0 ohne Ersatzpost, figur über dreid_story, mg über R1,
Logfelder trend/remix/dreid/nische. Attrappen für Claude, Instagram, Render und Story: kein API-Aufruf, kein Blender."""
import copy
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest
import yaml

from autopilot import breitentest, dreid, erzeugen, instagram, reel, texte
import autopilot
from .test_testslot import Api, FakeIG, harness, jetzt_von, log_lesen   # noqa: F401  (harness ist eine Fixture)
from .test_vorproduktion import plan_setzen, pz

AUS_WERTE = [None, "", "nein", "Ja", "JA", "true", "1", "ja "]
FEHLER = ["Blender nicht startbar (blender)", "Blender rc 1: x", "Blender-Timeout nach 1200 s",
          "Hochrechnung 4000 s liegt ueber timeout_s 1200", "3 statt 45 PNG-Bilder"]
OHNE_WORT = {"WORT_AN": "nein"}


class Reel3D:
    """Ersatz für reel.erzeuge_reel: merkt Aufrufe; `fehler` (Text) wirft DreidFehler wie der Renderer."""
    def __init__(self, fehler=None):
        self.aufrufe, self.fehler = [], fehler

    def __call__(self, dreh, outdir, config, env, name="reel", kuerzen=None, dreid=None, **kw):
        self.aufrufe.append({"dreid": dreid, "dreh": copy.deepcopy(dreh), "name": name, "kuerzen": kuerzen, "tempo": kw.get("tempo"),
                             "tempo_wert": reel.TEMPOS.get(kw.get("tempo") or "normal")})
        if self.fehler:
            raise globals()["dreid_modul"].DreidFehler(self.fehler)
        out = Path(outdir)
        out.mkdir(parents=True, exist_ok=True)
        (out / "v.mp4").write_bytes(b"x")
        (out / "c.jpg").write_bytes(b"x")
        info = {"dauer": 20.0, "hintergrund": "x" if not dreid else "3d", "woerter": 40, "tempo_wert": self.aufrufe[-1]["tempo_wert"]}
        if dreid:
            info.update({"dreid": dreid, "render_s": 321.5, "render_engine": "CYCLES", "bilder": 300})
        return out / "v.mp4", out / "c.jpg", info


dreid_modul = dreid


def story_modul(monkeypatch, fehler=None):
    """Attrappe für autopilot.dreid_story (das Modul kann fehlen); merkt (root, seed, client)."""
    aufrufe = []

    def schreibe_story(root, seed, *, client=None):
        aufrufe.append((root, seed, client))
        if fehler:
            raise dreid.DreidFehler(fehler)
        d = texte.beispiel_drehbuch("B")
        d.update({"hook": f"Story hook {seed}", "thema_id": f"story_{seed}", "story": {"figur": "Fuchs"}, "nische": "Excel"})
        return d
    mod = type(sys)("autopilot.dreid_story")
    mod.schreibe_story = schreibe_story
    monkeypatch.setitem(sys.modules, "autopilot.dreid_story", mod)
    monkeypatch.setattr(autopilot, "dreid_story", mod, raising=False)
    return aufrufe


def ein_slot(h, tag, uhr, reels, env=None, **kw):
    return h.slot(tag=tag, uhr=uhr, reels=reels, env={"DREID_AN": "ja", **OHNE_WORT, **(env or {})}, **kw)


# ---------- DREID_AN aus: rc 0, ohne API-Aufruf ----------
@pytest.mark.parametrize("wert", AUS_WERTE, ids=repr)
@pytest.mark.parametrize("tag,uhr", [(5, "06:10"), (5, "18:10")])
def test_dreid_aus_rc0_ohne_api_aufruf(harness, monkeypatch, wert, tag, uhr):
    aufrufe = story_modul(monkeypatch)
    reels = Reel3D()
    r = harness.slot(tag=tag, uhr=uhr, reels=reels, env={"DREID_AN": wert, **OHNE_WORT})
    assert r.rc == 0 and r.api.n == 0 and r.ig.reels == [] and reels.aufrufe == [] and aufrufe == [] and r.log == []


def test_dreid_aus_laesst_die_2d_slots_unveraendert(harness):
    r = harness.slot(tag=1, uhr="08:10", reels=Reel3D(), env={"DREID_AN": None, **OHNE_WORT})
    assert r.rc == 0 and len(r.ig.veroeffentlicht) == 1 and r.log[0]["media_id"]
    assert "dreid" not in r.log[0] and "render_s" not in r.log[0] and "nische" not in r.log[0]


# ---------- mg: R1-Drehbuch, Logfelder ----------
def test_mg_nutzt_r1_drehbuch_und_loggt_3d_felder(harness, monkeypatch):
    aufrufe = story_modul(monkeypatch)
    reels = Reel3D()
    r = ein_slot(harness, 5, "06:10", reels)
    assert r.rc == 0 and len(r.ig.veroeffentlicht) == 1 and r.api.n >= 1 and aufrufe == []
    assert [a["dreid"] for a in reels.aufrufe] == ["mg"] and reels.aufrufe[0]["kuerzen"] is not None
    e = r.log[0]
    assert e["design"] == "3d_mg" and e["dreid"] == "mg" and e["render_s"] == 321.5 and e["render_engine"] == "CYCLES"
    assert e["trend"] is False and e["remix"] is False and "nische" in e and e["nische"] is None
    assert e["media_id"] and e["fehler"] is None and e["slot"] == "06:10" and e["quelle_drehbuch"] == "live"
    assert e["wort"] is None and e["thema"]


def test_figur_nutzt_story_tempo_mg_waehle_tempo(harness, monkeypatch):
    story_modul(monkeypatch)
    erwartet = erzeugen.waehle_tempo(harness.config if hasattr(harness, "config") else {}, 0, [])
    fig, mg = Reel3D(), Reel3D()
    r = ein_slot(harness, 5, "18:10", fig)
    assert fig.aufrufe[0]["tempo_wert"] == pytest.approx(1.0 / dreid.STORY_SPEED, abs=1e-3) and dreid.STORY_SPEED == 0.92
    assert fig.aufrufe[0]["tempo"] != erwartet and r.log[0]["tempo_wert"] == fig.aufrufe[0]["tempo_wert"]
    r = ein_slot(harness, 5, "06:10", mg)
    assert mg.aufrufe[0]["tempo"] == erwartet and mg.aufrufe[0]["tempo_wert"] == reel.TEMPOS[erwartet]
    assert r.log[-1]["tempo_wert"] == reel.TEMPOS[erwartet]


# ---------- figur: schreibe_story ----------
def test_figur_nutzt_schreibe_story_mit_stabilem_seed(harness, monkeypatch):
    aufrufe = story_modul(monkeypatch)
    reels = Reel3D()
    r = ein_slot(harness, 5, "18:10", reels)
    assert r.rc == 0 and len(r.ig.veroeffentlicht) == 1 and r.api.n == 0   # kein R1-Aufruf
    seed = erzeugen.dreid_seed({"tag": 5, "slot": "18:10"})
    assert len(aufrufe) == 1 and aufrufe[0][1] == seed and aufrufe[0][0] == harness.root
    assert seed != erzeugen.dreid_seed({"tag": 5, "slot": "06:10"}) and seed == erzeugen.dreid_seed({"slot": "18:10", "tag": 5})
    assert [a["dreid"] for a in reels.aufrufe] == ["figur"] and reels.aufrufe[0]["kuerzen"] is None
    assert reels.aufrufe[0]["dreh"]["story"] == {"figur": "Fuchs"}
    e = r.log[0]
    assert e["design"] == "3d_figur" and e["dreid"] == "figur" and e["nische"] == "Excel" and e["thema"] == f"story_{seed}"
    assert e["hook"] == f"Story hook {seed}" and e["render_engine"] == "CYCLES" and e["trend"] is False and e["remix"] is False


def test_figur_story_fehler_rc0_kein_post_kein_ersatzpost(harness, monkeypatch):
    story_modul(monkeypatch, fehler="Story ungueltig")
    reels = Reel3D()
    r = ein_slot(harness, 5, "18:10", reels)
    assert r.rc == 0 and r.ig.reels == [] and r.ig.veroeffentlicht == [] and reels.aufrufe == [] and r.api.n == 0
    assert len(r.log) == 1 and "DreidFehler" in r.log[0]["fehler"] and r.log[0]["dreid"] == "figur" and not r.log[0]["media_id"]


# ---------- Renderfehler: rc 0, kein Post, kein zweiter Versuch ----------
@pytest.mark.parametrize("fehler", FEHLER)
@pytest.mark.parametrize("tag,uhr", [(5, "06:10"), (5, "18:10")])
def test_renderfehler_rc0_kein_post_und_zweiter_dispatch_ohne_versuch(harness, monkeypatch, fehler, tag, uhr):
    story_modul(monkeypatch)
    reels = Reel3D(fehler)
    r = ein_slot(harness, tag, uhr, reels)
    assert r.rc == 0 and r.ig.reels == [] and r.ig.veroeffentlicht == [] and len(reels.aufrufe) == 1
    assert len(r.log) == 1 and fehler[:15] in r.log[0]["fehler"] and r.log[0]["dreid"] and not r.log[0]["media_id"]
    n_api = r.api.n
    r2 = ein_slot(harness, tag, uhr, reels, min_spaeter=6)   # zweiter Dispatch desselben Slots
    assert r2.rc == 0 and len(reels.aufrufe) == 1 and r2.api.n == 0 and r2.ig.reels == [] and len(r2.log) == 1
    assert n_api >= 0


def test_fehler_im_3d_slot_sperrt_2d_zusatz_slots_nicht(harness, monkeypatch):
    story_modul(monkeypatch)
    for tag, uhr in [(5, "06:10"), (5, "18:10")]:
        ein_slot(harness, tag, uhr, Reel3D("Blender rc 1"))
    r = harness.slot(tag=5, uhr="13:10", reels=Reel3D(), env=OHNE_WORT)   # normaler Zusatz-Slot postet weiter
    assert r.rc == 0 and len(r.ig.veroeffentlicht) == 1


# ---------- PublishUnklar: kein Doppelpost ----------
class UnklarIG(FakeIG):
    def publish(self, cid):
        raise instagram.PublishUnklar("Ausgang unklar")


def test_publish_unklar_im_3d_slot_kein_doppelpost(harness, monkeypatch):
    story_modul(monkeypatch)
    reels = Reel3D()
    r = ein_slot(harness, 5, "06:10", reels, client=UnklarIG())
    assert r.rc == 1 and r.log[0]["unklar"] is True and r.log[0]["dreid"] == "mg" and not r.log[0]["media_id"]
    r2 = ein_slot(harness, 5, "06:10", reels, min_spaeter=6)
    assert r2.rc == 0 and len(reels.aufrufe) == 1 and r2.ig.reels == [] and r2.api.n == 0


# ---------- nach dem 31.12. ----------
def test_3d_slot_nach_31_12_kein_post(harness, monkeypatch):
    story_modul(monkeypatch)
    cfg_pfad = harness.root / "config.yaml"
    cfg = yaml.safe_load(cfg_pfad.read_text(encoding="utf-8"))
    cfg["breitentest"].update({"von": "2026-12-28", "bis": "2027-01-10"})   # Tag 5 = 1.1.2027: Plan und Test wären aktiv
    cfg_pfad.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    jetzt = datetime(2027, 1, 1, 6, 12, tzinfo=timezone.utc)
    assert breitentest.testtag(cfg, "2027-01-01") == 5
    reels = Reel3D()
    r = ein_slot(harness, 5, "06:10", reels, jetzt=jetzt)
    assert r.rc == 0 and r.ig.reels == [] and reels.aufrufe == [] and r.api.n == 0 and r.log == []
    assert erzeugen.DREID_ENDE == "2026-12-31"


# ---------- Zeile ohne / mit ungültigem dreid ----------
@pytest.mark.parametrize("kw", [{}, {"dreid": "xyz"}, {"dreid": 5}, {"dreid": ""}])
def test_zeile_ohne_oder_ungueltiges_dreid_nur_diese_zeile_aus(harness, monkeypatch, kw):
    story_modul(monkeypatch)
    plan_setzen(harness.root, [pz(5, "06:10", **kw), pz(5, "18:10", dreid="figur")])
    reels = Reel3D()
    r = ein_slot(harness, 5, "06:10", reels)
    assert r.rc == 0 and r.ig.reels == [] and reels.aufrufe == [] and r.api.n == 0 and r.log == []
    r2 = ein_slot(harness, 5, "18:10", reels)
    assert r2.rc == 0 and len(r2.ig.veroeffentlicht) == 1 and reels.aufrufe[0]["dreid"] == "figur"


def test_ist_live_zeile_kennt_dreid():
    assert erzeugen.ist_live_zeile({"tag": 5, "slot": "06:10", "dreid": "mg"}) is True
    assert erzeugen.ist_live_zeile({"tag": 1, "slot": "08:10"}) is False
    assert erzeugen.ist_live_zeile({"trend": True}) is True and erzeugen.ist_live_zeile({"remix": True}) is True


def test_3d_zeile_nie_aus_dem_vorrat_und_ohne_wort(harness, monkeypatch):
    story_modul(monkeypatch)
    plan_setzen(harness.root, [pz(5, "06:10", dreid="mg", wort=1)])
    reels = Reel3D()
    r = ein_slot(harness, 5, "06:10", reels, env={"WORT_AN": "ja"})
    assert r.rc == 0 and r.log[0]["quelle_drehbuch"] == "live" and r.log[0]["wort"] is None and r.log[0]["dreid"] == "mg"


# ---------- Logfelder trend / remix für 2D-Posts ----------
def test_logfelder_trend_remix_bei_normalem_post_ohne_3d_felder(harness):
    r = harness.slot(tag=1, uhr="13:10", reels=Reel3D(), env=OHNE_WORT)
    e = r.log[0]
    assert e["trend"] is False and e["remix"] is False
    assert not ({"dreid", "render_s", "render_engine", "nische"} & set(e))


def test_logfeld_trend_true_bei_trend_zeile(harness):
    plan_setzen(harness.root, [pz(1, "13:10", trend=True)])
    r = harness.slot(tag=1, uhr="13:10", reels=Reel3D(), env=OHNE_WORT)
    assert r.log[0]["trend"] is True and r.log[0]["remix"] is False and "dreid" not in r.log[0]


def test_logfeld_remix_bleibt_media_id_des_gewinners(harness, monkeypatch):
    import json
    from .test_testslot import themen_setzen
    plan_setzen(harness.root, [pz(1, "13:10", remix=True)])
    themen_setzen(monkeypatch)
    (harness.root / "log").mkdir(exist_ok=True)
    (harness.root / "log" / "outlier.jsonl").write_text(json.dumps(
        {"datum": "2026-12-18", "media_id": "m-neu", "post_datum": "2026-12-16", "format": "R1", "thema": "alt-3", "faktor": 2.6}) + "\n",
        encoding="utf-8")
    r = harness.slot(tag=1, uhr="13:10", reels=Reel3D(), env=OHNE_WORT)
    assert r.log[0]["remix"] == "m-neu" and r.log[0]["trend"] is False


# ---------- Prüferlauf 7: 3D-Slots nur mit ausdrücklichem Slot im Payload; ohne Plan nie ein 2D-Ersatzpost ----------
@pytest.mark.parametrize("dreid_an", ["ja", "nein"])
@pytest.mark.parametrize("uhr", ["06:10", "18:10"])
def test_dispatch_ohne_slot_waehlt_nie_einen_3d_slot(harness, monkeypatch, dreid_an, uhr):
    aufrufe = story_modul(monkeypatch)
    reels = Reel3D("Blender nicht startbar (blender)")   # fehlt Blender, darf der Versuch gar nicht erst stattfinden
    r = harness.slot(tag=5, uhr=uhr, reels=reels, min_spaeter=2, env={"SLOT": None, "DREID_AN": dreid_an, **OHNE_WORT})
    assert r.rc == 0 and r.api.n == 0 and r.ig.reels == [] and reels.aufrufe == [] and aufrufe == [] and r.log == []


def test_dispatch_ohne_slot_normaler_slot_unveraendert(harness, monkeypatch):
    """Ohne Slot im Payload wählt 04:12 weiter den 04:10-Slot (2D-Zusatz-Slot) wie vor dem 3D-Bau."""
    r = harness.slot(tag=5, uhr="04:10", reels=Reel3D(), min_spaeter=2, env={"SLOT": None, "DREID_AN": "ja", **OHNE_WORT})
    assert r.rc == 0 and len(r.log) == 1 and r.log[0]["slot"] == "04:10" and r.log[0]["media_id"]


def test_dispatch_mit_slot_06_10_versucht_3d_wie_bisher(harness, monkeypatch):
    story_modul(monkeypatch)
    reels = Reel3D("Blender nicht startbar (blender)")
    r = ein_slot(harness, 5, "06:10", reels)
    assert r.rc == 0 and len(reels.aufrufe) == 1 and len(r.log) == 1 and r.log[0]["slot"] == "06:10" and r.log[0]["dreid"]


@pytest.mark.parametrize("uhr", ["06:10", "18:10"])
@pytest.mark.parametrize("defekt", ["fehlt", "kaputt", "leer"])
def test_3d_slot_ohne_plan_rc0_kein_post_kein_api_aufruf(harness, monkeypatch, uhr, defekt):
    aufrufe = story_modul(monkeypatch)
    plan = harness.root / "content" / "breitentest_plan.json"
    if defekt == "fehlt":
        plan.unlink()
    else:
        plan.write_text("{kaputt" if defekt == "kaputt" else '{"zeilen": []}', encoding="utf-8")
    reels = Reel3D()
    r = ein_slot(harness, 5, uhr, reels)
    assert r.rc == 0 and r.api.n == 0 and r.ig.reels == [] and r.ig.veroeffentlicht == [] and reels.aufrufe == [] \
        and aufrufe == [] and r.log == []


def test_slots_am_ohne_plan_enthaelt_keine_3d_slots(harness):
    config = yaml.safe_load((harness.root / "config.yaml").read_text())
    (harness.root / "content" / "breitentest_plan.json").unlink()
    s = breitentest.slots_am(config, {"BREITENTEST_AN": "ja"}, "2026-12-22", harness.root)
    assert s and not set(s) & set(breitentest.dreid_slots(config)) and "08:10" in s and "04:10" in s
