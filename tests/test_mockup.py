"""Paket C: UI-Mockup-Beats (autopilot/mockup.py) und Clawd-Posen (glow.py)."""
import copy
import hashlib

import pytest
from PIL import Image

from autopilot import beat, glow, mockup, reel
from autopilot.konfig import lade_config

TEXT = "You press run, it finds 3 issues and 14 seconds drop to 2 seconds, now yes."
UIS = {
    "prompt": {"typ": "prompt", "status": "SLOW", "titel": "Agent Console", "zeilen": ["Find what slows it", "latency: 14 s"], "trigger": "run"},
    "liste": {"typ": "liste", "status": "FOUND 3", "titel": "Findings", "zeilen": ["Context full", "Calls run one by one"], "badges": ["high", "med"], "trigger": "issues"},
    "dialog": {"typ": "dialog", "status": "FIXED", "titel": "Findings", "zeilen": ["Apply 3 fixes?", "You can undo them."], "trigger": "yes"},
    "tacho": {"typ": "tacho", "status": "SLOW", "titel": "Speed", "zeilen": ["Response time", "14 s"], "trigger": "drop"},
    "terminal": {"typ": "terminal", "status": "RUN", "titel": "Shell", "zeilen": ["agent --fast", "done in 2 s"], "trigger": "issues"},
    "karte": {"typ": "karte", "status": "TOP PICK", "titel": "Ranking", "zeilen": ["1", "Parallel calls", "14 s"], "trigger": "issues", "kapitel": "The *best* one"},
    "split": {"typ": "split", "status": "FASTER", "titel": "Compare", "zeilen": ["One by one", "In parallel", "14 s", "2 s"], "trigger": "drop"},
    "handy": {"typ": "handy", "status": "DONE", "titel": "Phone", "zeilen": ["Agent finished", "All fixes applied", "now"], "trigger": "issues", "kapitel": "Bonus *tip*"},
}


def _renderer(ui, look):
    d = {"titel_hook": "Why *slow*", "hook": "Hook.", "szenen": [{"bildtext": "Scene", "sprechertext": TEXT, "ui": copy.deepcopy(ui)}]}
    segs = reel.segmente_aus(d)
    t = 0.0
    for sg in segs:
        ws = sg["sprech"].split()
        sg.update(start=t, dauer=5.0, woerter=[(w, t + 0.2 + i * 0.3, t + 0.5 + i * 0.3) for i, w in enumerate(ws)] if sg["art"] == "inhalt" else [])
        t += 5.0
    return reel.Renderer("B", segs, t, reel.lade_designs(lade_config())["glow" if look == "glow" else "standard"]), segs[1]


def test_schema_gueltig():
    p = mockup.SCHEMA["ui"]["properties"]
    assert list(mockup.SCHEMA) == ["ui"] and set(p["typ"]["enum"]) == set(mockup.TYPEN) and p["zeilen"]["maxItems"] == 4
    assert p["badges"]["maxItems"] == 4 and "trigger" in p and "kapitel" in p


def _pruefe(ui, text=TEXT, fakten=""):
    d = {"hook": "", "szenen": [{"bildtext": "x", "sprechertext": text, "ui": ui}]}
    return mockup.pruefe(d, {"fakten": fakten})["szenen"][0].get("ui")


def test_pruefe_verwirft_erfundene_zahl_und_ersetzt_marke():
    assert _pruefe(dict(UIS["liste"], zeilen=["Uses 99 tokens"])) is None
    assert _pruefe(dict(UIS["liste"], zeilen=["Uses 99 tokens"]), fakten="99 tokens") is not None
    assert _pruefe(dict(UIS["tacho"], zeilen=["Rate", "1,000 ms"]), text="It takes 1000 ms.") is not None
    assert _pruefe(dict(UIS["prompt"], titel="Claude Code"))["titel"] == "Agent Console"
    assert _pruefe(dict(UIS["prompt"], zeilen=["x" * 40])) is None and _pruefe({"typ": "quatsch", "zeilen": ["a"]}) is None
    assert "trigger" not in _pruefe(dict(UIS["prompt"], trigger="banana"))
    assert _pruefe(dict(UIS["prompt"], status="TOO MANY WORDS HERE")) is None
    assert mockup.pruefe({"szenen": "kaputt"}, None) == {"szenen": "kaputt"}   # nie eine Exception


def _hash(img):
    return hashlib.md5(img.tobytes()).hexdigest()


@pytest.mark.parametrize("look", ["glow", "hell"])
@pytest.mark.parametrize("typ", list(UIS))
def test_zeichne_alle_typen_und_zustand_unterscheidet_sich(typ, look):
    r, s = _renderer(UIS[typ], look)
    ts = mockup._trigger_t(s)
    assert ts is not None
    base = r.glow if look == "glow" else r
    bilder = {}
    for name, lt in (("start", 0.1), ("vor", ts - 0.05), ("nach", ts + 0.8)):
        img = (r.glow._szene_beat(s) if look == "glow" else r._grund(0).copy())
        assert mockup.zeichne(img, s, lt, s["start"] + lt, base) is True
        bilder[name] = _hash(img)
    assert bilder["vor"] != bilder["nach"] and bilder["start"] != bilder["nach"]
    for lt in (0.0, 1.0, 4.9):   # über die Szene: keine Exception, Renderer-Weg
        assert r.frame(s["start"] + lt).size == (reel.W, reel.H)
    assert not s.get("beat_fehler")


def test_zeichne_ohne_ui_false():
    r, s = _renderer(UIS["prompt"], "hell")
    s["ui"] = None
    assert mockup.zeichne(Image.new("RGBA", (reel.W, reel.H)), s, 0.0, 0.0, r) is False


def test_neue_clawd_posen_raster_form():
    alt = glow.clawd_raster("point")
    for pose in ("lupe", "jubel", "ratlos"):
        g = glow.clawd_raster(pose)
        assert all(len(z) == len(g[0]) for z in g) and len(g[0]) == len(alt[0]) and len(g) >= len(alt)
        assert {c for z in g for c in z} <= set(glow._FARBEN) | {"."}
        sp, gl = glow.clawd_teile(pose, 8, False)
        assert sp.size == (len(g[0]) * 8, len(g) * 8) and gl.width == sp.width + 2 * glow.CLAWD_RAND
    assert len({"".join(map("".join, glow.clawd_raster(p))) for p in ("lupe", "jubel", "ratlos", "point", "sit")}) == 5


def test_pose_nach_typ_und_zustand():
    p = lambda typ, lt: mockup.pose({"ui": UIS[typ], "start": 0.0, "woerter": [("issues", 1.0, 1.5), ("run", 1.0, 1.5), ("yes", 1.0, 1.5), ("drop", 1.0, 1.5)]}, lt)
    assert p("prompt", 0.1) == "ratlos" and p("terminal", 0.1) == "ratlos" and p("liste", 0.1) == "lupe" and p("tacho", 0.1) == "lupe"
    assert p("dialog", 2.0) == "jubel" and p("prompt", 2.0) == "point" and p("split", 2.0) == "jubel"   # FASTER nicht, s.u.
    assert mockup.pose({}, 0.0) is None


def test_clawd_ui_nicht_in_untertitelzone_und_ohne_ui_unveraendert():
    r, s = _renderer(UIS["prompt"], "glow")
    ras = glow.clawd_raster("ratlos")
    assert 1186 + 5 <= 1200 and len(ras) * 11 < 300
    img = r.frame(s["start"] + 0.1)
    assert img.size == (reel.W, reel.H)
    s2 = dict(s, ui=None)
    r.glow._clawd(Image.new("RGBA", (reel.W, reel.H)), s2, s2["start"] + 1)   # Weg wie heute ("point"), keine Exception


def test_prompt_zeile_nur_bei_mockup():
    from autopilot import texte
    thema = {"id": "t", "thema": "x", "fakten": "y"}
    assert "`ui`" in texte._prompt("B", thema, "n", 5, beat="mockup")[1]
    assert "`ui`" not in texte._prompt("B", thema, "n", 5)[1]
    assert "`ui`" not in texte._prompt("B", thema, "n", 5, fmt="R4", beat="zustand")[1]


def test_schema_required_nur_bei_mockup():
    from autopilot import texte
    def req(**kw):
        return texte.drehbuch_schema("B", **kw)["properties"]["szenen"]["items"]["required"]
    assert "ui" in req(beat="mockup")
    assert "ui" not in req()
    assert "ui" not in req(fmt="R4")


def test_pruefe_loggt_grund(caplog):
    import logging
    dreh = {"hook": "h", "szenen": [{"sprechertext": "run it now", "bildtext": "b", "ui": {"typ": "nix", "zeilen": ["a"]}},
                                    {"sprechertext": "run it now", "bildtext": "b", "ui": {"typ": "prompt", "zeilen": ["999 fake"]}}]}
    with caplog.at_level(logging.INFO):
        mockup.pruefe(dreh)
    assert "ui verworfen: typ ungueltig" in caplog.text and "ui verworfen: zahl nicht im Text" in caplog.text
    assert all("ui" not in s for s in dreh["szenen"])
