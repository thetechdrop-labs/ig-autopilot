"""Leise Saetze der Serie stadt werden in der Stimmspur angehoben. Nur synthetische Toene."""
import wave

import numpy as np

from autopilot import stadt_ton

SR = 24000


def bauen(tmp_path, pegel_db, pause_db=None, spitze=None):
    """Je Eintrag ein Satz von 1 s (Ton mit Pause von 0,3 s in der Mitte), danach 0,5 s Stille."""
    teile, segs, t = [], [], 0.0
    for db in pegel_db:
        x = np.sin(2 * np.pi * 200 * np.arange(SR) / SR) * np.sqrt(2) * 10 ** (db / 20)
        x[int(0.35 * SR):int(0.65 * SR)] = 0
        if pause_db is not None:
            x[int(0.35 * SR):int(0.65 * SR)] = 10 ** (pause_db / 20) * np.random.default_rng(1).standard_normal(int(0.65 * SR) - int(0.35 * SR))
        if spitze and db == min(pegel_db):
            x[100:110] = spitze
        teile += [x, np.zeros(SR // 2)]
        segs.append({"start": t, "dauer": 1.5, "woerter": [["a", t, t + 0.5], ["b", t + 0.5, t + 1.0]]})
        t += 1.5
    a = np.round(np.concatenate(teile) * 32767).astype(np.int16)
    with wave.open(str(tmp_path / "v.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(a.tobytes())
    return segs, tmp_path / "v.wav"


def lies(pfad):
    with wave.open(str(pfad), "rb") as w:
        return np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(float) / 32768


def pegel(pfad, segs):
    x = lies(pfad)
    return [stadt_ton.satz_pegel(x[int(s["woerter"][0][1] * SR):int(s["woerter"][-1][2] * SR)], SR) for s in segs]


def test_leiser_satz_landet_genau_sechs_db_unter_dem_median(tmp_path):
    segs, v = bauen(tmp_path, [-18, -18, -28, -20, -18])
    aus = stadt_ton.leise_anheben(segs, v, tmp_path / "l.wav")
    p = pegel(aus, segs)
    assert aus == tmp_path / "l.wav" and abs(p[2] - (np.median(p) - 6)) < 0.1
    alt, neu = lies(v), lies(aus)
    assert len(alt) == len(neu)
    assert np.array_equal(alt[:int(2.9 * SR)], neu[:int(2.9 * SR)]) and np.array_equal(alt[int(4.1 * SR):], neu[int(4.1 * SR):])


def test_ohne_leisen_satz_bleibt_die_stimme_dieselbe_datei(tmp_path):
    segs, v = bauen(tmp_path, [-18, -23.5, -18])
    vorher = v.read_bytes()
    assert stadt_ton.leise_anheben(segs, v, tmp_path / "l.wav") == v
    assert v.read_bytes() == vorher and not (tmp_path / "l.wav").exists()


def test_rauschen_in_der_pause_wird_nicht_angehoben_und_nichts_knackt(tmp_path):
    segs, v = bauen(tmp_path, [-18, -30, -18], pause_db=-70)
    alt, neu = lies(v), lies(stadt_ton.leise_anheben(segs, v, tmp_path / "l.wav"))
    a, b = int(1.5 * SR + 0.42 * SR), int(1.5 * SR + 0.58 * SR)
    assert np.array_equal(alt[a:b], neu[a:b])
    faktor = 10 ** (6 / 20)
    assert np.abs(np.diff(neu)).max() <= max(np.abs(np.diff(alt)).max(), 1e-9) * faktor


def test_fast_stummer_satz_hoechstens_bis_zur_obergrenze(tmp_path, caplog):
    segs, v = bauen(tmp_path, [-18, -50, -18])
    p = pegel(stadt_ton.leise_anheben(segs, v, tmp_path / "l.wav"), segs)
    assert abs(p[1] - (-50 + 15)) < 0.1 and "angehoben nur" in caplog.text


def test_spitze_bleibt_unter_minus_eins(tmp_path):
    segs, v = bauen(tmp_path, [-10, -20, -10], spitze=0.8)
    neu = lies(stadt_ton.leise_anheben(segs, v, tmp_path / "l.wav"))
    assert np.abs(neu).max() <= 10 ** (-1 / 20) + 1 / 32768


def test_ein_satz_fehlende_segs_und_stummes_segment(tmp_path):
    segs, v = bauen(tmp_path, [-40])
    assert stadt_ton.leise_anheben(segs, v, tmp_path / "l.wav") == v
    assert stadt_ton.leise_anheben([], v, tmp_path / "l.wav") == v
    assert stadt_ton.leise_anheben(None, v, tmp_path / "l.wav") == v
    assert stadt_ton.leise_anheben([{"start": 0.0, "dauer": 1.0, "woerter": []}], v, tmp_path / "l.wav") == v
