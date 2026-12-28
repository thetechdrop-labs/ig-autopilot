"""Workflow-Pruefung 3D: Blender-Schritt in post.yml, dreid-probe.yml ohne Secrets, Crons unveraendert."""
import re
import subprocess
from pathlib import Path

import yaml

WF = Path(__file__).resolve().parents[1] / ".github" / "workflows"
CRONS = ["10 2 * * *", "10 8 * * *", "10 11 * * *", "10 14 * * *", "10 17 * * *", "10 18 * * *", "10 20 * * *", "10 21 * * *", "10 23 * * *"]  # 10 21: Testlinie
SHA = "1109ac2261edee8d1074283ddefc6f150a7590e1d6c73ac00144ce64cc81ffad"


def lade(name):
    d = yaml.safe_load((WF / name).read_text())
    d["on"] = d.get("on", d.get(True))
    return d


def test_post_crons_unveraendert():
    assert [c["cron"] for c in lade("post.yml")["on"]["schedule"]] == CRONS


def test_post_blender_schritt_bedingung():
    job = lade("post.yml")["jobs"]["post"]
    assert job["timeout-minutes"] == 60
    schritte = [s for s in job["steps"] if "Blender" in s.get("name", "")]
    assert len(schritte) == 2
    for s in schritte:
        b = s["if"]
        assert "vars.DREID_AN == 'ja'" in b
        assert "06:10" in b and "18:10" in b and "client_payload.slot" in b
    laden = [s for s in schritte if "run" in s][0]
    assert laden["env"]["BLENDER_SHA256"] == SHA
    assert "sha256sum -c" in laden["run"] and "apt-get install" in laden["run"]
    assert "4.5.18" in laden["env"]["BLENDER_VERSION"]
    cache = [s for s in schritte if "cache" in s.get("uses", "")][0]
    assert cache["with"]["key"].startswith("blender-4.5.18")


def test_post_lauf_env():
    lauf = [s for s in lade("post.yml")["jobs"]["post"]["steps"] if s.get("name") == "Lauf"][0]
    assert lauf["env"]["DREID_AN"] == "${{ vars.DREID_AN }}"
    assert lauf["env"]["BLENDER_BIN"].endswith("/blender")


def test_probe_nur_push_dreid_probe_ohne_secrets():
    text = (WF / "dreid-probe.yml").read_text()
    d = lade("dreid-probe.yml")
    assert d["on"] == {"push": {"branches": ["dreid-probe"]}}
    assert d["permissions"] == {"contents": "read"}
    assert "secrets." not in text and "GITHUB_TOKEN" not in text
    assert "--probe" in text and "drehbuch_probe.json mg mg" in text and "drehbuch_story.json figur figur" in text
    assert "upload-artifact" in text and "zeiten.txt" in text and ".mp4" in text
    assert SHA in text


def test_andere_workflows_ohne_dreid():
    for f in WF.glob("*.yml"):
        if f.name not in ("post.yml", "dreid-probe.yml"):
            assert "DREID" not in f.read_text(), f.name


def test_xvfb_nur_fuer_gl_engines():
    post = (WF / "post.yml").read_text()
    probe = (WF / "dreid-probe.yml").read_text()
    for text in (post, probe):
        assert "xvfb libgl1-mesa-dri" in text
    lauf = [s for s in lade("post.yml")["jobs"]["post"]["steps"] if s.get("name") == "Lauf"][0]
    assert lauf["env"]["DREID_XVFB"] == "1"
    assert 'xvfb-run -a' in probe and '"CYCLES"' in probe and "drehbuch_story.json figur figur" in probe
    d = lade("dreid-probe.yml")
    assert d["on"] == {"push": {"branches": ["dreid-probe"]}} and d["permissions"] == {"contents": "read"}


def test_blender_schritte_continue_on_error_und_lauf_laeuft_immer():
    """Befund 1: Blender-Ausfall (apt, curl, sha256) darf den Lauf-Schritt nicht verhindern (run.py loggt DreidFehler, rc 0)."""
    steps = lade("post.yml")["jobs"]["post"]["steps"]
    blender = [s for s in steps if "Blender" in s.get("name", "")]
    assert len(blender) == 2 and all(s.get("continue-on-error") is True for s in blender)
    lauf = [s for s in steps if s.get("name") == "Lauf"][0]
    assert "if" not in lauf and "continue-on-error" not in lauf   # Lauf-Fehler (rc 1) bleiben rot
    assert steps.index(lauf) > max(steps.index(s) for s in blender)


def test_post_slots_gleich_config_dreid_slots():
    """Befund 4: die festen Slots in post.yml doppeln config.yaml `dreid.slots` (und liegen in `zusatz_slots`)."""
    config = yaml.safe_load((WF.parents[1] / "config.yaml").read_text(encoding="utf-8"))
    soll = sorted(config["dreid"]["slots"])
    assert set(soll) <= set(config["breitentest"]["zusatz_slots"])
    for s in [s for s in lade("post.yml")["jobs"]["post"]["steps"] if "Blender" in s.get("name", "")]:
        slots = re.findall(r"client_payload\.slot == '(\d\d:\d\d)'", s["if"])
        assert sorted(slots) == soll, s["name"]


# ---------- Probe-Lauf 50782044140: Teilfehler, Assets-Cache, stderr ----------
import os
import stat
import textwrap


def _probe_skript():
    schritt = [s for s in lade("dreid-probe.yml")["jobs"]["probe"]["steps"] if s.get("name") == "Probe-Reels rendern"][0]
    return schritt["run"]


def test_probe_stderr_nicht_unterdrueckt():
    run = _probe_skript()
    assert "2>/dev/null" not in run and "&>/dev/null" not in run and ">/dev/null" not in run
    assert "2>&1" not in run   # stderr bleibt getrennt sichtbar, nichts wird umgeleitet


def test_probe_arme_einzeln_und_artefakt_immer():
    d = lade("dreid-probe.yml")
    steps = d["jobs"]["probe"]["steps"]
    run = _probe_skript()
    assert run.count("arm ") >= 3 and "exit $rc" in run and "|| {" in run
    art = [s for s in steps if "upload-artifact" in s.get("uses", "")][0]
    assert art["if"] == "always()" and "probe/zeiten.txt" in art["with"]["path"] and "probe/*.mp4" in art["with"]["path"]
    # der Render-Schritt steht vor dem Artefakt, das Artefakt laeuft auch bei rotem Render-Schritt
    namen = [s.get("name", "") for s in steps]
    assert namen.index("Probe-Reels rendern") < namen.index("Artefakt")


def test_probe_arm_fehler_stoppt_andere_arme_nicht(tmp_path):
    """Echter Bash-Lauf des Probe-Schritts mit Attrappe-python: figur-Arm scheitert, mg-Arme laufen trotzdem, Exit 1."""
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    py = bin_ / "python"
    py.write_text(textwrap.dedent("""\
        #!/bin/bash
        echo "$DREID_ENGINE $*" >> "$LOGDATEI"
        case "$*" in *"--art figur"*) echo "Attrappe-Fehler" >&2; exit 1;; esac
        echo "ok" >> probe/zeiten.txt
    """))
    xv = bin_ / "xvfb-run"
    xv.write_text('#!/bin/bash\n[ "$1" = "-a" ] && shift\nexec "$@"\n')
    for f in (py, xv):
        f.chmod(f.stat().st_mode | stat.S_IXUSR)
    skript = tmp_path / "probe.sh"
    skript.write_text("set -e\n" + _probe_skript())
    env = {**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}", "LOGDATEI": str(tmp_path / "log.txt")}
    r = subprocess.run(["bash", str(skript)], cwd=tmp_path, env=env, capture_output=True, text=True)
    aufrufe = (tmp_path / "log.txt").read_text().splitlines()
    assert r.returncode == 1 and len(aufrufe) == 3
    assert any("--art figur" in a for a in aufrufe) and sum("--art mg" in a for a in aufrufe) == 2
    assert "Attrappe-Fehler" in r.stderr and "gescheitert" in r.stdout
    assert (tmp_path / "probe" / "zeiten.txt").read_text().count("ok") == 2


def test_assets_laden_auch_bei_cache_treffer():
    """Cache-Treffer kann unvollstaendig sein: assets_laden ist idempotent und laeuft immer (probe und post)."""
    for name, job in (("dreid-probe.yml", "probe"), ("post.yml", "post")):
        steps = lade(name)["jobs"][job]["steps"]
        s = [x for x in steps if x.get("name", "").startswith("Assets laden")][0]
        assert "if" not in s and "autopilot.assets_laden" in s["run"], name
    probe = [x for x in lade("dreid-probe.yml")["jobs"]["probe"]["steps"] if x.get("name", "").startswith("Assets laden")][0]
    assert "voices-v1.0.bin" in probe["run"] and "Inter.ttf" in probe["run"] and "exit 1" in probe["run"]


def test_post_ci_engine_workbench_wegen_llvmpipe():
    lauf = [s for s in lade("post.yml")["jobs"]["post"]["steps"] if s.get("name") == "Lauf"][0]
    assert lauf["env"]["DREID_ENGINE"] == "WORKBENCH"
