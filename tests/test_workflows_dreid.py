"""Workflow-Pruefung 3D: Blender-Schritt in post.yml, dreid-probe.yml ohne Secrets, Crons unveraendert."""
import re
import subprocess
from pathlib import Path

import yaml

WF = Path(__file__).resolve().parents[1] / ".github" / "workflows"
CRONS = ["10 2 * * *", "10 8 * * *", "10 11 * * *", "10 14 * * *", "10 17 * * *", "10 20 * * *", "10 23 * * *"]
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
    assert "--probe" in text and "--art mg" in text and "--art figur" in text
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
    assert 'xvfb-run -a' in probe and '"CYCLES"' in probe and "drehbuch_story.json --art figur" in probe
    d = lade("dreid-probe.yml")
    assert d["on"] == {"push": {"branches": ["dreid-probe"]}} and d["permissions"] == {"contents": "read"}
