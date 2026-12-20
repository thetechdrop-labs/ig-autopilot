"""Stil B (hell: standard/kontrast): Szenennummer und Bildtext ueberlappen nicht; Normalposition 560/860 bleibt bei kurzem Text."""
import copy
import glob
import json
from pathlib import Path

import pytest
import yaml

from autopilot import breitentest, reel

R = Path(__file__).resolve().parent.parent
PLAN = {(z["tag"], z["slot"]): z for z in breitentest.lade_plan(R)}
DESIGNS = reel.lade_designs(yaml.safe_load((R / "config.yaml").read_text()))


def faelle():
    for f in sorted(glob.glob(str(R / "content/vorrat/t*.json"))):
        st = Path(f).stem
        t, s = int(st[1:st.index("_")]), st[-4:-2] + ":" + st[-2:]
        pd = PLAN.get((t, s), {}).get("design")
        d = json.loads(Path(f).read_text())["drehbuch"]
        if pd in ("standard", "kontrast") and d["stil"] == "B":
            yield pytest.param(d, pd, id=f"{st}-{pd}")


def renderer(dreh, design):
    segs = reel.segmente_aus(copy.deepcopy(dreh))
    for i, s in enumerate(segs):
        s.update(start=float(i), dauer=1.0, woerter=[])
    return reel.Renderer("B", segs, len(segs), DESIGNS[design], hooktext=None), segs


def inhalt(segs):
    return [s for s in segs if s["art"] == "inhalt"]


def dreh_mit_bild(bild):
    return {"stil": "B", "hook": "Hook text here", "titel_hook": "Hook title",
            "szenen": [{"sprechertext": "One two three.", "bildtext": bild}], "outro": "Save this for later.",
            "kategorie": "AI workflows", "handle": "@x", "serie": "AI workflows"}


def pruefe_block(r, s):
    num_unten = s["num_y"] + s["num"].height / 2
    text_oben = s["text_y"] - s["ebene"].height / 2
    text_unten = s["text_y"] + s["ebene"].height / 2
    assert text_oben - num_unten >= reel.B_ABSTAND, (s["bild"][:40], text_oben, num_unten)
    assert text_unten <= r._b_unten(), (s["bild"][:40], text_unten, r._b_unten())
    assert s["num_y"] - s["num"].height / 2 >= reel.B_OBEN


@pytest.mark.parametrize("dreh,dn", list(faelle()))
def test_nummer_ueberdeckt_text_nicht(dreh, dn):
    """Gegentest des Pruefers (feste Mitten 560/860): kein Ueberlapp von Nummer und Bildtext."""
    r, segs = renderer(dreh, dn)
    schlecht = [s["bild"][:40] for s in inhalt(segs) if 860 - s["ebene"].height / 2 < 560 + s["num"].height / 2]
    assert not schlecht, schlecht


@pytest.mark.parametrize("dreh,dn", list(faelle()))
def test_block_abstand_und_untertitelzone(dreh, dn):
    r, segs = renderer(dreh, dn)
    for s in inhalt(segs):
        pruefe_block(r, s)


def test_vorrat_t8_0810_kontrast():
    d = json.loads((R / "content/vorrat/t8_0810.json").read_text())["drehbuch"]
    r, segs = renderer(d, "kontrast")
    assert inhalt(segs)
    for s in inhalt(segs):
        pruefe_block(r, s)
    for t in (s["start"] + 0.9 for s in segs):   # Rendern ohne Absturz
        assert r.frame(t).size == (reel.W, reel.H)


@pytest.mark.parametrize("dn", ["standard", "kontrast"])
def test_kurzer_text_bleibt_bei_560_860_und_schrift(dn):
    r, segs = renderer(dreh_mit_bild("Plan *first*"), dn)
    s = inhalt(segs)[0]
    assert (s["num_y"], s["text_y"]) == (560, 860)
    ref = reel.text_ebene("Plan *first*", reel.font("Inter", DESIGNS[dn]["schrift_titel"], 700), 900, r.ink, None, r.acc, zeilenhoehe=1.12)
    assert s["ebene"].size == ref.size and s["ebene"].tobytes() == ref.tobytes()


def test_glow_nutzt_stil_b_layout_nicht():
    """glow rendert ueber autopilot/glow.py: keine Stil-B-Ebenen, Frames ohne Absturz."""
    r, segs = renderer(dreh_mit_bild("Plan *first* and a much longer text that would wrap on several lines for sure here"), "glow")
    assert r.glow is not None and all("num_y" not in s and "ebene" not in s for s in inhalt(segs))
    assert r.frame(segs[1]["start"] + 0.9).size == (reel.W, reel.H)


def test_sehr_langer_text_kontrast_verkleinert_ohne_untertitelzone():
    lang = " ".join(["Write the exact *steps* you want the agent to follow before it starts"] * 3)
    r, segs = renderer(dreh_mit_bild(lang), "kontrast")
    s = inhalt(segs)[0]
    assert len(reel.umbrechen(reel.tokens(lang), reel.font("Inter", DESIGNS["kontrast"]["schrift_titel"], 700), 900)) >= 8
    kleiner = s["ebene"].height < reel.text_ebene(lang, reel.font("Inter", DESIGNS["kontrast"]["schrift_titel"], 700), 900, r.ink, None, r.acc,
                                                  zeilenhoehe=1.12).height
    assert kleiner
    pruefe_block(r, s)
    assert r.frame(s["start"] + 0.9).size == (reel.W, reel.H)


def test_unsinnig_langer_text_kein_absturz():
    r, segs = renderer(dreh_mit_bild("word " * 400), "kontrast")
    s = inhalt(segs)[0]
    assert r.frame(s["start"] + 0.9).size == (reel.W, reel.H)
    assert s["text_y"] + s["ebene"].height / 2 >= 0
