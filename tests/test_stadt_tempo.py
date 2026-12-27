"""Tempo-Paket der Serie: mehrere Einstellungen je Szene, Kamerafahrt, Ruhebewegung, Sprechtempo und Pausen (config.stadt.tempo)."""
import copy
import json
import math
import sys
import wave
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

ORDNER = Path(__file__).resolve().parents[1] / "autopilot" / "dreid_blender"
sys.path.insert(0, str(ORDNER))
import stadt  # noqa: E402
import stadt_figuren  # noqa: E402
import stadt_sets  # noqa: E402

from autopilot import dreid, reel, stadt_stimme, stadt_vorrat  # noqa: E402
from autopilot.konfig import ROOT, lade_config  # noqa: E402

from .stadt_attrappe import bildort, koepfe, laufe  # noqa: E402

FOLGE = Path(__file__).parent / "fixtures" / "stadt_folge.json"
TEMPO = {"max_s": 2.6, "erster_s": 1.4, "fahrt": 1.0, "ruhe": 1.8}
FPS = 30


def fig(fid="bruno", aktion="idle", platz="mitte"):
    return {"id": fid, "ausdruck": "neutral", "aktion": aktion, "platz": platz}


def szene(*figuren, set="square", kamera="medium", **kw):
    return {"set": set, "zeit": "tag", "figuren": list(figuren), "requisiten": [], "kamera": kamera, "sprecher": None, **kw}


def auftrag(*teile, tempo=TEMPO, worte=True):
    """teile = (Szene oder None, Dauer); alle 0,3 s beginnt ein Wort."""
    segs, t = [], 0.0
    for s, d in teile:
        segs.append({"szene": s, "start": t, "dauer": d,
                     "woerter": [["w", t + 0.3 * k, t + 0.3 * k + 0.25] for k in range(int(d / 0.3))] if worte else []})
        t += d
    job = {"segs": segs, "dauer": t, "fps": FPS, "frames": int(round(t * FPS)), "engine": "EEVEE", "rms_hz": 60,
           "rms": [(i * 37 % 100) / 100 for i in range(int(t * 60))]}
    return {**job, "tempo": dict(tempo)} if tempo else job


def laengen(einst):
    return [e["t1"] - e["t0"] for e in einst]


# ---------- ohne Block: alles wie vorher ----------
@pytest.mark.parametrize("roh", (None, False, "x", 3, []))
def test_ohne_tempo_block_auftrag_und_szenen_wie_vorher(tmp_path, roh):
    cfg = lade_config(ROOT / "config.yaml")
    cfg["stadt"] = {k: v for k, v in cfg["stadt"].items() if k != "tempo"} | ({} if roh is None else {"tempo": roh})
    scfg = dreid.stadt_config(cfg)
    assert "tempo" not in scfg
    segs = [{"szene": szene(fig()), "start": 0.0, "dauer": 5.0, "woerter": []}]
    job = dreid.job_aus("stadt", segs, 5.0, tmp_path / "v.wav", None, scfg, tmp_path, "EEVEE", {})
    assert "tempo" not in job
    assert stadt.regie(job) == (stadt.szenen_liste(job), None)
    mit = dreid.job_aus("stadt", segs, 5.0, tmp_path / "v.wav", None, {**scfg, "tempo": dreid.tempo_werte({})}, tmp_path, "EEVEE", {})
    assert {k: v for k, v in mit.items() if k != "tempo"} == job


def test_ohne_tempo_kamera_wie_vor_dem_umbau(monkeypatch):
    """Werte aus der Fassung vor dem Tempo-Paket."""
    job = auftrag((szene(fig("bruno", "walk"), fig("mum", platz="rechts"), kamera="wide"), 3.0), (szene(fig(), set="bedroom", kamera="close"), 2.0),
                  tempo=None)
    bilder = laufe(stadt, monkeypatch, job)
    for nr, soll in ALT.items():
        b = bilder[nr]
        assert (*b["kamera"], *b["blick"], b["ziel_f"]) == pytest.approx(soll, abs=1e-6), nr


ALT = {0: (0.0, -7.6114601, 2.919, 0.0, 7.6114601, -1.5, 0.5432176),
       45: (0.1899499, -7.3525218, 2.9450227, -0.1507836, 7.3525218, -1.5260227, 0.5432176),
       120: (201.1561266, -5.2991132, 1.7200496, -1.1223534, 5.2991132, -0.1600496, 0.62)}


def test_config_werte_werden_geprueft():
    assert dreid.tempo_werte({"stimme": 5, "fahrt": "viel", "max_s": -1, "ruhe": True}) == {
        "max_s": 1.7, "erster_s": 1.4, "fahrt": 1.0, "ruhe": 1.8, "stimme": 1.2, "pause_max_s": 0.35}
    assert dreid.stadt_config(lade_config(ROOT / "config.yaml"))["tempo"]["max_s"] == 2.6


# ---------- Teilen ----------
def test_kurze_szene_bleibt_ganz_lange_wird_geteilt():
    _, e = stadt.regie(auftrag((szene(fig()), 0.9), (szene(fig("mum")), 7.0)))
    assert [x["szene"] for x in e].count(0) == 1 and [x["szene"] for x in e].count(1) >= 3
    assert max(laengen(e)) <= 2.6 and min(laengen(e)) >= 0.8


@pytest.mark.parametrize("worte", (True, False))
@pytest.mark.parametrize("d", (0.4, 0.9, 1.5, 1.7, 2.55, 2.61, 3.3, 5.2, 7.0, 11.3))
def test_schnitte_lueckenlos_in_den_grenzen_und_am_wortanfang(d, worte):
    job = auftrag((szene(fig()), 2.0), (szene(fig("mum")), d), worte=worte)
    _, e = stadt.regie(job)
    assert e[0]["t0"] == 0.0 and e[-1]["t1"] == pytest.approx(job["dauer"])
    assert all(a["t1"] == b["t0"] for a, b in zip(e, e[1:]))
    assert max(laengen(e)) <= 2.6 and min(laengen(e)) >= min(d, 0.8) - 1e-6
    if worte:
        anfaenge = [w[1] for s in job["segs"] for w in s["woerter"]]
        innen = [x["t0"] for x in e if x["t0"] not in (0.0, 2.0)]
        assert all(min(abs(t - w) for w in anfaenge) < 1e-3 for t in innen)


def test_erster_schnitt_frueh_und_ohne_figur_noch_frueher():
    _, e = stadt.regie(auftrag((szene(fig()), 4.0), (szene(fig("mum")), 3.0)))
    assert e[0]["t1"] <= 1.4 and e[0]["fokus"] == 0 and e[0]["h"] == min(x["h"] for x in e if x["szene"] == 0)
    _, e = stadt.regie(auftrag((szene(requisiten=["door_closed"]), 4.0), (szene(fig("mum")), 3.0)))
    assert 0.8 <= e[0]["t1"] <= 1.0


def test_schnitte_je_minute():
    _, e = stadt.regie(auftrag(*[(szene(fig("bruno" if i % 2 else "mum")), 2.4 + 0.3 * (i % 4)) for i in range(18)]))
    assert 28 <= 60 * (len(e) - 1) / e[-1]["t1"] <= 38


# ---------- gehaltene Szene, Naht, Figuren ----------
def test_szene_null_ohne_luecke_und_ohne_ruecksprung(monkeypatch):
    job = auftrag((szene(fig("bruno", "walk")), 3.0), (None, 1.5))
    szenen, e = stadt.regie(job)
    assert len(szenen) == 1 and e[-1]["t1"] == pytest.approx(4.5) and all(a["t1"] == b["t0"] for a, b in zip(e, e[1:]))
    bilder = laufe(stadt, monkeypatch, job)
    lt = [bilder[i]["bewegt"][0][1] for i in range(job["frames"])]
    assert lt == pytest.approx([i / FPS for i in range(job["frames"])])


def test_figur_steht_ueber_den_schnitt_still_nur_die_kamera_springt(monkeypatch):
    job = auftrag((szene(fig("bruno", "walk", "links"), fig("mum", platz="rechts"), requisiten=["bell"]), 7.0))
    _, e = stadt.regie(job)
    bilder = laufe(stadt, monkeypatch, job)
    schnitte = {math.ceil(x["t0"] * FPS - 1e-6) for x in e[1:]}
    for i in range(1, job["frames"]):
        for n, (ort, dreh, _) in bilder[i]["orte"].items():
            assert math.dist(ort, bilder[i - 1]["orte"][n][0]) < 0.05 and math.dist(dreh, bilder[i - 1]["orte"][n][1]) < 0.05
        weg = math.dist(bilder[i]["kamera"], bilder[i - 1]["kamera"])
        assert (weg > 0.5) if i in schnitte else (0.0005 < weg < 0.12), (i, weg)   # Fahrt in jedem Bild, nie ruckartig


def test_zwei_rechner_gleiche_bilder_an_der_naht(monkeypatch):
    job = auftrag((szene(fig("bruno", "talk"), fig("mum"), sprecher="bruno"), 5.0), (szene(fig("emma"), set="kitchen"), 4.0), (None, 4.4))
    ganz = laufe(stadt, monkeypatch, copy.deepcopy(job))
    for von, bis in ((0, 199), (200, 399)):
        teil = laufe(stadt, monkeypatch, {**copy.deepcopy(job), "von": von, "bis": bis})
        assert sorted(teil) == list(range(von, bis + 1))
        assert all(teil[i] == ganz[i] for i in teil)


# ---------- Kamera je Szenenart ----------
VIER = [fig("bruno"), fig("mayor", platz="rechts"), fig("teacher", platz="links"), fig("shopkeeper", platz="hinten")]
ARTEN = {
    "spiegel": szene(fig(), kamera="over_shoulder", requisiten=["mirror"], set="bedroom"),
    "schild_detail": szene(kamera="detail", requisiten=["letter"], aufschrift={"letter": "COME HOME"}, set="kitchen"),
    "schild_figur": szene(fig(aktion="hold"), requisiten=["collar"], aufschrift={"collar": "~DO NOT"}),
    "schild_brust": szene(fig(aktion="talk"), requisiten=["photo"], aufschrift={"photo": "ME"}, set="bedroom"),
    "schild_gruppe": szene(fig(aktion="hold"), fig("mum", platz="rechts"), requisiten=["bell"], aufschrift={"bell": "Q"}),
    "ohne_figur": szene(requisiten=["door_open"], kamera="wide", set="cellar"),
    "landschaft": szene(set="hilltop", kamera="wide"),
    "menge": szene(fig(), fig("mayor", "talk", "rechts"), menge=True, sprecher="mayor", kamera="wide"),
    "vier": szene(*VIER, set="school", menge=True, kamera="tracking"),
    "innen": szene(fig("mum", "talk"), set="kitchen", kamera="low", sprecher="mum"),
    "schulter": szene(fig(platz="links"), fig("emma", "talk", "rechts"), kamera="over_shoulder", sprecher="emma"),
    "schulter_allein": szene(fig(), kamera="over_shoulder"),
    "ruecken": szene(fig(aktion="turn_away"), set="bedroom"),
    "laeufer": szene(fig(aktion="walk"), kamera="tracking"),
    "sofa": szene(fig("max"), fig("emma", "talk", "rechts"), requisiten=["sofa"], sprecher="emma", set="kitchen"),
}


@pytest.mark.parametrize("nr", (0, 1, 2, 5))
@pytest.mark.parametrize("art", sorted(ARTEN))
def test_jede_szenenart_hat_gueltige_kameras(monkeypatch, art, nr):
    s = ARTEN[art]
    job = auftrag(*[(szene(fig("stranger"), set="street"), 1.0)] * nr, (s, 7.0))
    szenen, e = stadt.regie(job)
    alle, e = e, [x for x in e if x["szene"] == nr]
    bilder = laufe(stadt, monkeypatch, job)
    ids = [f["id"] for f in s["figuren"]]
    hoehen = {}
    for i in range(nr * FPS, job["frames"]):
        b, x = bilder[i], alle[stadt.index_bei(alle, i / FPS)]
        hoehen.setdefault(x["t0"], []).append(math.hypot(*b["blick"]) * 36 / b["linse"])
        ox = b["orte"]["set_" + s["set"]][0][0]
        if s["set"] in stadt_sets.INNEN:
            assert abs(b["kamera"][0] - ox) <= stadt.WAND_X + 0.01
        k = koepfe(stadt, b)
        im_bild = [ids[x["fokus"]]] if x["fokus"] is not None else ids if art != "spiegel" else ids[:1]
        for n in im_bild:   # Kopfmitte sicher im Bild, unter Untertitel und Serienname
            (u, v), _, _ = k[n]
            assert 0.08 <= u <= 0.92 and 0.3 <= v <= 0.9, (art, i, n, u, v)
        for r, text in (s.get("aufschrift") or {}).items():
            ort, dreh, skala = b["orte"]["req_" + r]
            for p in stadt.schild_ecken(stadt_sets.aufschrift_ort(r, text), text, ort, skala[0], dreh[2]):
                u, v = bildort(stadt, b, p)
                assert 0.03 <= u <= 0.97 and 0.03 <= v <= 0.97, (art, i, u, v)
        if art == "spiegel":   # Rahmen ganz im Bild
            g = stadt.GROESSE[ids[0]]
            for dx, z in ((-1.1, 1.45), (1.1, 1.45), (0, 2.85), (0, 0.1)):
                u, v = bildort(stadt, b, (ox + dx * g, -0.75 * g, z * g))
                assert 0.0 <= u <= 1.0 and 0.0 <= v <= 1.0
    if art == "spiegel" or s.get("aufschrift"):
        assert all(x["gier"] == 0.0 and x["fokus"] is None for x in e)
    if len(ids) >= 2 and art != "spiegel":
        assert any(x["fokus"] is None for x in e)   # mindestens einmal alle im Bild
    if len(ids) != 2:
        assert all(x["kamera"] != "over_shoulder" for x in e) or art == "spiegel"
    hs = list(hoehen.values())
    assert len(hs) >= 3
    for a, b in zip(hs, hs[1:]):   # am Schnitt deutlich andere Groesse
        assert max(a[-1], b[0]) / min(a[-1], b[0]) >= 1.15, (art, a[-1], b[0])


def test_nahaufnahme_zeigt_den_sprecher_und_nie_einen_ruecken():
    s = stadt.normalisiere(szene(fig(), fig("emma", platz="rechts"), sprecher="emma"))
    assert stadt.handelnder(s, stadt.stellung(s, 0, 0.0, False)) == 1
    s = stadt.normalisiere(szene(fig(aktion="turn_away"), fig("mum", "hold", "rechts")))
    assert stadt.handelnder(s, stadt.stellung(s, 0, 0.0, False)) == 1
    s = stadt.normalisiere(szene(fig(aktion="turn_away")))
    assert stadt.handelnder(s, stadt.stellung(s, 0, 0.0, False)) is None


def test_fahrt_null_haelt_die_kamera_an(monkeypatch):
    bilder = laufe(stadt, monkeypatch, auftrag((szene(fig()), 1.2), tempo={**TEMPO, "fahrt": 0.0}))
    assert len({b["kamera"] for b in bilder.values()}) == 1


# ---------- Figuren ----------
def test_ruhe_verstaerkt_die_bewegung_starr_bleibt_starr():
    from types import SimpleNamespace as N

    def teil():
        return N(location=N(x=0.0, y=0.0, z=0.0), rotation_euler=None, scale=None, hide_render=False)

    def kopf(t, **kw):
        f = {"koerper": teil(), "beine": [teil(), teil()], "arme": [(teil(), 1), (teil(), -1)], "kopf": teil(), "kopf_z": 1.06, "lt": t, "p": {},
             "augen": [], "brauen": [], "mund": None, "ohren": [(teil(), (0, 0, 0), 1)], "schwanz": teil(), "zunge": None}
        stadt_figuren.bewege(f, t, "neutral", "idle", False, 0.0, **kw)
        return f["kopf"].rotation_euler + f["koerper"].rotation_euler + f["ohren"][0][0].rotation_euler
    zeiten = [i / 10 for i in range(200)]

    def weite(**kw):
        return [max(x) - min(x) for x in zip(*(kopf(t, **kw) for t in zeiten))]
    assert all(b == pytest.approx(1.8 * a) for a, b in zip(weite(), weite(ruhe=1.8)))
    assert weite(ruhe=1.8, starr=True) == [0.0] * 9 and kopf(3.0, starr=True, ruhe=1.8) == kopf(3.0, starr=True)


# ---------- Stimme ----------
SR = 24000


def tonspur(tmp_path, pausen, ton_s=0.9):
    """Je Szene ein Ton von ton_s Sekunden mit drei Woertern, davor die Pause."""
    segs, stuecke, t = [], [], 0.0
    for i, p in enumerate(pausen):
        stuecke += [np.zeros(int(p * SR)), 8000 * np.sin(2 * np.pi * 220 * np.arange(int(ton_s * SR)) / SR)]
        t += p
        segs.append({"art": "inhalt", "start": t, "woerter": [(w, t + 0.3 * k, t + 0.3 * k + 0.3) for k, w in enumerate("abc")]})
        t += ton_s
    stuecke.append(np.zeros(int(0.75 * SR)))
    t += 0.75
    for a, b in zip(segs, segs[1:] + [{"start": t - 0.4}]):
        a["dauer"] = b["start"] - a["start"]
    segs[0].update(start=0.0, dauer=segs[1]["start"])
    pfad = tmp_path / "v.wav"
    with wave.open(str(pfad), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(SR)
        w.writeframes(np.concatenate(stuecke).astype("<i2").tobytes())
    return segs, pfad, t


def lies(pfad):
    with wave.open(str(pfad), "rb") as w:
        return np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(float)


def test_raffen_haelt_woerter_zeiten_und_tonhoehe(tmp_path):
    segs, pfad, alt = tonspur(tmp_path, (0.1, 0.8, 0.2, 1.0, 1.0))
    vorher = [w[0] for s in segs for w in s["woerter"]]
    dauer = stadt_stimme.raffe(segs, pfad, 1.2, 0.35)
    a = lies(pfad)
    assert dauer == pytest.approx(len(a) / SR) and dauer < alt / 1.2
    worte = [w for s in segs for w in s["woerter"]]
    assert [w[0] for w in worte] == vorher and worte[-1][2] < dauer
    zeiten = [z for w in worte for z in w[1:]]
    assert zeiten == sorted(zeiten)
    pausen = [(b - c) / SR for c, b in stadt_stimme._stille(a, SR)]
    assert pausen == pytest.approx([0.35, 0.2 / 1.2, 0.35, 0.6], abs=0.04)   # laenger nur vor dem letzten Satz
    for s in segs[1:]:   # der Ton setzt am Szenenanfang ein
        i = int(s["start"] * SR)
        assert np.abs(a[i + 1200:i + 3600]).max() > 6000 and np.abs(a[i - 2400:i - 1200]).max() < 600
    mitte = a[int((segs[2]["start"] + 0.1) * SR):][:9600]
    assert np.fft.rfft(mitte * np.hanning(9600)).__abs__().argmax() * SR / 9600 == pytest.approx(220, abs=4)
    assert segs[0]["start"] == 0.0 and all(s["start"] + s["dauer"] == pytest.approx(n["start"]) for s, n in zip(segs, segs[1:]))


def test_raffen_laesst_stumme_szene_stehen(tmp_path):
    segs, pfad, _ = tonspur(tmp_path, (0.1, 2.0, 0.2))
    bild = {"art": "inhalt", "start": 1.3, "dauer": 1.7, "woerter": []}   # in der Pause: Bild ohne Text
    segs[0]["dauer"] = 1.3
    segs.insert(1, bild)
    stadt_stimme.raffe(segs, pfad, 1.0, 0.35)
    assert bild["dauer"] == pytest.approx(1.7, abs=0.05)


def test_raffen_ohne_sprache_und_ohne_ffmpeg(tmp_path, monkeypatch):
    segs, pfad, alt = tonspur(tmp_path, (0.1, 0.2))
    with wave.open(str(pfad), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(SR)
        w.writeframes(bytes(2 * SR))
    for s in segs:
        s["woerter"] = []
    assert stadt_stimme.raffe(segs, pfad, 1.0, 0.35) == pytest.approx(1.0)
    monkeypatch.setattr(reel, "ffmpeg_exe", lambda: "false")
    with pytest.raises(reel.ReelFehler):
        stadt_stimme.raffe(segs, pfad, 1.2, 0.35)


def test_tempo_gilt_im_ganzen_weg_genau_einmal(tmp_path, monkeypatch):
    class Murmeln:
        def create(self, text, voice=None, speed=1.0, lang=None):
            t = np.arange(int(SR * 0.25 * len(text.split()))) / SR
            return (0.3 * np.sin(2 * np.pi * 170 * t)).astype(np.float32), SR
    monkeypatch.setattr(reel, "lade_stimme", lambda root, config: reel.Stimme(Murmeln(), config["stimme"], "en-us"))
    folge = json.loads(FOLGE.read_text(encoding="utf-8"))
    cfg, dauer = lade_config(ROOT / "config.yaml"), {}
    for name, tempo in (("alt", None), ("neu", {"stimme": 1.2})):
        cfg["stadt"] = {k: v for k, v in cfg["stadt"].items() if k != "tempo"} | ({"tempo": tempo} if tempo else {})
        (tmp_path / name).mkdir()
        p = stadt_vorrat.stimme_festlegen(folge, cfg, {}, tmp_path / name)
        ton = lies(tmp_path / name / "voice.wav")
        woerter = [w for s in p["segs"] for w in s["woerter"]]
        assert woerter[-1][2] <= len(ton) / SR and len(ton) / SR <= p["dauer"] + 0.01
        dauer[name] = (len(ton) / SR, len(woerter))
    assert dauer["alt"][1] == dauer["neu"][1]
    assert 1.2 <= dauer["alt"][0] / dauer["neu"][0] <= 1.45


# ---------- Zusammensetzen ----------
def test_mit_tempo_weder_zoom_noch_bildsprung_aber_tonwerte(tmp_path, monkeypatch):
    rng = np.random.default_rng(3)
    bild = Image.fromarray(rng.integers(0, 90, (128, 72, 3), np.uint8))
    for i in range(12):
        bild.save(tmp_path / f"f_{i:05d}.png")
    folge = {"serie": "town", "szenen": [{**szene(fig()), "satz": "One two three."}], "schluss": "none"}

    def bilder(**kw):
        segs = reel.stadt_segmente(folge)
        segs[0].update(start=0.0, dauer=6.0, woerter=[])
        r = reel.StadtRenderer(segs, 6.0, tmp_path, 2, folge, **kw)
        return r, [np.asarray(r._grundbild(t)) for t in (0.5, 2.0, 5.5)]
    r, b = bilder(tempo={"max_s": 2.6})
    assert r.sprung == [None] and all((x == b[0]).all() for x in b)
    assert b[0].mean() > np.asarray(bild).mean() + 10   # dunkles Bild wird weiter aufgehellt
    r, b = bilder()
    assert r.sprung != [None] and not (b[0] == b[2]).all()


# ---------- frei stehende Tuer ----------
@pytest.mark.parametrize("aktion", ("idle", "walk", "turn_away", "hold"))
@pytest.mark.parametrize("platz", ("links", "mitte", "rechts"))
@pytest.mark.parametrize("fid", ("bruno", "mum", "mayor"))
@pytest.mark.parametrize("req", (["door_open"], ["door_closed"], ["door_open", "sofa"]))
def test_figur_steckt_nie_in_der_tuer(aktion, platz, fid, req):
    for kamera in ("wide", "medium", "tracking", "low", "high"):
        s = {**stadt.normalisiere(szene(fig(fid, aktion, platz), set="cellar", kamera=kamera, requisiten=req)), "t0": 0.0, "t1": 4.0}
        x, y, sx = stadt.tuer_platz(s, 3, True)
        assert stadt.tuer_luft(s, 3, True, x, y, sx, "door_open" in req) >= 0, (kamera, x)


def test_tuer_steht_hinter_dem_sofa_und_schrift_wird_nie_gespiegelt(monkeypatch):
    for req in (["door_closed", "sofa"], ["door_open", "sofa"]):
        for figuren in ((), (fig(platz="links"),)):
            orte = laufe(stadt, monkeypatch, auftrag((szene(*figuren, set="cellar", kamera="wide", requisiten=req), 3.0)))[5]["orte"]
            sofa, tuer = (next(o for n, (o, _, _) in orte.items() if n.endswith(r)) for r in ("sofa", req[0]))
            assert sofa[1] + 0.53 <= tuer[1] - 0.13
    mit = {**stadt.normalisiere(szene(fig(), set="cellar", requisiten=["door_open"], aufschrift={"door_open": "NO"})), "t0": 0.0, "t1": 3.0}
    assert stadt.tuer_platz(mit, 0, True)[2] == 1


def test_film_beginnt_bei_drei_figuren_mit_der_gruppe():
    gruppe = szene(fig("bruno", platz="rechts"), fig("pup_a", platz="links"), fig("shopkeeper", platz="hinten"))
    assert stadt.regie(auftrag((gruppe, 3.0), (szene(fig()), 3.0)))[1][0]["art"] == "basis"
    paar = szene(fig("bruno"), fig("mum", platz="rechts"))
    assert stadt.regie(auftrag((paar, 3.0), (szene(fig()), 3.0)))[1][0]["art"] != "basis"


def pausen_nach_raffen(tmp_path, vortraege, pausen, faktor=1.2):
    segs, pfad, _ = tonspur(tmp_path, pausen)
    for s, v in zip(segs, vortraege):
        s["szene"] = {} if v is None else {"vortrag": {"pause_vor": v}}
    stadt_stimme.raffe(segs, pfad, faktor, 0.35)
    return [(b - c) / SR for c, b in stadt_stimme._stille(lies(pfad), SR)]


@pytest.mark.parametrize("faktor", [1.0, 1.2])
def test_raffen_haelt_geplante_pausen(tmp_path, faktor):
    # je ein Paar direkt nacheinander, die letzte vor dem letzten Satz; die erste ist zu knapp eingebaut fuer den Faktor
    soll = (0.7, 0.8, 0.5)
    pausen = pausen_nach_raffen(tmp_path, (None, *soll, 0.3, 0.8), (0.1, 0.72, 0.85, 1.1, 0.9, 0.85), faktor)
    for p, ist in zip((*soll, None, 0.8), pausen):
        if p:
            assert 0.9 * p <= ist <= 1.15 * p, (p, ist)
    assert pausen[3] == pytest.approx(0.35, abs=0.04)


@pytest.mark.parametrize("wert", [0, 0.45, None, "0.8", True])
def test_raffen_ohne_geplante_pause_wie_bisher(tmp_path, wert):
    pausen = pausen_nach_raffen(tmp_path, (None, wert, None), (0.1, 0.9, 0.9))
    assert pausen == pytest.approx([0.35, 0.6], abs=0.04)


def test_schlusszeile_bewegt_keinen_mund(tmp_path):
    segs, pfad, t = tonspur(tmp_path, (0.1, 0.4))
    segs[0]["szene"], segs[1] = {}, {**segs[1], "art": "outro", "szene": None}
    cfg = {"render_fps": 30, "aufloesung": [720, 1280], "samples": 16}
    job = dreid.job_aus("stadt", segs, t, pfad, None, cfg, tmp_path, "EEVEE", {})
    ab = int(segs[1]["start"] * dreid.RMS_HZ)
    assert max(job["rms"][:ab]) > 0.5 and not any(job["rms"][ab:]) and len(job["rms"]) > ab
