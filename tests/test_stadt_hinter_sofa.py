"""Szenenfeld `hinter_sofa` (eine kleine Figur versteckt sich, nur Ohren und Stirn schauen ueber die Lehne) ohne Blender."""
import json
import re

import pytest

from .stadt_attrappe import bildort
from .test_stadt_figuren_neu import WELT, Teil, bild, fig, film
from .test_stadt_im_bett import echte_figuren, punkte, stelle, stumm, unter
from .test_stadt_nebel import stadt

import stadt_figuren  # noqa: E402  (Pfad setzt test_stadt_nebel)
import stadt_sets  # noqa: E402

from autopilot import stadt_story  # noqa: E402


def versteckt(wer="pup_a", andere=(), **kw):
    figuren = [fig(wer)] + [fig(n, p) for n, p in zip(andere, ("links", "rechts"))]
    return bild(**{"figuren": figuren, "set": "kitchen", "zeit": "abend", "kamera": "medium", "requisiten": ["sofa"], "sprecher": None,
                   "hinter_sofa": wer, **kw})


@pytest.mark.parametrize("kw", [
    {"requisiten": []}, {"requisiten": ["lantern"]}, {"set": "square"}, {"set": "house_front"}, {"requisiten": ["sofa", "door_closed"]},
    {"requisiten": ["sofa", "door_open"]}, {"requisiten": ["sofa", "mirror"]}, {"sprecher": "pup_a"}, {"hinter_sofa": "mum"},
    {"hinter_sofa": "nobody"}, {"hinter_sofa": None}, {"figuren": [fig("mum")], "hinter_sofa": "mum"},
    *({"figuren": [fig("pup_a", aktion=a)]} for a in ("talk", "walk", "hold", "turn_away", "look_down")),
    *({"kamera": k} for k in ("close", "high", "detail", "over_shoulder", "tracking", "above")),
    {"figuren": [fig("pup_a"), fig("mum"), fig("max"), fig("emma")]}, {"figuren": [fig("pup_a"), fig("mum", aktion="walk")]},
    {"figuren": [fig("pup_a"), fig("mum")], "zuletzt": "mum"}, {"figuren": [fig("pup_a"), fig("mum"), fig("max")], "reihe": True},
    {"menge": True}, {"im_bett": "pup_a"}, {"handlungen": [{"art": "husten", "wer": "pup_a", "t0": 1.0, "t1": 2.0}]}])
def test_abgelehnt(kw):
    s = {**versteckt(), **kw}
    with pytest.raises(ValueError):
        stadt.normalisiere(s)
    fehler = stadt_story._pruefe_szene(3, s, WELT)
    assert any(f.startswith("szene 3: ") and re.search("hinter_sofa|im_bett", f) for f in fehler), fehler


@pytest.mark.parametrize("wer,kw", [("mum", {}), ("pup_a", {"requisiten": []}), ("pup_a", {"requisiten": ["sofa", "door_open"]}),
                                    ("pup_a", {"sprecher": "pup_a"})])
def test_grund_ist_genannt(wer, kw):
    with pytest.raises(ValueError, match="^hinter_sofa: "):
        stadt.normalisiere(versteckt(wer, **kw))


@pytest.mark.parametrize("kw", [{}, {"wer": "bruno"}, {"wer": "pup_b", "kamera": "low"}, {"andere": ["mum", "max"], "sprecher": "mum"},
                                {"andere": ["mayor"], "weit": True}, {"requisiten": ["sofa", "lantern"]}])
def test_erlaubt(kw):
    s = versteckt(**kw)
    out = stadt.normalisiere(s)
    assert out["hinter_sofa"] == s["hinter_sofa"] and stadt.sitzer(out) is None
    assert stadt_story._pruefe_szene(1, {**s, "satz": "a b"}, WELT) == []


def test_autor_kennt_das_feld_nicht_probe_schon():
    assert "hinter_sofa" not in stadt.normalisiere(bild([fig("pup_a")], set="kitchen", requisiten=["sofa"]))
    for serie, linie in (("town", "A"), ("emma", "E")):
        prompt = json.dumps(stadt_story._prompt(WELT, stadt_story._plane(linie, [], WELT), []))
        assert not re.search(r"\bhinter_sofa\b", prompt + json.dumps(stadt_story.folge_schema(WELT, serie)))
    from probe import bildton_job
    assert "hinter_sofa" in bildton_job.SZENE_FELDER


def lehne(monkeypatch):
    """Rueckenlehne aus req_sofa am Platz des Sofas: (y vorn, y hinten, Oberkante, halbe Breite)."""
    kaesten = []
    with monkeypatch.context() as m:
        m.setattr(stadt_sets, "kasten", lambda ort, groesse, *a, **k: kaesten.append((ort, groesse)))
        stadt_sets.req_sofa()
    (x, y, z), (b, t, h) = max(kaesten, key=lambda k: k[0][2] + k[1][2] / 2)
    return stadt.SOFA_Y + y - t / 2, stadt.SOFA_Y + y + t / 2, z + h / 2, b / 2


def sichtbar(cam, p, sofa):
    """Ueber die Lehne hinweg zu sehen: der Strahl Kamera-Punkt liegt an Vorder- und Rueckkante darueber."""
    vorn, hinten, oben, _ = sofa
    return p[1] <= hinten or min(cam[2] + (p[2] - cam[2]) * (y - cam[1]) / (p[1] - cam[1]) for y in (vorn, hinten)) > oben


@pytest.mark.parametrize("andere", [(), ("mum",), ("mayor", "max")])
@pytest.mark.parametrize("kamera", ["wide", "medium", "low"])
@pytest.mark.parametrize("wer", ["pup_a", "pup_b", "bruno"])
def test_nur_ohren_und_stirn_ueber_der_lehne(monkeypatch, wer, kamera, andere):
    teile, gebaut = echte_figuren(monkeypatch)
    sofa = lehne(monkeypatch)
    assert sofa[:3] == pytest.approx((*stadt.SOFA_LEHNE, stadt.SOFA_OBEN))
    *_, bilder = film(monkeypatch, [versteckt(wer, andere, kamera=kamera, sprecher=andere[0] if andere else None)], leute=stadt_figuren)
    f = gebaut[wer]
    for b in bilder.values():
        cam, halter = b["kamera"], b["orte"]["fig_" + wer]
        assert b["orte"]["req_sofa"][0][1] == pytest.approx(stadt.SOFA_Y)

        def welt(q, teil):
            o = teil
            while isinstance(o, Teil):
                q, o = stelle(q, o.location, o.rotation_euler, o.scale), o.parent
            return stelle(q, *halter)
        nase, mund = welt((0, -0.652, 0.385), f["kopf"]), welt((0, -0.6, 0.2), f["kopf"])
        augen = [welt((s * 0.255, -0.5, 0.6), f["kopf"]) for s in (-1, 1)]
        assert not any(sichtbar(cam, p, sofa) for p in (nase, mund, *augen)), (nase, augen)
        spitzen = []
        for ohr, _, _ in f["ohren"]:
            p = [q for t in teile if unter(t, [ohr]) and hasattr(t, "achsen") for q in punkte(t, halter)]
            spitzen.append(max(p, key=lambda q: q[2]))
        if f["p"]["ohren"] in ("schlapp", "lang"):   # genau ein Haengeohr steht hoch, das andere haengt
            assert spitzen.pop()[2] < spitzen[0][2] - 0.2
        for p in spitzen:
            assert p[2] > sofa[2] + 0.15 and sichtbar(cam, p, sofa), p
            x, y = bildort(stadt, b, p)
            assert 0.02 < x < 0.98 and stadt.GESICHT_OBEN < y < 0.9, (x, y)
            for n in andere:   # niemand davor
                o = b["orte"]["fig_" + n]
                a = [bildort(stadt, b, q) for t in teile if unter(t, [gebaut[n]["wurzel"]]) and hasattr(t, "achsen") for q in punkte(t, o)]
                assert not (min(q[0] for q in a) < x < max(q[0] for q in a) and min(q[1] for q in a) < y), (n, x, y)
        alle = [q for t in teile if unter(t, [f["wurzel"]]) and hasattr(t, "achsen") and not t.hide_render for q in punkte(t, halter)]
        tief = [q for q in alle if q[2] < sofa[2] and abs(q[0]) < sofa[3]]
        assert min(q[1] for q in tief) > sofa[1], min(q[1] for q in tief)   # nichts sticht durch die Lehne
        links, rechts = (bildort(stadt, b, (q * sofa[3], sofa[0], sofa[2]))[0] for q in (-1, 1))
        assert 0.0 <= links and rechts <= 1.0 and (andere or rechts - links > 0.6), (links, rechts)


def test_ohren_danach_wieder_unten(monkeypatch):
    teile, gebaut = echte_figuren(monkeypatch)
    normal = versteckt()
    del normal["hinter_sofa"]
    stand = []
    *_, bilder = film(monkeypatch, [versteckt(), normal], tempo=False, leute=stadt_figuren)
    for ohr, sitz, sx in gebaut["pup_a"]["ohren"]:
        assert abs(ohr.rotation_euler[1] - sitz[1]) < 0.3   # letztes Bild: Szene ohne Feld
    assert bilder[max(bilder)]["orte"]["fig_pup_a"][0][2] >= 0.0 > bilder[0]["orte"]["fig_pup_a"][0][2]


def test_keine_schnitte_und_niemand_sitzt(monkeypatch):
    *_, bilder = film(monkeypatch, [versteckt(andere=["mum"], sprecher="mum")], sekunden=8.0, leute=stumm())
    linsen = [b["linse"] for b in bilder.values()]
    assert max(linsen) <= min(linsen) * 1.1
    assert all(b["orte"]["fig_mum"][0][2] == 0.0 for b in bilder.values())
