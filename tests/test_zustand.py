"""R4 Zustands-Animator (autopilot/zustand.py): Schema, Prüfung (Faktentreue), Zeichnen hell/glow, Trigger-Wirkung, Format-Wahl."""
import time

import pytest
from PIL import Image, ImageChops

from autopilot import beat, reel, texte, zustand
from autopilot.konfig import lade_config

SPRECH = ["A prompt of 1,000 words, one word breaks it. Ten tries are enough.",
          "You think a thousand checks? Cut it in half and 500 words are gone, 1 try used.",
          "Smallest case: four words need only two tries, since each try halves the field.",
          "Ten tries find the culprit: two to the tenth is 1,024, then bisection steps one by one."]


def beispiel(zustaende):
    szenen = [{"bildtext": f"Step *{i + 1}*", "sprechertext": SPRECH[i % 4], "zustand": z} for i, z in enumerate(zustaende)]
    return {"stil": "A", "thema_id": "t", "hook": "One word breaks it.", "titel_hook": "1 word breaks the prompt", "szenen": szenen,
            "kategorie": "PROMPTS", "serie": "S", "handle": "@x"}


ZUSTAENDE = [
    {"typ": "raster", "trigger": "breaks", "hud": [{"label": "WORDS", "wert": 1000}, {"label": "TRIES", "wert": 0}],
     "anzahl": 1000, "markiert": 1, "verworfen_anteil": 0.5},
    {"typ": "zaehler", "trigger": "half", "label": "words left", "von": 1000, "bis": 500, "hud": [{"label": "TRIES", "wert": 1}]},
    {"typ": "balken", "trigger": "two", "items": [{"label": "linear", "wert": 1000}, {"label": "bisection", "wert": 10}]},
    {"typ": "fluss", "trigger": "bisection", "knoten": ["1,000 words", "500", "250", "found"]},
]
ZUSTAENDE_2 = [
    {"typ": "zeile", "trigger": "breaks", "vorher": "1,000 checks needed", "streichen": ["1,000", "checks"], "nachher": "10 tries"},
    {"typ": "score", "trigger": "half", "label": "TRIES", "vorher": 1000, "nachher": 10, "einheit": "x", "hud": [{"label": "TRIES", "wert": 10}]},
]


def renderer(zustaende, design="standard"):
    d = beispiel(zustaende)
    segs = reel.segmente_aus(d)
    t = 0.0
    for i, sg in enumerate(segs):
        sg["start"], sg["dauer"] = t, 6.0
        sg["woerter"] = reel.wortzeiten(sg["sprech"], t, 6.0) if sg["art"] == "inhalt" else []
        t += 6.0
    ds = reel.lade_designs(lade_config())
    if design == "glow":
        ds["glow"] = dict(ds["standard"], look="glow", akzent="#FF8A3D")
    return reel.Renderer("A", segs, t, ds[design]), segs


def test_schema_form():
    z = zustand.SCHEMA["zustand"]
    assert set(zustand.SCHEMA) == {"zustand"} and z["type"] == "object"
    assert z["properties"]["typ"]["enum"] == ["zaehler", "raster", "balken", "zeile", "fluss", "score"]
    assert z["properties"]["hud"]["maxItems"] == 2 and z["required"] == ["typ", "trigger"]
    assert texte.drehbuch_schema("A", "R4")["properties"]["szenen"]["items"]["properties"]["zustand"] == z


def test_pruefe_verwirft_erfundene_zahl_behaelt_belegte():
    d = beispiel([ZUSTAENDE[1], {"typ": "zaehler", "trigger": "half", "label": "x", "von": 1000, "bis": 777}])
    zustand.pruefe(d, {"fakten": "nothing"})
    assert "zustand" in d["szenen"][0] and "zustand" not in d["szenen"][1]


def test_pruefe_fakten_zahlwort_und_ungueltig():
    d = beispiel([{"typ": "balken", "trigger": "two", "items": [{"label": "a", "wert": 42}, {"label": "b", "wert": 10}]},
                  {"typ": "quatsch"}, {"typ": "raster", "trigger": "x", "anzahl": 1000, "markiert": 99, "verworfen_anteil": 0.5},
                  {"typ": "zeile", "trigger": "zzz", "vorher": "a b", "streichen": ["c"], "nachher": "d"}])
    zustand.pruefe(d, {"fakten": "The answer is 42 here."})
    assert "zustand" in d["szenen"][0] and all("zustand" not in s for s in d["szenen"][1:])
    d2 = beispiel([dict(ZUSTAENDE[1], trigger="nichtda", bis=10, hud=[])])
    zustand.pruefe(d2, None)
    assert "trigger" not in d2["szenen"][0]["zustand"]
    zustand.pruefe({"szenen": "kaputt"}, None)   # nie Exception


def test_zahlen_normalisierung():
    assert {1000.0, 10.0} <= zustand.zahlen_in("1,000 words, ten tries") and 1000.0 in zustand.zahlen_in("a thousand")
    assert 2500.0 in zustand.zahlen_in("2.5k") and 1.5 in zustand.zahlen_in("1.5")


@pytest.mark.parametrize("design", ["standard", "glow"])
def test_zeichnen_alle_typen_und_trigger_wirkt(design):
    r, segs = renderer(ZUSTAENDE + ZUSTAENDE_2[:0], design)
    r2, segs2 = renderer(ZUSTAENDE_2, design)
    for rr, ss in ((r, segs), (r2, segs2)):
        for s in ss:
            if not s.get("zustand"):
                continue
            tt = next(a for w, a, _ in s["woerter"] if zustand._wort(w) == zustand._wort(s["zustand"]["trigger"]))
            vor = rr.frame(tt - 0.05)
            nach = rr.frame(tt + 2.5)
            assert not s.get("beat_fehler"), s["zustand"]["typ"]
            assert ImageChops.difference(vor.convert("RGB").crop((0, 450, 1080, 1060)), nach.convert("RGB").crop((0, 450, 1080, 1060))).getbbox(), s["zustand"]["typ"]
            # Bereich unter 1520 bleibt frei von Zustand (gleich mit anderer Szenenzeit nur Untertitel/Balken: hier nur Größe)
            assert vor.size == (1080, 1920)


def test_zeichne_ohne_zustand_false():
    r, segs = renderer(ZUSTAENDE)
    assert zustand.zeichne(Image.new("RGBA", (1080, 1920)), {"art": "inhalt"}, 0.1, 0.1, r) is False
    assert zustand.zeichne(Image.new("RGBA", (1080, 1920)), {"zustand": {"typ": "x"}}, 0.1, 0.1, r) is False


def test_hud_startwert_der_vorigen_szene():
    r, segs = renderer(ZUSTAENDE)
    a = r.frame(segs[2]["start"] + 0.12).convert("RGB").crop((300, 290, 560, 430))
    b = r.frame(segs[2]["start"] + 1.0).convert("RGB").crop((300, 290, 560, 430))
    assert ImageChops.difference(a, b).getbbox()   # Zähler tweent von Vorwert (TRIES 0) auf 1


def test_leistung_ms_pro_frame():
    for design in ("standard", "glow"):
        r, segs = renderer(ZUSTAENDE + ZUSTAENDE_2, design)
        s0 = segs[1]
        ts = [s0["start"] + 0.2 + i * 0.07 for i in range(60)]
        r.frame(ts[0])
        t0 = time.perf_counter()
        for t in ts:
            r.frame(t)
        assert (time.perf_counter() - t0) / len(ts) < 0.15   # grobe Obergrenze inkl. Grund/Untertitel; Zustand selbst siehe zustand-Bench


def test_waehle_format_r4():
    cfg = lade_config()
    folge = [texte.waehle_format(cfg, "reel", n) for n in range(3)]
    assert "R4" in folge and "R4" in texte.FORMAT_ANWEISUNG
    assert texte.waehle_format({"format_anteile": {"reel": {"R4": 1}}}, "reel", 0) == "R4"
