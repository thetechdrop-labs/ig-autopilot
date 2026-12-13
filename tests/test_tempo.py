"""A/B-Dimension tempo (Sprechtempo der Stimme): Wahl, Weitergabe, Log-Feld, Dauer-Grenzen."""
import json

import pytest

from autopilot import erzeugen, medien, reel, run, strategie
from autopilot.konfig import lade_config
from .test_run import NoNet, projekt
from .test_takt import ROOT


def test_tempos_und_dimension():
    assert reel.TEMPOS["normal"] == 0.87 and reel.TEMPOS["schnell"] == 0.77 and "fix" in reel.TEMPOS   # Reels nutzen nur fix
    assert "tempo" in strategie.DIMENSIONEN


def test_waehle_tempo_zyklisch_deterministisch():
    cfg = lade_config(ROOT / "config.yaml")
    assert cfg["tempos"] == ["fix"]   # 11.12.: A/B tempo beendet
    folge = [erzeugen.waehle_tempo(cfg, n, []) for n in range(8)]
    assert folge == ["fix"] * 8
    assert erzeugen.waehle_tempo({"tempos": ["quatsch"]}, 3, []) == "fix"   # erzeugen.waehle_tempo (P1): immer fix


def test_waehle_tempo_leistung():
    cfg = {"tempos": ["normal", "schnell"], "optimierung": {"min_posts": 2, "ausnutzen": 1.0, "kennzahl": "reach"}}
    ins = [{"media_id": f"{v}{i}", "art": "reel", "tempo": v, "datum": "2026-12-01", "post_datum": "2026-11-20",
            "metriken": {"reach": r}} for v, r in (("normal", 10), ("schnell", 50)) for i in range(2)]
    assert erzeugen.waehle_tempo(cfg, 0, ins, "2026-12-09") == "fix"   # Reel-Tempo fest (P1: erzeugen.waehle_tempo), nie leistungsabhängig


def test_erzeuge_reel_tempo_und_zu_lang(tmp_path, monkeypatch):
    for tempo, erwartet in ((None, 0.87), ("normal", 0.87), ("schnell", 0.77)):
        gesehen = []
        monkeypatch.setattr(reel, "baue_stimme", lambda segs, voice, wav, tempo=1.0: gesehen.append(tempo) or 70.0)
        monkeypatch.setattr(reel, "lade_stimme", lambda *a, **k: None)
        monkeypatch.setattr(reel, "segmente_aus", lambda d: [])
        try:
            reel.erzeuge_reel({"stil": "A"}, tmp_path, {}, {}, tempo=tempo)
            assert False, "kein Fehler"
        except reel.ReelFehler as e:
            assert "länger" in str(e)
        assert gesehen == [erwartet, round(erwartet * 0.95, 3)]   # zu lang ohne Kürzen-Rückruf: genau ein schnellerer Versuch (Notnagel relativ x 0,95, armneutral)


def test_erzeuge_post_reicht_tempo_durch(tmp_path, monkeypatch):
    gesehen = {}

    def fake(dreh, out, config, env, name="", datum_index=0, root=None, design=None, laenge=None, tempo=None, untertitel=None, hooktext=None, kuerzen=None):
        gesehen["t"] = tempo
        return tmp_path / "v.mp4", tmp_path / "c.jpg", {"dauer": 50.0, "hintergrund": "blobs"}
    monkeypatch.setattr(reel, "erzeuge_reel", fake)
    log = tmp_path / "p.jsonl"
    log.write_text("".join(json.dumps({"datum": "2026-12-01", "art": "reel", "hook": f"h{i}", "thema": f"x{i}"}) + "\n" for i in range(2)))
    post = erzeugen.erzeuge_post("reel", lade_config(), env={}, log_pfade=[log], outdir=tmp_path)
    assert post.tempo == gesehen["t"] and post.tempo in reel.TEMPOS


def test_feld_tempo_im_log(tmp_path, monkeypatch):
    root = projekt(tmp_path)
    monkeypatch.setattr(medien.requests, "Session", NoNet)
    monkeypatch.setattr(run, "InstagramClient", NoNet)
    p = erzeugen.beispiel_post("reel", root / "out" / "b")
    p.tempo = "schnell"
    monkeypatch.setattr(erzeugen, "erzeuge_post", lambda *a, **k: p)
    assert run.main(["--dry-run", "--art", "reel"], root=root, env={}) == 0
    z = [json.loads(x) for x in (root / "out" / "posts.dry.jsonl").read_text().splitlines()]
    assert z[0]["tempo"] == "schnell"


def test_kuerzung_armneutral_und_tempo_wert(tmp_path, monkeypatch):
    # Nach der Kürzung fällt "normal" nicht auf das Tempo von "schnell", das Verhältnis der Arme bleibt gleich.
    werte = {}
    for arm in ("normal", "schnell"):
        gesehen = []
        monkeypatch.setattr(reel, "baue_stimme", lambda segs, voice, wav, tempo=1.0, g=gesehen: g.append(tempo) or 70.0)
        monkeypatch.setattr(reel, "lade_stimme", lambda *a, **k: None)
        monkeypatch.setattr(reel, "segmente_aus", lambda d: [])
        with pytest.raises(reel.ReelFehler):
            reel.erzeuge_reel({"stil": "A"}, tmp_path, {}, {}, tempo=arm)
        werte[arm] = gesehen[1]
    assert werte["normal"] != reel.TEMPOS["schnell"] and werte["normal"] > werte["schnell"]
    assert abs(werte["normal"] / werte["schnell"] - reel.TEMPOS["normal"] / reel.TEMPOS["schnell"]) < 0.01


def test_tempo_wert_in_info_und_im_log(tmp_path, monkeypatch):
    root = projekt(tmp_path)
    monkeypatch.setattr(medien.requests, "Session", NoNet)
    monkeypatch.setattr(run, "InstagramClient", NoNet)
    p = erzeugen.beispiel_post("reel", root / "out" / "b")
    p.tempo, p.tempo_wert = "normal", 0.783
    monkeypatch.setattr(erzeugen, "erzeuge_post", lambda *a, **k: p)
    assert run.main(["--dry-run", "--art", "reel"], root=root, env={}) == 0
    z = [json.loads(x) for x in (root / "out" / "posts.dry.jsonl").read_text().splitlines()]
    assert z[0]["tempo"] == "normal" and z[0]["tempo_wert"] == 0.783


def test_erzeuge_reel_info_enthaelt_tempo_wert(tmp_path, monkeypatch):
    monkeypatch.setattr(reel, "lade_stimme", lambda *a, **k: None)
    monkeypatch.setattr(reel, "segmente_aus", lambda d: [])
    monkeypatch.setattr(reel, "baue_stimme", lambda segs, voice, wav, tempo=1.0: 30.0)
    monkeypatch.setattr(reel, "waehle_musik", lambda *a: tmp_path / "m")
    monkeypatch.setattr(reel, "rendere", lambda *a: None)
    monkeypatch.setattr(reel, "Renderer", lambda *a, **k: None)
    monkeypatch.setattr(reel, "titelbild", lambda v, z, t=0.1: z)
    monkeypatch.setattr(reel, "pruefe_ausgabe", lambda *a: [])
    _, _, info = reel.erzeuge_reel({"stil": "A"}, tmp_path, {}, {}, tempo="schnell")
    assert info["tempo_wert"] == reel.TEMPOS["schnell"]
