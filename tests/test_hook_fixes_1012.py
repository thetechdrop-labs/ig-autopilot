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


# ---------- F1: Grenze der Karte im Titelbild (KARTE_ENDE_MAX) wird für jede gültige Eingabe erzwungen ----------
KURZE_WOERTER = " ".join(["to", "*go*"] + ["to"] * 27)[:90]                               # 90 Zeichen, viele kurze Wörter
LANGE_WOERTER = "Internationalization Differentiation *Troubleshooting* Characterization"   # lange Wörter
ZWOELF = "Give the model *one clear goal* before you ask for anything else"                 # 12 Wörter, 63 Zeichen
TITEL_NORMAL = "Stop *wasting* hours writing terrible prompts today"
TITEL_DREI = "Why your *ChatGPT* prompts keep failing every single day"     # 3 Zeilen
TITEL_12 = "Why your *ChatGPT* prompts keep failing and what the pros actually do"   # 12 Wörter (Grenze MAX_WOERTER_TITEL)
TITEL_12_LANG = "Internationalization Differentiation *Troubleshooting* Characterization Internationalization Differentiation Troubleshooting Characterization Internationalization Differentiation Troubleshooting Characterization"   # 12 lange Wörter
TITEL_KURZ_LANGWORT = "Internationalization *Troubleshooting* fixes"       # kurz: 3 Wörter, Wort breiter als große Stufe
TITEL_KURZ = "Fix *this* prompt"
GRENZFAELLE = [   # (Szenen, Bildtext der Szenen 2.., Titel, hooktext); bei kurz hat Szene 1 die ersten 4 Wörter (Regel von pruefe_drehbuch)
    (7, KURZE_WOERTER, TITEL_NORMAL, None), (7, KURZE_WOERTER, TITEL_KURZ, "kurz"), (7, KURZE_WOERTER, TITEL_DREI, None),
    (7, LANGE_WOERTER, TITEL_NORMAL, None), (7, LANGE_WOERTER, TITEL_KURZ, "kurz"), (7, LANGE_WOERTER, TITEL_KURZ_LANGWORT, "kurz"),
    (5, ZWOELF, TITEL_KURZ, "kurz"), (6, ZWOELF, TITEL_KURZ, "kurz"), (7, ZWOELF, TITEL_KURZ, "kurz"),
    (5, ZWOELF, TITEL_NORMAL, None), (6, ZWOELF, TITEL_NORMAL, None), (7, ZWOELF, TITEL_NORMAL, None),
    (7, ZWOELF, TITEL_DREI, None), (4, LANGE_WOERTER, TITEL_KURZ, "kurz"), (4, ZWOELF, TITEL_12, None),
    (7, ZWOELF, TITEL_12, None), (7, KURZE_WOERTER, TITEL_12, None), (7, LANGE_WOERTER, TITEL_12_LANG, None), (7, KURZE_WOERTER, TITEL_KURZ_LANGWORT, "kurz"),
]
HARTESTER = GRENZFAELLE[1]   # 7 Szenen, 88 Zeichen, hooktext kurz: höchster Titel und höchste Karte


def _drehbuch_grenz(n, bildtext, titel, hooktext):
    d = texte.beispiel_drehbuch("B")
    d.update(kategorie="PROMPTS", serie="Serie", handle="@x", titel_hook=titel)
    d["szenen"] = [dict(d["szenen"][0], bildtext=bildtext) for _ in range(n)]
    if hooktext == "kurz":
        d["szenen"][0]["bildtext"] = " ".join(bildtext.replace("*", "").split()[:4])
    pruef = dict(d, szenen=d["szenen"] + [d["szenen"][-1]] * max(0, texte.MIN_SZENEN - n))   # Validator verlangt >= 5 Szenen, der Grenzfall betrifft nur die Karte
    fehler = [x for x in texte.pruefe_drehbuch(pruef, "B", hooktext=hooktext) if any(k in x for k in ("bildtext", "titel", "szenen", "liste"))]
    assert not fehler, fehler                         # Eingabe ist ein gültiges Drehbuch
    return d


def _segs_grenz(fall, hook_woerter=True):
    segs = reel.segmente_aus(_drehbuch_grenz(*fall))
    for i, sg in enumerate(segs):
        sg.update(start=i * 5.0, dauer=5.0, woerter=[])
    if hook_woerter:
        segs[0]["woerter"] = [("Newer", 0.12, 0.4), ("Claude", 0.4, 0.8), ("models", 0.8, 1.2), ("need", 1.3, 1.6), ("fewer.", 1.6, 2.0)]
    return segs


def _renderer_grenz(design, variante, fall, woerter=True):
    ds = reel.lade_designs(lade_config())
    return reel.Renderer("B", _segs_grenz(fall, woerter), 40 + 5 * fall[0], ds[design], untertitel=variante, hooktext=fall[3])


def _id(f):
    return f"{f[0]}x{len(f[1])}-{f[3]}-{len(f[2])}"


@pytest.mark.parametrize("fall", GRENZFAELLE, ids=_id)
@pytest.mark.parametrize("design", ["standard", "kontrast"])
@pytest.mark.parametrize("variante", ["gruppe", "zeile"])
def test_f1_karte_endet_spaetestens_bei_grenze(design, variante, fall):
    r = _renderer_grenz(design, variante, fall)
    seg = r.segs[0]
    assert seg["karte_unten"] <= reel.KARTE_ENDE_MAX
    assert seg["titel_oben"] >= reel.TITEL_OBEN_MIN


@pytest.mark.parametrize("fall", [GRENZFAELLE[1], GRENZFAELLE[5], GRENZFAELLE[8], GRENZFAELLE[11], GRENZFAELLE[12], GRENZFAELLE[17]], ids=_id)
@pytest.mark.parametrize("design", ["standard", "glow"])
@pytest.mark.parametrize("variante", ["gruppe", "zeile"])
def test_f1_untertitel_unter_der_karte_im_grenzfall(design, variante, fall):
    mit, ohne = _renderer_grenz(design, variante, fall), _renderer_grenz(design, variante, fall, woerter=False)
    a = np.asarray(mit.frame(1.5).convert("RGB")).astype(int)
    b = np.asarray(ohne.frame(1.5).convert("RGB")).astype(int)
    ys = np.flatnonzero((np.abs(a - b).sum(axis=2) > 90).any(axis=1))
    assert ys.size, "Untertitel im Intro nicht sichtbar"
    assert ys.max() < SICHER_UNTEN
    if design == "glow":
        assert ys.min() >= 1100
    else:
        assert ys.min() > mit.segs[0]["karte_unten"]


@pytest.mark.parametrize("fall", [HARTESTER, GRENZFAELLE[11], GRENZFAELLE[15]], ids=_id)
def test_f1_sichtbare_karten_unterkante_im_frame(fall):
    """Misst im gerenderten Frame (ohne Untertitel) gegen den Hintergrund: unterste sichtbare Pixelzeile der Karte (Abweichung > 90) <= 1420."""
    r = _renderer_grenz("standard", "zeile", fall, woerter=False)
    a = np.asarray(r.frame(1.5).convert("RGB")).astype(int)
    g = np.asarray(r._grund(1.5).convert("RGB")).astype(int)
    ink = np.flatnonzero((np.abs(a - g).sum(axis=2) > 90).any(axis=1))
    ink = ink[ink > 330]                              # Kategorie/Serie oben ausgenommen
    assert ink.size and ink.min() >= reel.TITEL_OBEN_MIN
    assert ink.max() <= reel.KARTE_ENDE_MAX
    assert ink.max() >= r.segs[0]["karte_unten"] - 3  # gemessen == berechnet


def test_f1_titel_hook_grenze_in_pruefe_drehbuch():
    d = texte.beispiel_drehbuch("B")
    d["titel_hook"] = " ".join(["word"] * texte.MAX_WOERTER_TITEL)
    assert not [x for x in texte.pruefe_drehbuch(d, "B") if "titel_hook" in x]
    d["titel_hook"] = " ".join(["word"] * (texte.MAX_WOERTER_TITEL + 1))
    assert any("titel_hook über" in x for x in texte.pruefe_drehbuch(d, "B"))


# Höhen aus `git show 0a698af^:autopilot/reel.py` (vor dem Hook-Fix) gemessen: ohne min_txt bleibt die Schrumpf-Schrittfolge byte-gleich (Karussell, Inhaltsliste)
_PTS = {"a": ["Give the model one clear goal before you ask for anything else please"] * 4,
        "c": ["Paste your messy notes and ask Claude to turn them into a checklist"] * 3,
        "d": ["Prompt tips to *try* today and then test"] * 6}
@pytest.mark.parametrize("args,hmax,pts,hoehe", [
    ((90, 64, 99), 300, "d", 572), ((90, 64, 99), 300, "a", 508), ((90, 64, 2), 620, "d", 650), ((90, 64, 2), 620, "c", 710),
    ((68, 48, 3), 620, "d", 668), ((52, 42, 99), 470, "d", 542), ((52, 42, 99), 470, "c", 524)])
def test_liste_karte_ohne_min_txt_wie_vor_dem_fix(args, hmax, pts, hoehe):
    assert reel.liste_karte(_PTS[pts], *args, hmax=hmax).size[1] == hoehe
