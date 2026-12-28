"""Die Bildunterkante trifft in jedem Set auf Boden: Sehstrahlen der unteren Ecken und der unteren Mitte gegen die Bodenflaechen
der Kulissen, ohne Blender."""
import math
from types import SimpleNamespace

import pytest

from .stadt_attrappe import laufe
from .test_stadt_nebel import stadt, stadt_sets

FIGS = ("mayor", "shopkeeper", "mum", "teacher")   # die groessten: sie schieben die Kamera am weitesten zurueck
WEGE = {"street": ("#8F93A6", "#D8D2C8", "#C4A98A"), "house_front": ("#C4A98A",), "house_front_einsam": ("#B79468",),
        "forest_edge": ("#B79468",), "square": ("#C4A98A",)}   # Strasse, Gehweg, Pflaster: auch sie enden nie im Bild
WELTEN = (*stadt.SETS, "house_front_einsam")


def fig(wer, k=0):
    return {"id": wer, "ausdruck": "neutral", "aktion": "idle", "platz": ("links", "rechts", "hinten", "mitte")[k]}


def szene(welt, figuren, kamera, **kw):
    einsam = {"einsam": True} if welt == "house_front_einsam" else {}
    return {"set": "house_front" if einsam else welt, "zeit": "nacht", "figuren": figuren, "menge": False, "requisiten": [],
            "kamera": kamera, "sprecher": None, **einsam, **kw}


def szenen(welt):
    out = []
    for kam in stadt.KAMERAS:
        for n in range(5):
            out.append(szene(welt, [fig(w, k) for k, w in enumerate(FIGS[:n])], kam))
            if n >= 3 and kam != "detail":
                out.append(szene(welt, [fig(w, k) for k, w in enumerate(FIGS[:n])], kam, reihe=True))
        out.append(szene(welt, [fig("giant")], kam))
        out.append(szene(welt, [fig("giant"), fig("pup_a", 1), fig("pup_b", 2)], kam))
        out.append(szene(welt, [fig("pup_a")], kam, requisiten=["letter"], aufschrift={"letter": "A"}))
        for r in ("door_open", "sofa", "key"):
            out.append(szene(welt, [fig("pup_a")], kam, requisiten=[r]))
            out.append(szene(welt, [], kam, requisiten=[r]))
    if welt.startswith("house_front"):
        for kam in stadt.UMRISS_KAMERAS:
            for wer in ("bruno", "mayor", "giant"):
                zweit = [] if wer == "giant" else [fig("mum", 1)]
                out.append(szene(welt, [fig(wer), *zweit], kam, umriss=wer, requisiten=["door_open"]))
    out = [s for s in out if _gueltig(s)]
    return out


def _gueltig(s):
    try:
        stadt.normalisiere(s)
    except ValueError:
        return False
    return True


def flaechen(monkeypatch, welt, bauer=None):
    """Die flachen Kaesten der echten Kulisse: [(x0, x1, y0, y1, Oberkante, Farbe)]."""
    teile = []

    def obj(me, pos, *a, **k):
        if me and me[0] == "q":
            (sx, sy, sz), farbe = me[1], me[3]
            oben = pos[2] + sz / 2
            if sz <= 0.35 and min(sx, sy) >= 0.2 and max(sx, sy) >= 1 and (-0.2 <= oben <= 0.15 or welt == "hilltop" and oben < -3):
                teile.append((pos[0] - sx / 2, pos[0] + sx / 2, pos[1] - sy / 2, pos[1] + sy / 2, oben, farbe))
        return SimpleNamespace()
    monkeypatch.setattr(stadt_sets, "_obj", obj)
    monkeypatch.setattr(stadt_sets, "_mesh", lambda key, *a, **k: key)
    for name in ("strang", "punktlicht", "kette"):
        monkeypatch.setattr(stadt_sets, name, lambda *a, **k: None)
    (bauer or (stadt_sets.set_house_front_einsam if welt == "house_front_einsam" else stadt_sets.SET_BAUER[welt]))()
    monkeypatch.undo()
    return teile


def strahlen(cp, ziel, linse, ziel_f):
    """Umkehrung von stadt.bildpunkt fuer die untere Bildkante: linke Ecke, Mitte, rechte Ecke."""
    f = [z - c for z, c in zip(ziel, cp)]
    f = [x / math.hypot(*f) for x in f]
    q = math.hypot(f[0], f[1])
    r = (f[1] / q, -f[0] / q, 0.0)
    o = (r[1] * f[2], -r[0] * f[2], r[0] * f[1] - r[1] * f[0])
    for x in (0.0, 0.5, 1.0):
        quer, hoch = (x - 0.5) * stadt.BREITE * 36.0 / linse, (ziel_f - 1.0) * 36.0 / linse
        d = [a + quer * b + hoch * c for a, b, c in zip(f, r, o)]
        assert stadt.bildpunkt(cp, ziel, linse, ziel_f, [c + a for c, a in zip(cp, d)]) == pytest.approx((x, 1.0))
        yield d


def treffer(welt, teile, cp, d):
    """(Punkt, Farben der Flaechen dort), an dem der Strahl endet: auf Boden vorn, oder er ist an der hinteren Linie noch ueber
    dem Boden und endet dort an der Kulisse (Rueckwand, Haeuser, Huegel). None: Hintergrundfarbe unter dem Boden."""
    hinten = 3.5 if welt in stadt_sets.INNEN else 8.0
    if d[1] > 0:
        p = [c + a * (hinten - cp[1]) / d[1] for c, a in zip(cp, d)]
        if p[2] > 0 and (welt not in stadt_sets.INNEN or abs(p[0]) <= 4.6):
            return p, {"kulisse"}
    if d[2] >= 0:
        return None
    if welt == "hilltop":   # die Kuppe: oben eben, am Hang schrittweise
        ende = (-5.0 - cp[2]) / d[2]
        for k in range(1, 3001):
            p = [c + a * ende * k / 3000 for c, a in zip(cp, d)]
            if math.hypot(p[0], p[1] - 2) <= 9 and p[2] <= stadt_sets.huegel_hoehe(p[0], p[1]):
                return p, {"kuppe"}
    for oben in sorted({t[4] for t in teile}, reverse=True):
        p = [c + a * (oben - cp[2]) / d[2] for c, a in zip(cp, d)]
        dort = {t[5] for t in teile if t[0] <= p[0] <= t[1] and t[2] <= p[1] <= t[3] and abs(t[4] - oben) < 1e-9}
        if dort:
            return p, dort
    return None


def pruefe(welt, teile, kameras):
    """kameras = [(Name, cp, ziel, linse, ziel_f)]. Rueckgabe: vorderster getroffener Punkt (y)."""
    fehlt, vorn = [], 0.0
    for name, cp, ziel, linse, ziel_f in kameras:
        for d in strahlen(cp, ziel, linse, ziel_f):
            t = treffer(welt, teile, cp, d)
            if t is None:
                fehlt.append((name, tuple(round(c, 1) for c in cp), tuple(round(a, 2) for a in d)))
            else:
                vorn = min(vorn, t[0][1])
    assert not fehlt, (welt, len(fehlt), fehlt[:6])
    return vorn


def wege_reichen(welt, teile, vorn):
    for farbe in WEGE.get(welt, ()):
        ende = min(t[2] for t in teile if t[5] == farbe)
        assert ende <= vorn, (welt, farbe, "endet bei", ende, "im Bild bis", vorn)


@pytest.mark.parametrize("welt", WELTEN)
def test_bildunterkante_trifft_boden(monkeypatch, welt):
    teile = flaechen(monkeypatch, welt)
    liste, kameras, varianten = szenen(welt), [], stadt.VARIANTEN
    for tempo in (None, {"max_s": 2.6, "erster_s": 1.4, "fahrt": 1.0, "ruhe": 1.0}):
        for k, v in enumerate(varianten[1:5]):   # die groessten Zusaetze nach beiden Seiten, hoch und tief
            monkeypatch.setattr(stadt, "VARIANTEN", (v,))   # jede Szene mit jedem Winkelzusatz
            dauer, fps = (6, 1) if tempo else (2, 1)
            job = {"art": "stadt", "fps": fps, "dauer": float(dauer * len(liste)), "frames": dauer * len(liste) * fps,
                   "segs": [{"start": float(i * dauer), "szene": s} for i, s in enumerate(liste)], **({"tempo": tempo} if tempo else {})}
            for nr, b in laufe(stadt, monkeypatch, job).items():
                s = liste[min(len(liste) - 1, nr // dauer)]
                name = (s["kamera"], [f["id"] for f in s["figuren"]], s["requisiten"], s.get("reihe", False), k, nr)
                cp = b["kamera"]
                ox = 200.0 * round(cp[0] / 200.0)
                cp = (cp[0] - ox, cp[1], cp[2])
                kameras.append((name, cp, tuple(a + c for a, c in zip(cp, b["blick"])), b["linse"], b["ziel_f"]))
    for name, (ziel, hoehe, linse, kam_h, ziel_f, gier) in stadt.AUSSCHNITT.items():   # eigene Kamera der Handlungen
        for h in (0.88, 1.12):
            kameras.append((name, stadt.kamera_ort(ziel, hoehe * h, linse, kam_h, gier), ziel, linse, ziel_f))
    wege_reichen(welt, teile, pruefe(welt, teile, kameras))


@pytest.mark.parametrize("winkel", stadt.AUFSICHT_WINKEL)
@pytest.mark.parametrize("fenster", [False, True])
def test_aufsicht_trifft_boden(monkeypatch, winkel, fenster):
    teile = flaechen(monkeypatch, "square") + flaechen(monkeypatch, "square", stadt_sets.aufsicht_kulisse)
    a = stadt.aufsicht({"winkel": winkel, "fenster_offen": fenster})
    pruefe("square", teile, [("above", stadt.kamera_ort(a["ziel"], a["hoehe"], a["linse"], a["kam_h"], 0.0), a["ziel"], a["linse"], a["ziel_f"])])


@pytest.mark.parametrize("welt", ["square", "street", "house_front", "forest_edge"])
def test_pflaster_laeuft_ohne_bruch_nach_vorn(monkeypatch, welt):
    """Am Uebergang teilen sich beide Pflaster die Ecken: jede vordere Platte trifft hinten auf die Fuge der naechsten."""
    teile, echt = [], stadt_sets.pflaster

    def pflaster(*a, **k):
        reihe = echt(*a, **k)
        teile.append((a[2] if len(a) > 2 else k["bereich"], a[3], k.get("anschluss"), reihe))
        return reihe
    monkeypatch.setattr(stadt_sets, "pflaster", pflaster)
    platten = []
    monkeypatch.setattr(stadt_sets, "flaeche", lambda pts, fl, *a, **k: platten.append(pts) if k.get("key", ("",))[0] == "pflaster" else None)
    flaechen(monkeypatch, welt)
    (hinten, zelle, _, reihe), (vorn, _, anschluss, _) = teile
    assert sorted(anschluss.values()) == sorted(reihe) and vorn[3] == hinten[2]
    for i, ecke in anschluss.items():   # gleiche Spalte in beiden Pflastern
        assert abs(vorn[0] + i * zelle - ecke[0]) <= 0.26 * zelle and abs(ecke[1] - hinten[2]) <= 0.26 * zelle
    mitte = [sum(p[0] for p in q) / 4 for q in (platten[0][n:n + 4] for n in range(0, len(platten[0]), 4)) if min(p[1] for p in q) < hinten[2] + 0.3 * zelle]
    davor = [sum(p[0] for p in q) / 4 for q in (platten[1][n:n + 4] for n in range(0, len(platten[1]), 4)) if max(p[1] for p in q) > hinten[2] - 0.35 * zelle]
    assert mitte and all(min(abs(m - d) for d in davor) < 0.3 * zelle for m in mitte)
