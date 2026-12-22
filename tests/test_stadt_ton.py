"""Vortrag, WAV-Stimme und Klangbett (Serie stadt). Kokoro ist gefaelscht, ffmpeg und numpy sind echt."""
import copy
import json
import wave
from pathlib import Path

import numpy as np
import pytest

from autopilot import reel, stadt_story, stadt_ton

FIXTUR = Path(__file__).parent / "fixtures" / "stadt_folge.json"


class Murmeln:
    def __init__(self):
        self.speeds = []

    def create(self, text, voice=None, speed=1.0, lang=None):
        self.speeds.append(speed)
        ton = 0.3 * np.sin(np.arange(int(24000 * 0.2)) * 0.1)
        return np.concatenate([ton, np.zeros(12000), ton]).astype(np.float32), 24000   # 0,5 s Pause im Satz


def folge(**vortrag):
    f = json.loads(FIXTUR.read_text(encoding="utf-8"))
    for nr, v in vortrag.items():
        f["szenen"][int(nr[1:]) - 1]["vortrag"] = v
    return f


def bauen(f, tmp_path, stimmen=None):
    segs = reel.stadt_segmente(f)
    k = Murmeln()
    dauer = stadt_ton.baue_stimme(segs, reel.Stimme(k, "am_puck", "en-us"), tmp_path / "v.wav", f, stimmen=stimmen)
    return segs, dauer, k


def lies(pfad):
    with wave.open(str(pfad), "rb") as w:
        return np.frombuffer(w.readframes(w.getnframes()), np.int16).reshape(-1, w.getnchannels()).astype(float), w.getframerate()


def schreibe(pfad, a, sr=16000):
    with wave.open(str(pfad), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(a.astype(np.int16).tobytes())


def test_ohne_vortrag_besteht_die_pruefung():
    f = folge()
    assert stadt_story.pruefe_folge(f) == [] and not stadt_ton.hat_vortrag(f)


def test_vortrag_gueltig():
    wort = folge()["szenen"][1]["satz"].split()[1].strip(".,")
    assert stadt_story.pruefe_folge(folge(s2={"ton": "fluestern", "tempo": "langsam", "pause_vor": 0.8, "betont": [wort]})) == []


@pytest.mark.parametrize("v", [{"betont": ["giraffe"]}, {"pause_vor": 1.5}, {"ton": "laut"}, {"tempo": "rasend"},
                               {"betont": ["At", "breakfast", "Mum"]}, {"extra": 1}, "leise"])
def test_vortrag_abgelehnt_mit_szenennummer(v):
    fehler = stadt_story.pruefe_folge(folge(s2=v))
    assert len(fehler) == 1 and fehler[0].startswith("szene 2: vortrag")


def test_szene_1_ohne_pause():
    assert "szene 1: vortrag pause_vor" in stadt_story.pruefe_folge(folge(s1={"pause_vor": 0.2}))[0]


def test_wortgrenzen_town_und_leerraum():
    assert stadt_story.LAENGEN["town"]["woerter"] == (130, 210)
    plan = {"id": "a01", "serie": "town", "linie": "A", "folge": 1, "teil": 1, "teile": 1, "schluss": "none", "bogen": None}
    f = stadt_story._baue_folge({"titel": " The  Bell\n", "caption": "In this town,\n\nbells ring. ", "szenen": [], "hashtags": []}, plan, [])
    assert f["titel"] == "The Bell" and f["caption"] == "In this town, bells ring."


def test_pause_tempo_pegel_und_wortzeiten(tmp_path):
    f = folge(s2={"tempo": "langsam", "pause_vor": 0.8, "ton": "fluestern"}, s3={"tempo": "schnell", "pause_vor": 0.1})
    segs, dauer, k = bauen(f, tmp_path)
    ende1 = segs[0]["woerter"][-1][2]
    assert segs[1]["start"] - ende1 == pytest.approx(0.8, abs=0.06)
    assert segs[2]["start"] - segs[1]["woerter"][-1][2] == pytest.approx(0.1, abs=0.06)
    assert min(k.speeds) == pytest.approx(0.80) and max(k.speeds) == pytest.approx(1.02)
    a, sr = lies(tmp_path / "v.wav")
    spitze = lambda s: np.abs(a[int(s["start"] * sr):int((s["start"] + 0.2) * sr)]).max()
    assert 20 * np.log10(spitze(segs[1]) / spitze(segs[3])) == pytest.approx(-4.0, abs=0.3)
    assert len(a) / sr == pytest.approx(dauer, abs=0.01)
    assert sum(s["dauer"] for s in segs) == pytest.approx(dauer - reel.NACHLAUF)
    w = [x for s in segs for x in s["woerter"]]
    assert all(t0 <= t1 for _, t0, t1 in w) and all(x[2] <= y[1] + 1e-6 for x, y in zip(w, w[1:]))


def test_innere_pause_bleibt_bis_035(tmp_path):
    a, _, _ = reel.synth_satz(reel.Stimme(Murmeln(), "x", "en-us"), "Hi.", max_innen=0.35)
    kurz, _, _ = reel.synth_satz(reel.Stimme(Murmeln(), "x", "en-us"), "Hi.")
    assert (len(a) - len(kurz)) / 24000 == pytest.approx(0.27, abs=0.03)


def stimmen_ordner(tmp_path, f):
    d = tmp_path / "stimmen"
    d.mkdir()
    ton = 8000 * np.sin(np.arange(8000) * 0.2)
    for i in range(1, len(f["szenen"]) + 1):
        schreibe(d / f"a01_{i:02d}.wav", np.concatenate([np.zeros(8000), ton, np.zeros(9600), ton, np.zeros(8000)]))
    return d


def test_wav_stimme_getrimmt_und_an_pausen_ausgerichtet(tmp_path):
    f = folge()
    segs, _, k = bauen(f, tmp_path, stimmen=stimmen_ordner(tmp_path, f))
    assert not k.speeds
    w = segs[1]["woerter"]   # zwei Saetze: 0,5 s Ton, Pause (auf 0,35 gekuerzt), 0,5 s Ton
    ende = next(i for i, x in enumerate(w) if x[0].endswith("."))
    assert w[ende + 1][1] - w[ende][2] == pytest.approx(0.35, abs=0.04)
    assert w[0][1] == pytest.approx(segs[1]["start"]) and w[-1][2] - w[0][1] == pytest.approx(1.4, abs=0.08)


@pytest.mark.parametrize("fall, text", [("fehlt", "fehlen"), ("leer", "leer"), ("still", "nur Stille"), ("ordner", "Ordner")])
def test_wav_fehler(tmp_path, fall, text):
    f = folge()
    d = stimmen_ordner(tmp_path, f)
    if fall == "fehlt":
        (d / "a01_03.wav").rename(d / "weg")
    elif fall == "leer":
        (d / "a01_03.wav").write_bytes(b"")
    elif fall == "still":
        schreibe(d / "a01_03.wav", np.zeros(16000))
    else:
        d = tmp_path / "nirgends"
    with pytest.raises(reel.ReelFehler, match=text):
        bauen(f, tmp_path, stimmen=d)
    assert not (tmp_path / "v.wav").exists()


def bett(f, tmp_path, name="b.wav", dauer=None):
    segs, d, _ = bauen(f, tmp_path)
    d = dauer or d
    a, sr = lies(stadt_ton.klangbett(f, segs, d, tmp_path / "v.wav", tmp_path / name))
    return a, sr, segs, d


def stille_stuecke(a, sr):
    still = np.abs(a).max(axis=1) <= 1
    d = np.diff(np.concatenate([[0], still.astype(int), [0]]))
    return [(i / sr, j / sr) for i, j in zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1)) if (j - i) > sr * 0.02]


@pytest.mark.parametrize("serie", ["town", "emma"])
def test_bett_ohne_enthuellung_nie_still_und_genau_lang(tmp_path, serie):
    f = folge()
    f["serie"] = serie
    a, sr, _, d = bett(f, tmp_path)
    assert len(a) == round(d * sr) and stille_stuecke(a, sr) == []


def test_bett_verstummt_vor_enthuellung(tmp_path):
    a, sr, segs, _ = bett(folge(s3={"pause_vor": 1.0}), tmp_path)
    (von, bis), = stille_stuecke(a, sr)
    assert bis == pytest.approx(segs[2]["start"], abs=0.02) and 0.5 < bis - von <= 0.8


def test_bett_reicht_bis_zum_schluss_und_ist_fest(tmp_path):
    a, sr, _, _ = bett(folge(), tmp_path, dauer=130.0)
    assert len(a) == 130 * sr and np.abs(a[-sr // 10:]).max() > 1
    b, _, _, _ = bett(folge(), tmp_path, name="c.wav", dauer=130.0)
    assert np.array_equal(a, b)


def test_mischung_anderer_posts_unveraendert():
    assert "volume=0.063" in reel._audio_graph(10, 0, 1) and "afade" not in reel._audio_graph(10, 0, 1, bett_fertig=True)


@pytest.mark.parametrize("pausen, erwartet", [
    ({"s2": 0.6, "s4": 0.9, "s6": 0.7, "s8": 1.0}, (4, 8)),   # die zwei laengsten
    ({"s2": 0.9, "s4": 0.9, "s6": 0.9, "s8": 0.5}, (4, 6)),   # Gleichstand: die spaetere
])
def test_bett_verstummt_nur_vor_den_zwei_staerksten(tmp_path, pausen, erwartet):
    a, sr, segs, _ = bett(folge(**{k: {"pause_vor": p} for k, p in pausen.items()}), tmp_path)
    stellen = stille_stuecke(a, sr)
    assert [bis for _, bis in stellen] == pytest.approx([segs[nr - 1]["start"] for nr in erwartet], abs=0.02)
    assert stadt_ton.VERSTUMMEN_ANZAHL == len(stellen) == 2
