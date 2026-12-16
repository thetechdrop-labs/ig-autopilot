"""Welle 1, Paket 1B: Themensperre (verworfen), Schlussanlass-Wechsel, Schlussbild aus outro, Handle.
Alles mit tmp-Pfaden und Fakes: keine API-Aufrufe, nie echte log/ oder themen.json."""
import json
from datetime import date
from pathlib import Path

import pytest

from autopilot import erzeugen, run
from autopilot.erzeugen import _mit_themenwechsel, gesperrte_themen, waehle_thema

HEUTE = date(2026, 12, 16)


class InhaltFehler(Exception):
    def __init__(self, msg="Text fällt durch", inhalt=True):
        super().__init__(msg)
        self.inhalt = inhalt


def themen(*ids):
    return [{"id": i, "version": 2, "viral_score": 10 - n, "saeule": f"s{n}"} for n, i in enumerate(ids)]


def schreiber(ergebnis, aufrufe=None):
    """ergebnis: id -> Note (float/None) oder Exception."""
    def schreibe(t):
        if aufrufe is not None:
            aufrufe.append(t["id"])
        r = ergebnis[t["id"]]
        if isinstance(r, Exception):
            raise r
        return {"qualitaet": r, "hook": t["id"]}
    return schreibe


# ---------- Themensperre: waehle_thema ----------
def test_gesperrte_themen_alte_zeilen_und_kaputte_werte():
    log = [{"art": "reel", "thema": "a"}, {"verworfen": ["x", 3, None]}, {"verworfen": "y"}, {"verworfen": ["x", "z"]}, "kein dict"]
    assert gesperrte_themen(log) == {"x", "z"}
    assert gesperrte_themen([]) == set()


def test_waehle_thema_ueberspringt_gesperrtes_obwohl_unbenutzt():
    t = themen("t1", "t2", "t3")
    log = [{"thema": "t1", "verworfen": ["t2"], "media_id": "m"}]
    assert waehle_thema(t, log, HEUTE)["id"] == "t3"        # t1 benutzt, t2 gesperrt
    assert waehle_thema(t, [], HEUTE)["id"] == "t1"         # ohne Sperre unverändert (höchster Score)


def test_waehle_thema_sperre_auch_ueber_gesperrt_param():
    t = themen("t1", "t2")
    assert waehle_thema(t, [], HEUTE, gesperrt={"t1"})["id"] == "t2"


def test_waehle_thema_alle_gesperrt_bisheriger_rueckfall_kein_absturz():
    t = themen("t1", "t2")
    log = [{"verworfen": ["t1", "t2"]}]
    assert waehle_thema(t, log, HEUTE)["id"] == "t1"        # wie ohne Sperre
    assert waehle_thema(t, log, HEUTE, ausser={"t1"})["id"] == "t2"


def _arm(i, **kw):
    return dict(themen(i)[0], fakten="nothing concrete", **kw)


def _reich(i, **kw):
    return dict(themen(i)[0], fakten="`ollama run llama3` and 4.7 GB", **kw)


def test_waehle_thema_mit_details_reich_vor_arm_trotz_niedrigerem_score():
    arm, reich = _arm("arm", viral_score=10), _reich("reich", viral_score=7)
    assert waehle_thema([arm, reich], [], HEUTE)["id"] == "arm"                       # ohne Schalter: höchster Score
    assert waehle_thema([arm, reich], [], HEUTE, mit_details=True)["id"] == "reich"   # mit Schalter: reich zuerst


def test_waehle_thema_mit_details_nur_arme_dienen_als_rueckfall():
    a1, a2 = _arm("a1", viral_score=7), _arm("a2", viral_score=9)
    assert waehle_thema([a1, a2], [], HEUTE, mit_details=True)["id"] == "a2"          # kein Fehler, kein Abbruch
    reich = _reich("r")
    assert waehle_thema([a1, a2, reich], [], HEUTE, mit_details=True, ausser={"r"})["id"] == "a2"


def test_waehle_thema_mit_details_gesperrtes_reiches_nicht_vor_freiem_armem():
    arm, reich = _arm("arm"), _reich("reich")
    assert waehle_thema([arm, reich], [], HEUTE, gesperrt={"reich"}, mit_details=True)["id"] == "arm"
    assert waehle_thema([arm, reich], [], HEUTE, gesperrt={"reich", "arm"}, mit_details=True)["id"] == "reich"   # alles gesperrt: Rückfall


def test_waehle_thema_mit_details_v1_themen_zaehlen_nicht_als_arm():
    v1 = {"id": "v1", "fakten": "x"}
    assert waehle_thema([v1, _arm("arm")], [], HEUTE, mit_details=True)["id"] == "v1"


def test_waehle_thema_erster_post_ueberhaupt_und_altzeilen():
    t = themen("t1", "t2")
    assert waehle_thema(t, [], HEUTE)["id"] == "t1"
    assert waehle_thema(t, [{"art": "reel", "thema": "t1", "media_id": "m"}], HEUTE)["id"] == "t2"   # Zeile ohne verworfen/schluss


# ---------- Themensperre: _mit_themenwechsel ----------
def test_note_ok_keine_sperre():
    t = themen("t1", "t2")
    v = []
    dreh, th = _mit_themenwechsel(schreiber({"t1": 8.0, "t2": 9.0}), t[0], t, [], 7.5, verworfen=v)
    assert th["id"] == "t1" and v == []


def test_schwache_note_sperrt_beide_wenn_beide_schwach():
    t = themen("t1", "t2")
    v = []
    dreh, th = _mit_themenwechsel(schreiber({"t1": 6.0, "t2": 7.0}), t[0], t, [], 7.5, verworfen=v)
    assert th["id"] == "t2" and v == ["t1", "t2"]


def test_schwache_note_zweites_besser_nur_erstes_verworfen():
    t = themen("t1", "t2")
    v = []
    dreh, th = _mit_themenwechsel(schreiber({"t1": 6.0, "t2": 8.0}), t[0], t, [], 7.5, verworfen=v)
    assert th["id"] == "t2" and v == ["t1"]


def test_note_none_kein_gate_keine_sperre():
    t = themen("t1", "t2")
    v = []
    assert _mit_themenwechsel(schreiber({"t1": None, "t2": 9}), t[0], t, [], 7.5, verworfen=v)[1]["id"] == "t1" and v == []


def test_inhalt_im_ersten_thema_naechstes_thema_statt_ausfall():
    t = themen("t1", "t2", "t3")
    v, auf = [], []
    dreh, th = _mit_themenwechsel(schreiber({"t1": InhaltFehler(), "t2": 8.0, "t3": 9.0}, auf), t[0], t, [], 7.5, verworfen=v)
    assert th["id"] == "t2" and v == ["t1"] and auf == ["t1", "t2"]


def test_inhalt_dann_schwache_note_hoechstens_ein_wechsel_mehr():
    t = themen("t1", "t2", "t3", "t4")
    v, auf = [], []
    dreh, th = _mit_themenwechsel(schreiber({"t1": InhaltFehler(), "t2": 6.0, "t3": 7.0, "t4": 9.0}, auf), t[0], t, [], 7.5, verworfen=v)
    assert auf == ["t1", "t2", "t3"]                  # genau 3 Themen (bisher höchstens 2), t4 bleibt unberührt
    assert th["id"] == "t3" and v == ["t1", "t2", "t3"]


def test_inhalt_zweimal_endet_mit_fehler_beide_gesperrt():
    t = themen("t1", "t2", "t3")
    v, auf = [], []
    with pytest.raises(InhaltFehler):
        _mit_themenwechsel(schreiber({"t1": InhaltFehler(), "t2": InhaltFehler(), "t3": 9}, auf), t[0], t, [], 7.5, verworfen=v)
    assert v == ["t1", "t2"] and auf == ["t1", "t2"]


def test_api_fehler_im_ersten_thema_kein_wechsel_keine_sperre():
    t = themen("t1", "t2")
    v, auf = [], []
    with pytest.raises(RuntimeError):
        _mit_themenwechsel(schreiber({"t1": RuntimeError("529 overloaded"), "t2": 9}, auf), t[0], t, [], 7.5, verworfen=v)
    assert v == [] and auf == ["t1"]
    # Fehler ohne Attribut `inhalt` (alte DrehbuchFehler) und inhalt=False: gleich
    with pytest.raises(InhaltFehler):
        _mit_themenwechsel(schreiber({"t1": InhaltFehler(inhalt=False), "t2": 9}, auf), t[0], t, [], 7.5, verworfen=v)
    assert v == []


def test_api_fehler_im_zweiten_thema_nach_schwacher_note_keine_sperre_fuer_zweites():
    t = themen("t1", "t2")
    v = []
    dreh, th = _mit_themenwechsel(schreiber({"t1": 6.0, "t2": RuntimeError("timeout")}), t[0], t, [], 7.5, verworfen=v)
    assert th["id"] == "t1" and v == ["t1"]


def test_inhalt_im_zweiten_thema_sperrt_es_erstes_wird_genommen():
    t = themen("t1", "t2")
    v = []
    dreh, th = _mit_themenwechsel(schreiber({"t1": 6.0, "t2": InhaltFehler()}), t[0], t, [], 7.5, verworfen=v)
    assert th["id"] == "t1" and v == ["t1", "t2"]


def test_nur_ein_thema_inhaltsfehler_wird_gereicht_aber_gesperrt():
    t = themen("t1")
    v = []
    with pytest.raises(InhaltFehler):
        _mit_themenwechsel(schreiber({"t1": InhaltFehler()}), t[0], t, [], 7.5, verworfen=v)
    assert v == ["t1"]


def test_alle_themen_gesperrt_wechsel_stuerzt_nicht_ab():
    t = themen("t1", "t2")
    log = [{"verworfen": ["t1", "t2"]}]
    v = []
    dreh, th = _mit_themenwechsel(schreiber({"t1": 6.0, "t2": 8.0}), t[0], t, log, 7.5, verworfen=v)
    assert th["id"] == "t2"


def test_wechsel_ohne_verworfen_param_wie_bisher():
    t = themen("t1", "t2")
    assert _mit_themenwechsel(schreiber({"t1": 6.0, "t2": 8.0}), t[0], t, [], 7.5)[1]["id"] == "t2"


# ---------- run.py: verworfen im Log, auch ohne Post ----------
class Args:
    dry_run = True
    beispiel = False
    stil = None


def _config():
    return {"handle": ""}


def test_run_schreibt_verworfen_auch_bei_lauf_ohne_post(tmp_path, monkeypatch):
    def kaputt(*a, **k):
        e = InhaltFehler()
        e.verworfen = ["t1", "t2"]
        raise e
    monkeypatch.setattr(run.erzeugen, "erzeuge_post", kaputt)
    assert run.verarbeite("reel", Args(), _config(), {}, tmp_path, None, "2026-12-16") is False
    z = json.loads((tmp_path / "out" / "posts.dry.jsonl").read_text().splitlines()[-1])
    assert z["verworfen"] == ["t1", "t2"] and "fehler" in z and z["media_id"] is None


def test_run_fehler_ohne_verworfen_bleibt_alte_zeile(tmp_path, monkeypatch):
    def kaputt(*a, **k):
        raise RuntimeError("ffmpeg")
    monkeypatch.setattr(run.erzeugen, "erzeuge_post", kaputt)
    run.verarbeite("reel", Args(), _config(), {}, tmp_path, None, "2026-12-16")
    z = json.loads((tmp_path / "out" / "posts.dry.jsonl").read_text().splitlines()[-1])
    assert "verworfen" not in z


def test_erzeuge_post_haengt_verworfen_an_fehler_und_post(tmp_path, monkeypatch):
    def innen(art, config, root, env, log_pfade, stil, outdir, client, dry_run, verworfen):
        verworfen.append("t9")
        if art == "karussell":
            raise InhaltFehler()
        return erzeugen.Post("reel", "h", "c", [])
    monkeypatch.setattr(erzeugen, "_erzeuge_post", innen)
    with pytest.raises(InhaltFehler) as ei:
        erzeugen.erzeuge_post("karussell", {})
    assert ei.value.verworfen == ["t9"]
    assert erzeugen.erzeuge_post("reel", {}).verworfen == ["t9"]


def test_log_zeile_eines_laufs_ohne_post_sperrt_im_naechsten_lauf(tmp_path):
    """Zeile mit `fehler` wird von erzeuge_post aus dem Rohlog gelesen: gesperrte_themen(roh)."""
    from autopilot import pruefen
    p = tmp_path / "posts.jsonl"
    run.schreibe_log(p, {"datum": "d", "art": "reel", "fehler": "Erzeugen fehlgeschlagen", "verworfen": ["t1"]})
    run.schreibe_log(p, {"datum": "d", "art": "reel", "media_id": "m", "thema": "t2"})   # alte Zeile ohne Felder
    assert gesperrte_themen(pruefen.lese_log(p)) == {"t1"}
