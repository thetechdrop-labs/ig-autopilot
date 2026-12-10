"""Hook-Fixes 10.12.2026: F1 Untertitel im Intro (Wort 1 bis Ende der Karte), F2 VORLAUF 0,10, F3 Ziffer-Hinweis in den Hook-Arten."""
import numpy as np
import pytest

from autopilot import reel, texte
from autopilot.konfig import lade_config

SICHER_UNTEN = 1920 - 320   # Instagram-UI: unten 320 px frei


def _segs(zeilen, hook_woerter=True):
    d = texte.beispiel_drehbuch("B")
    d.update(kategorie="PROMPTS", serie="Serie", handle="@x")
    d["szenen"] = (d["szenen"] * 3)[:zeilen]
    segs = reel.segmente_aus(d)
    for i, sg in enumerate(segs):
        sg.update(start=i * 5.0, dauer=5.0, woerter=[])
    if hook_woerter:
        segs[0]["woerter"] = [("Newer", 0.12, 0.4), ("Claude", 0.4, 0.8), ("models", 0.8, 1.2), ("need", 1.3, 1.6), ("fewer.", 1.6, 2.0)]
    segs[1]["woerter"] = [("Hello", 5.5, 6.0), ("world", 6.0, 6.5)]
    return segs


def _renderer(design, variante, zeilen=4, hooktext=None, woerter=True):
    ds = reel.lade_designs(lade_config())
    return reel.Renderer("B", _segs(zeilen, woerter), 20, ds[design], untertitel=variante, hooktext=hooktext)


# ---------- F1 ----------
@pytest.mark.parametrize("design", ["standard", "kontrast", "glow"])
@pytest.mark.parametrize("variante", ["gruppe", "zeile"])
def test_f1_untertitel_beginnen_vor_ende_der_karte(design, variante):
    r = _renderer(design, variante)
    karte_ende = r.segs[1]["start"]
    erste = r.gruppen[0]
    assert erste[0][0] == "Newer" and erste[0][1] < karte_ende
    intro = [g for g in r.gruppen if g[-1][2] < karte_ende]
    assert intro and sum(len(g) for g in intro) == 5          # alle Hook-Wörter, keine Gruppe über die Karte hinweg
    assert r._sub_wahl(0.5) is not None and r._sub_wahl(0.5)[0][0][0] == "Newer"
    assert r._sub_wahl(karte_ende + 0.2) is None              # Inhalt beginnt erst mit seinem Wort


@pytest.mark.parametrize("design", ["standard", "kontrast", "glow"])
@pytest.mark.parametrize("variante", ["gruppe", "zeile"])
@pytest.mark.parametrize("zeilen,hooktext", [(3, None), (7, "lang"), (7, "kurz")])
def test_f1_untertitel_ueberlappen_karte_nicht_und_bleiben_sicher(design, variante, zeilen, hooktext):
    mit = _renderer(design, variante, zeilen, hooktext)
    ohne = _renderer(design, variante, zeilen, hooktext, woerter=False)
    a = np.asarray(mit.frame(0.6).convert("RGB")).astype(int)
    b = np.asarray(ohne.frame(0.6).convert("RGB")).astype(int)
    diff = np.abs(a - b).sum(axis=2) > 90   # weicher Schatten (blass) zählt nicht
    ys = np.flatnonzero(diff.any(axis=1))
    assert ys.size, "Untertitel im Intro nicht sichtbar"
    assert ys.max() < SICHER_UNTEN
    if design != "glow":
        assert ys.min() >= mit.segs[0]["karte_unten"]        # unter der Karte, keine Überdeckung
        assert mit.segs[0]["karte_unten"] <= reel.KARTE_ENDE_MAX
    else:
        assert ys.min() >= 1100                              # unter dem Titel/Laptop-Bereich, Clawd steht darüber (y <= ca. 1200, Schein)


def test_f1_inhalt_untertitel_unveraendert():
    r = _renderer("standard", "gruppe")
    assert r._sub_wahl(6.1)[0][0][0] == "Hello"


# ---------- F2 ----------
def test_f2_vorlauf_ist_0_10():
    assert reel.VORLAUF == pytest.approx(0.10)


# ---------- F3 ----------
def test_f3_ziffer_hinweis_nur_bei_ergebnis_und_fehler():
    for art in ("ergebnis", "fehler"):
        assert "digit in the first words" in texte.HOOK_ARTEN[art]
        _, user = texte._prompt("A", {"id": "x", "thema": "t", "fakten": "f"}, "n", 5, art)
        assert "digit in the first words" in user
    for art in ("zahl", "frage"):
        assert "digit in the first words" not in texte.HOOK_ARTEN[art]
        _, user = texte._prompt("A", {"id": "x", "thema": "t", "fakten": "f"}, "n", 5, art)
        assert "digit in the first words" not in user
