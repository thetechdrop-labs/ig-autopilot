import json
import os
import struct
import time
import wave
from pathlib import Path

import pytest

from autopilot import dreid, reel
from autopilot.dreid import DreidFehler

ATTRAPPE = Path(__file__).parent / "fixtures" / "blender_attrappe.py"
FIXTUR = Path(__file__).parent / "fixtures" / "drehbuch_probe.json"
SEGS = [{"art": "intro", "bild": "Hook *wort*", "sprech": "Hook wort", "start": 0.0, "dauer": 1.0},
        {"art": "outro", "bild": "Ende", "sprech": "Ende", "start": 1.0, "dauer": 1.0}]
CFG = {"dreid": {"render_fps": 5, "aufloesung": [64, 48], "samples": 1, "timeout_s": 60}}


@pytest.fixture
def attrappe(monkeypatch):
    monkeypatch.setenv("BLENDER_BIN", str(ATTRAPPE))
    return monkeypatch


def lauf(tmp_path, dauer=2.0, config=CFG):
    return dreid.rendere_bilder("mg", SEGS, dauer, None, {"akzent": "#FF8A3D"}, config, tmp_path)


def test_ok_liefert_bilder_und_info(attrappe, tmp_path):
    ordner, info = lauf(tmp_path)
    assert len(list(ordner.glob("f_*.png"))) == 10 == info["bilder"]
    assert info["render_engine"] == "ATTRAPPE" and info["render_s"] >= 0
    job = json.loads((tmp_path / "dreid_job.json").read_text())
    assert job["frames"] == 10 and job["aufloesung"] == [64, 48] and job["segs"][0]["bild"] == "Hook *wort*"


def test_blender_rc_ungleich_null(attrappe, tmp_path):
    attrappe.setenv("ATTRAPPE_MODUS", "rc")
    with pytest.raises(DreidFehler, match="rc 3"):
        lauf(tmp_path)


def test_blender_fehlt(monkeypatch, tmp_path):
    monkeypatch.setenv("BLENDER_BIN", str(tmp_path / "gibt-es-nicht"))
    with pytest.raises(DreidFehler, match="nicht startbar"):
        lauf(tmp_path)


def test_timeout(attrappe, tmp_path):
    attrappe.setenv("ATTRAPPE_MODUS", "haengt")
    t0 = time.time()
    with pytest.raises(DreidFehler, match="Timeout"):
        lauf(tmp_path, config={"dreid": {**CFG["dreid"], "timeout_s": 1}})
    assert time.time() - t0 < 30


def test_hochrechnung_bricht_frueh_ab(attrappe, tmp_path):
    attrappe.setenv("ATTRAPPE_VERZ", "0.15")
    t0 = time.time()
    with pytest.raises(DreidFehler, match="Hochrechnung"):
        lauf(tmp_path, dauer=60.0, config={"dreid": {**CFG["dreid"], "timeout_s": 20}})   # 300 Bilder x 0,15 s = 45 s > 20 s
    assert time.time() - t0 < 15


def test_pngs_fehlen(attrappe, tmp_path):
    attrappe.setenv("ATTRAPPE_MODUS", "fehlend")
    with pytest.raises(DreidFehler, match="statt 10"):
        lauf(tmp_path)


def test_png_falsche_groesse(attrappe, tmp_path):
    attrappe.setenv("ATTRAPPE_MODUS", "falsch")
    with pytest.raises(DreidFehler, match="Groesse"):
        lauf(tmp_path)


def test_unbekannte_art(tmp_path):
    with pytest.raises(DreidFehler):
        dreid.rendere_bilder("xyz", SEGS, 2.0, None, {}, CFG, tmp_path)


def test_config_standard_und_ungueltig():
    assert dreid.dreid_config({}) == dreid.STANDARD
    c = dreid.dreid_config({"dreid": {"samples": -3, "aufloesung": [1, 2], "render_fps": 10}})
    assert c["samples"] == 12 and c["aufloesung"] == [720, 1280] and c["render_fps"] == 10


def test_rms_kurve(tmp_path):
    p = tmp_path / "v.wav"
    ton = b"".join(struct.pack("<h", int(8000 * (1 if i % 40 < 20 else -1))) for i in range(24000))
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(24000)
        w.writeframes(b"\x00\x00" * 24000 + ton)
    k = dreid.rms_kurve(p)
    assert len(k) == 120 and max(k[:55]) < 0.05 and min(k[70:110]) > 0.8
    assert dreid.rms_kurve(tmp_path / "fehlt.wav") == [0.0]


def test_reel_mit_dreid_besteht_pruefung(attrappe, tmp_path):
    """Attrappe -> MP4 (1080x1920, 30 fps, AAC) besteht pruefe_ausgabe; Stimme ist die Murmel-Attrappe."""
    ffmpeg_ok = reel.ffmpeg_exe()
    assert ffmpeg_ok
    attrappe.setattr(reel, "lade_stimme", reel.lade_stimme)
    dreid._attrappe_stimme(reel)
    try:
        dreh = json.loads(FIXTUR.read_text(encoding="utf-8"))
        cfg = {"dreid": {"render_fps": 15, "aufloesung": [72, 128], "samples": 1, "timeout_s": 120, "max_dauer": 35}}
        video, cover, info = reel.erzeuge_reel(dreh, tmp_path, cfg, os.environ, name="t3d", dreid="figur")
    finally:
        attrappe.undo()
    assert reel.pruefe_ausgabe(video, 35) == []
    assert info["dreid"] == "figur" and info["render_engine"] == "ATTRAPPE" and info["bilder"] > 200
    assert cover.is_file()


def test_gl_engine_fehlt_rueckfall_auf_cycles(attrappe, tmp_path, caplog):
    attrappe.setenv("ATTRAPPE_MODUS", "gl_fehlt")
    attrappe.delenv("DREID_ENGINE", raising=False)
    import logging
    with caplog.at_level(logging.WARNING, logger="autopilot.dreid"):
        ordner, info = dreid.rendere_bilder("mg", SEGS, 2.0, None, {"akzent": "#FF8A3D"}, CFG, tmp_path)
    assert info["render_engine"] == "ATTRAPPE-CYCLES" and info["bilder"] == 10
    assert any("Rueckfall auf CYCLES" in r.message for r in caplog.records)


def test_cycles_fehler_ohne_rueckfall(attrappe, tmp_path):
    attrappe.setenv("ATTRAPPE_MODUS", "rc")
    attrappe.setenv("DREID_ENGINE", "CYCLES")
    with pytest.raises(DreidFehler, match="rc 3"):
        dreid.rendere_bilder("figur", SEGS, 2.0, None, {}, CFG, tmp_path)


def test_figur_ohne_cycles_rueckfall(attrappe, tmp_path):
    """figur: CYCLES waere zu langsam (Hochrechnung > timeout_s), daher kein Rueckfall: DreidFehler nach dem GL-Fehler."""
    attrappe.setenv("ATTRAPPE_MODUS", "gl_fehlt")
    attrappe.delenv("DREID_ENGINE", raising=False)
    with pytest.raises(DreidFehler, match="kein CYCLES-Rueckfall"):
        dreid.rendere_bilder("figur", SEGS, 2.0, None, {}, CFG, tmp_path)
    assert len(list(tmp_path.glob("dreid_bilder_*"))) == 1   # nur ein Lauf


def _befehl_erfassen(monkeypatch, tmp_path, art, engine, plattform="linux", display=None):
    """Startet rendere_bilder mit gefaelschtem Popen, gibt den Befehl zurueck (Start schlaegt absichtlich fehl)."""
    erfasst = []

    def popen(cmd, **kw):
        erfasst.append((cmd, kw))
        raise OSError("nur Test")
    monkeypatch.setattr(dreid.subprocess, "Popen", popen)
    monkeypatch.setattr(dreid.sys, "platform", plattform)
    monkeypatch.setattr(dreid.shutil, "which", lambda n: "/usr/bin/" + n)
    monkeypatch.delenv("DREID_XVFB", raising=False)
    if display:
        monkeypatch.setenv("DISPLAY", display)
    else:
        monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.setenv("DREID_ENGINE", engine)
    with pytest.raises(DreidFehler, match="nicht startbar"):
        dreid.rendere_bilder(art, SEGS, 2.0, None, {}, CFG, tmp_path)
    return erfasst[0]


def test_xvfb_praefix_linux_ohne_display(monkeypatch, tmp_path):
    cmd, kw = _befehl_erfassen(monkeypatch, tmp_path, "figur", "WORKBENCH")
    assert cmd[0] == "xvfb-run" and "--python-exit-code" in cmd and kw["start_new_session"] is True


def test_kein_xvfb_praefix_bei_cycles_display_oder_macos(monkeypatch, tmp_path):
    assert _befehl_erfassen(monkeypatch, tmp_path, "figur", "CYCLES")[0][0] != "xvfb-run"
    assert _befehl_erfassen(monkeypatch, tmp_path, "mg", "EEVEE", display=":0")[0][0] != "xvfb-run"
    assert _befehl_erfassen(monkeypatch, tmp_path, "mg", "EEVEE", plattform="darwin")[0][0] != "xvfb-run"


def test_python_ausnahme_rc_und_stderr_auszug(tmp_path, monkeypatch):
    """Blender-Attrappe wie bei --python-exit-code 1: Traceback auf stderr, rc 1; Meldung nennt die letzten Zeilen ohne Benutzernamen."""
    b = tmp_path / "blender"
    b.write_text('#!/bin/sh\necho "Traceback (most recent call last):" >&2\n'
                 'echo "  File \\"/Users/geheim/x/figur.py\\", line 3" >&2\necho "KeyError: set" >&2\nexit 1\n')
    b.chmod(0o755)
    monkeypatch.setenv("BLENDER_BIN", str(b))
    monkeypatch.setenv("DREID_ENGINE", "CYCLES")
    with pytest.raises(DreidFehler) as e:
        dreid.rendere_bilder("figur", SEGS, 2.0, None, {}, CFG, tmp_path)
    m = str(e.value)
    assert "rc 1" in m and "KeyError: set" in m and "geheim" not in m and "/Users/~" in m


def test_timeout_unter_xvfb_beendet_auch_kinder(tmp_path, monkeypatch):
    """xvfb-run startet das Kommando als Kind (kein exec): nach Timeout-Kill darf kein Blender-Prozess uebrig bleiben."""
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    w = bin_ / "xvfb-run"
    w.write_text('#!/bin/sh\nwhile [ "${1#-}" != "$1" ]; do if [ "$1" = "-s" ]; then shift; fi; shift; done\n"$@"\necho rc=$?\n')
    w.chmod(0o755)
    marker = tmp_path / "lebt"
    kind = tmp_path / "blender"
    kind.write_text(f"#!/bin/sh\nsleep 3\ntouch {marker}\n")
    kind.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_}:{os.environ['PATH']}")
    monkeypatch.setenv("DREID_XVFB", "1")
    monkeypatch.setenv("BLENDER_BIN", str(kind))
    monkeypatch.setenv("DREID_ENGINE", "WORKBENCH")
    with pytest.raises(DreidFehler, match="Timeout"):
        lauf_figur = {"dreid": {**CFG["dreid"], "timeout_s": 1}}
        dreid.rendere_bilder("figur", SEGS, 2.0, None, {}, lauf_figur, tmp_path)
    time.sleep(4)
    assert not marker.exists(), "Blender-Kind lief nach dem Timeout-Kill weiter (Waise)"
