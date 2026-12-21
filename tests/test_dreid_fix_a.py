"""Fix-Auftrag Prüfung Teil (a): Blender-Ausfall im Workflow, Tagesgrenze 14/16, Hand-Dispatch ohne 3D-Slot."""
import time
from pathlib import Path

import pytest

from autopilot import dreid, pruefen, run
from .test_dreid_slot import OHNE_WORT, Reel3D, ein_slot, story_modul   # noqa: F401
from .test_testslot import harness   # noqa: F401  (Fixture)


# ---------- Befund 1: Blender-Ausfall -> DreidFehler, Log, rc 0 ----------
class EchtesDreid(Reel3D):
    """Wie reel.erzeuge_reel mit 3D: ruft den echten Blender-Start in dreid.py (BLENDER_BIN zeigt ins Leere)."""
    def __call__(self, dreh, outdir, config, env, name="reel", kuerzen=None, dreid=None, **kw):
        self.aufrufe.append(dreid)
        arbeit = Path(outdir)
        arbeit.mkdir(parents=True, exist_ok=True)
        import autopilot.dreid as dreid_modul
        dreid_modul._lauf("mg", {}, {"timeout_s": 5}, arbeit, arbeit, 1, 10, 10, time.time(), "CYCLES")
        raise AssertionError("Blender darf hier nicht starten")


@pytest.mark.parametrize("pfad", ["fehlt/blender", "/dev/null/blender"])
def test_blender_fehlt_dreid_fehler_geloggt_rc0_kein_post(harness, monkeypatch, tmp_path, pfad):
    story_modul(monkeypatch)
    monkeypatch.setenv("BLENDER_BIN", str(tmp_path / pfad) if not pfad.startswith("/") else pfad)
    r = ein_slot(harness, 5, "06:10", EchtesDreid())
    assert r.rc == 0 and r.ig.reels == [] and r.ig.veroeffentlicht == []
    assert len(r.log) == 1 and "Blender nicht startbar" in r.log[0]["fehler"] and not r.log[0]["media_id"]
    r2 = ein_slot(harness, 5, "06:10", EchtesDreid(), min_spaeter=6)   # ein Versuch: Sperre greift
    assert r2.rc == 0 and len(r2.log) == 1


# ---------- Befund 2: Tagesgrenze 14 ohne, 16 mit DREID_AN=ja ----------
def _log(n):
    return [{"datum": "d", "media_id": str(i)} for i in range(n)]


def test_tagesgrenze_ohne_dreid_vierzehn():
    assert pruefen.TEST_TAGESGRENZE == 14 and pruefen.TEST_TAGESGRENZE_DREID == 16
    assert pruefen.pruefe_tagesgrenze("d", _log(13), test=True) == []
    assert "Tagesgrenze 14" in pruefen.pruefe_tagesgrenze("d", _log(14), test=True)[0]


def test_tagesgrenze_mit_dreid_sechzehn():
    assert pruefen.pruefe_tagesgrenze("d", _log(15), test=True, dreid_an=True) == []
    assert "Tagesgrenze 16" in pruefen.pruefe_tagesgrenze("d", _log(16), test=True, dreid_an=True)[0]


@pytest.mark.parametrize("dreid_an,erwartet", [("ja", True), ("nein", False), (None, False), ("Ja", False)])
def test_run_reicht_dreid_an_an_die_tagesgrenze(harness, monkeypatch, dreid_an, erwartet):
    kw = []
    orig = pruefen.pruefe_post
    monkeypatch.setattr(pruefen, "pruefe_post", lambda *a, **k: (kw.append(k), orig(*a, **k))[1])
    r = harness.slot(tag=5, uhr="13:10", reels=Reel3D(), env={"DREID_AN": dreid_an, **OHNE_WORT})
    assert r.rc == 0 and kw and all(k.get("test") is True and k.get("dreid_an") is erwartet for k in kw)


# ---------- Befund 3: Hand-Dispatch (workflow_dispatch, echt) wählt nie einen 3D-Slot ----------
@pytest.mark.parametrize("uhr", ["06:10", "07:00", "08:00", "18:10", "18:30"])
def test_hand_dispatch_echt_waehlt_keinen_3d_slot(harness, monkeypatch, uhr):
    slots = []
    orig = run.verarbeite

    def spion(*a, **k):
        slots.append(k.get("slot") if "slot" in k else a[8])
        return orig(*a, **k)
    monkeypatch.setattr(run, "verarbeite", spion)
    story_modul(monkeypatch)
    harness.slot(tag=5, uhr=uhr, reels=Reel3D(), min_spaeter=0,
                 env={"GITHUB_EVENT_NAME": "workflow_dispatch", "SLOT": None, "DREID_AN": "ja", **OHNE_WORT})
    assert slots and "06:10" not in slots and "18:10" not in slots


# ---------- Probe-CLI: Fehler nie still (Lauf 50782044140) ----------
def test_cli_fehler_stderr_und_zeiten_zeile(monkeypatch, tmp_path, capsys):
    def kaputt(*a, **k):
        raise dreid.DreidFehler("Hochrechnung 2257 s liegt ueber timeout_s 1200")
    monkeypatch.setattr(dreid, "probe", kaputt)
    aus = tmp_path / "probe"
    assert dreid.main(["--probe", "x.json", "--art", "mg", "--aus", str(aus), "--name", "mg_eevee"]) == 1
    err = capsys.readouterr().err
    assert "DreidFehler: Hochrechnung 2257 s" in err
    zeile = (aus / "zeiten.txt").read_text()
    assert zeile.startswith("mg_eevee (mg): FEHLER DreidFehler: Hochrechnung 2257 s") and zeile.endswith("\n")


def test_cli_fremdfehler_traceback_und_systemexit(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(dreid, "probe", lambda *a, **k: 1 / 0)
    assert dreid.main(["--probe", "x.json", "--art", "figur", "--aus", str(tmp_path)]) == 1
    err = capsys.readouterr().err
    assert "Traceback" in err and "ZeroDivisionError" in err and "FEHLER ZeroDivisionError" in (tmp_path / "zeiten.txt").read_text()

    def pruef(*a, **k):
        raise SystemExit("pruefe_ausgabe: zu lang")
    monkeypatch.setattr(dreid, "probe", pruef)
    assert dreid.main(["--probe", "x.json", "--art", "mg", "--aus", str(tmp_path)]) == 1
    assert "pruefe_ausgabe: zu lang" in capsys.readouterr().err


def test_cli_loggt_hochrechnung_sichtbar(monkeypatch, tmp_path):
    import logging
    monkeypatch.setattr(dreid, "probe", lambda *a, **k: None)
    wurzel = logging.getLogger()
    alt_h, alt_l = list(wurzel.handlers), wurzel.level
    wurzel.handlers.clear()
    wurzel.setLevel(logging.WARNING)
    try:
        assert dreid.main(["--probe", "x.json", "--art", "mg", "--aus", str(tmp_path)]) == 0
        assert wurzel.getEffectiveLevel() <= logging.INFO and wurzel.handlers
    finally:
        wurzel.handlers[:] = alt_h
        wurzel.setLevel(alt_l)


def test_fehlerzeile_ohne_benutzernamen(tmp_path):
    dreid._fehlerzeile(tmp_path, "mg", "mg", "DreidFehler", "Blender rc 1: /Users/jemand/x/y")
    t = (tmp_path / "zeiten.txt").read_text()
    assert "jemand" not in t and "/Users/~" in t
