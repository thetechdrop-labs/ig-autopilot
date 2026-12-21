"""P6: Design-Vielfalt im Breitentest (Feld `design` je Planzeile ab Tag 3), ohne Netz."""
import importlib.util
import json
import logging
from collections import Counter
from pathlib import Path

import pytest

from autopilot import breitentest as bt
from autopilot import erzeugen, reel
from autopilot.konfig import lade_config

ROOT = Path(__file__).resolve().parent.parent
DESIGNS = {"glow", "standard", "kontrast"}
PLAN_ERW = Path.home() / "Arbeit" / "ig-autopilot" / "welle3" / "plan_erweitern.py"
ZEILE = {"tag": 3, "slot": "00:10", "format": "R1", "stil": "A", "hook_gruppe": "zahl", "hook_formel": "number_contrast",
         "hook_art": "zahl", "stimme": "am_adam", "untertitel": "gruppe", "beat": "text", "schluss": "frage",
         "trial": False, "wort": None}


def _reel_post(tmp_path, monkeypatch, plan):
    monkeypatch.setattr(reel, "erzeuge_reel", lambda *a, **k: (tmp_path / "v.mp4", tmp_path / "c.jpg", {"dauer": 30.0, "hintergrund": "blobs"}))
    log = tmp_path / "p.jsonl"
    log.write_text("")
    return erzeugen.erzeuge_post("reel", lade_config(), env={}, log_pfade=[log], outdir=tmp_path, stil="A", plan=plan)


# 1. Planzeile mit design gewinnt (Post.design ist das Feld, das run.py nach posts.jsonl schreibt)
@pytest.mark.parametrize("name", ["standard", "kontrast", "glow"])
def test_planzeile_design_gewinnt(tmp_path, monkeypatch, name):
    post = _reel_post(tmp_path, monkeypatch, dict(ZEILE, design=name))
    assert post.design == name and post.format == "R1"


# 2. Zeile ohne design: wie heute design_reel
def test_planzeile_ohne_design_glow(tmp_path, monkeypatch):
    assert _reel_post(tmp_path, monkeypatch, dict(ZEILE, tag=1)).design == "glow"


# 3. Unbekanntes Design: lade_plan warnt und entfernt es; erzeugen faellt trotzdem zurueck
def test_unbekanntes_design_in_erzeugen_rueckfall(tmp_path, monkeypatch, caplog):
    with caplog.at_level(logging.WARNING):
        post = _reel_post(tmp_path, monkeypatch, dict(ZEILE, design="neon"))
    assert post.design == "glow" and "neon" in caplog.text


def test_lade_plan_unbekanntes_design(tmp_path, capsys):
    (tmp_path / "content").mkdir()
    zeilen = [dict(ZEILE, design="neon"), dict(ZEILE, slot="02:10", design="standard"), dict(ZEILE, slot="04:10", design=7),
              dict(ZEILE, slot="06:10")]
    (tmp_path / bt.PLAN_PFAD).write_text(json.dumps({"zeilen": zeilen}), encoding="utf-8")
    plan = bt.lade_plan(tmp_path)
    assert len(plan) == 4   # kein Absturz, Zeile bleibt (Rueckfall design_reel)
    assert [z.get("design") for z in plan] == [None, "standard", None, None]
    ausgabe = capsys.readouterr().out
    assert ausgabe.count("::warning::") == 2 and "unbekanntes design" in ausgabe


# 4. design ist nicht im Vorrat-Vergleich: alter Vorrat ohne design bleibt gueltig
def test_plan_geaendert_ignoriert_design():
    assert "design" not in erzeugen.VORRAT_VERGLEICH
    alt = dict(ZEILE)
    assert erzeugen.plan_geaendert(alt, dict(ZEILE, design="standard")) is False
    assert erzeugen.plan_geaendert(dict(ZEILE, design="glow"), dict(ZEILE, design="kontrast")) is False
    assert erzeugen.plan_geaendert(alt, dict(ZEILE, format="R4")) is True   # Gegenprobe


# 5. Karussell: Rotation unveraendert
def test_karussell_rotation_unveraendert():
    cfg = lade_config()
    kar = [erzeugen.waehle_design(cfg, "karussell", n, []) for n in range(6)]
    assert len(set(kar)) > 1
    assert {erzeugen.waehle_design(cfg, "reel", n, []) for n in range(6)} == {"glow"}


# 6. Verteilung im echten Plan
def _tage():
    plan = [z for z in bt.lade_plan(ROOT) if "dreid" not in z]   # die 3D-Zeilen haben kein Design-Schema
    return {t: [z for z in plan if z["tag"] == t] for t in range(1, 15)}


def test_plan_verteilung_design_je_tag():
    for t, zs in _tage().items():
        if t <= 2:
            assert all("design" not in z for z in zs), t
            continue
        assert all(z.get("design") in DESIGNS for z in zs), t
        c = Counter(z["design"] for z in zs)
        assert set(c) == DESIGNS and all(4 <= v <= 5 for v in c.values()), (t, c)
        for fmt in {z["format"] for z in zs}:
            ds = {z["design"] for z in zs if z["format"] == fmt}
            n = sum(1 for z in zs if z["format"] == fmt)
            assert len(ds) >= min(2, n), (t, fmt, ds)
            if n >= 3:
                assert ds == DESIGNS, (t, fmt, ds)


def test_plan_r2_wechselt_design_ueber_die_tage():
    r2 = [z["design"] for t, zs in _tage().items() if t >= 8 for z in zs if z["format"] == "R2"]
    assert len(r2) == 7 and set(r2) == DESIGNS


# 7. plan_erweitern.py: deterministisch, Tag 1-2 bytegleich
@pytest.mark.skipif(not PLAN_ERW.exists(), reason="plan_erweitern.py nicht vorhanden")
def test_plan_erweitern_deterministisch():
    spec = importlib.util.spec_from_file_location("plan_erweitern", PLAN_ERW)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    basis = m.lade_head(ROOT)
    a = m.als_text(m.erweitere(basis)[0])
    b = m.als_text(m.erweitere(m.lade_head(ROOT))[0])
    assert a == b
    datei = (ROOT / bt.PLAN_PFAD).read_text(encoding="utf-8").splitlines(keepends=True)
    assert a == "".join(l for l in datei if not (l.startswith(",{") and '"dreid"' in l))   # angehaengte 3D-Zeilen sind nicht Teil des Erzeugers


# 8. Remix: Ausreisser mit schon remixtem Thema wird uebersprungen
def test_ausreisser_mit_remixtem_thema_uebersprungen(tmp_path):
    (tmp_path / "log").mkdir()
    out = [{"media_id": "m1", "thema": "alt", "post_datum": "2026-12-01"},
           {"media_id": "m2", "thema": "alt", "post_datum": "2026-12-10"},   # neuer, aber Thema schon remixt
           {"media_id": "m3", "thema": "frisch", "post_datum": "2026-12-05"}]
    (tmp_path / erzeugen.OUTLIER_PFAD).write_text("\n".join(json.dumps(o) for o in out), encoding="utf-8")
    posts = [{"remix": "m1", "thema_id": "alt", "media_id": "x"}]
    assert erzeugen.neuester_ausreisser(tmp_path, posts)["media_id"] == "m3"
    assert erzeugen.neuester_ausreisser(tmp_path, [])["media_id"] == "m2"   # ohne Remix: neuester
    # Fehlerzeile sperrt das Thema nicht
    assert erzeugen.neuester_ausreisser(tmp_path, [dict(posts[0], fehler="x")])["media_id"] == "m2"
    # alle Themen schon remixt: nichts frei
    assert erzeugen.neuester_ausreisser(tmp_path, posts + [{"remix": "m3", "thema_id": "frisch"}]) is None
