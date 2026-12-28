"""Ton der Serie Barkington (Art stadt): Vortrag je Szene, fremde Stimme aus WAV-Dateien, synthetisches Klangbett.

Hoerprobe ohne Bild:
  python -m autopilot.stadt_ton FOLGE.json --aus probe.wav [--kokoro ORDNER] [--stimmen ORDNER]
Mit --stimmen ORDNER kommt die Sprache aus <ORDNER>/<id>_<szene 2-stellig>.wav (Schlusssatz: Nummer Szenenzahl+1,
darf fehlen und bleibt dann stumm, der Text steht im Bild)."""
import argparse
import hashlib
import logging
import re
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path

import numpy as np

from .stadt_ids import ID_MUSTER
from . import reel, stadt_story

log = logging.getLogger(__name__)
KLANG_ORDNER = Path(__file__).resolve().parents[1] / "assets" / "klang"

SR_STIMME, SR_BETT = 24000, 44100
# Faktor auf die Kokoro-Geschwindigkeit der Serie, gemessen gegen die Zielwerte (normal 3,4-3,7 W/s, Schluesselsatz <= 3,0)
TEMPO_FAKTOR = {"town": {"langsam": 0.80, "normal": 0.92, "schnell": 1.02},
                "emma": {"langsam": 0.92, "normal": 1.08, "schnell": 1.18}}
TON_DB = {"neutral": 0.0, "geheimnisvoll": -1.5, "fluestern": -4.0, "aengstlich": -1.5, "froh": 0.0, "traurig": -2.0,
          "genervt": 0.0, "trocken": -0.5, "dringend": 1.5}
# Fertige WAV-Stimme: Zielwoerter je Sekunde (Vorbilder 3,4-3,7); langsamere Szenen werden bei gleicher Tonhoehe gestrafft
WAV_ZIEL_WPS = {"langsam": 2.9, "normal": 3.5, "schnell": 3.8}
WAV_STRAFFUNG_MAX = 1.22
ENTHUELLUNG_DB = -4.0
ENTHUELLUNG_PAUSE = 0.5
KOPFRAUM_DB = -1.5   # ganze Spur, damit "dringend" nicht uebersteuert
INNEN_PAUSE = 0.35
# Leise Saetze (gefluestert) sind am Handy kaum zu hoeren: nur die Stimme, nur diese Saetze anheben
LEISE_ABSTAND_DB = 6.0    # hoechstens so weit unter dem Median aller Saetze der Folge
LEISE_MAX_DB = 12.0       # staerkste Anhebung je Satz
LEISE_RAMPE_S = 0.045     # Ein- und Ausblenden der Verstaerkung
LEISE_DECKEL_DB = -1.0    # Spitze der angehobenen Stimme (dBFS)
BETT_ABSTAND_DB = 18.0   # Klangbett unter der Stimme, in den Sprechpausen
DUCKEN = 0.7             # unter der Sprache rund 3 dB leiser
VERSTUMMEN_MAX = 0.8
VERSTUMMEN_ANZAHL = 2     # nur die staerksten Enthuellungen (laengste pause_vor, bei Gleichstand die spaetere)
# Geraeusche: lautestes 50-ms-Fenster in dB unter dem Stimmpegel (unter der Sprache, in Sprechpausen)
KLANG_DB = (10.0, 6.0)
ATMO_DB = (20.0, 17.0)
ATMO = ("wind", "wind_fenster", "grillen")
KLANG_AUSBLENDE = 0.3
KLANG_DECKEL = 0.98


def hat_vortrag(folge):
    return any(isinstance(s, dict) and s.get("vortrag") for s in folge.get("szenen") or [])


def _vortrag(seg):
    return ((seg.get("szene") or {}).get("vortrag")) or {}


def _enthuellung(v):
    return float(v.get("pause_vor") or 0) >= ENTHUELLUNG_PAUSE


def gain_db(v):
    db = TON_DB.get(v.get("ton") or "neutral", 0.0)
    return min(db, ENTHUELLUNG_DB) if _enthuellung(v) else db


# ---------- fertige Stimme aus WAV ----------
def wav_pfade(ordner, folge, segmente):
    """Je gesprochenem Segment eine Datei; fehlt eine, Fehler vor jeder Verarbeitung (nie halb gemischte Stimmen)."""
    fid = str(folge.get("id"))
    if not re.fullmatch(ID_MUSTER, fid):
        raise reel.ReelFehler("stimmen: unzulaessige Folgen-ID")
    ordner = Path(ordner)
    if not ordner.is_dir():
        raise reel.ReelFehler(f"stimmen: Ordner {ordner.name!r} fehlt")
    pfade = {i: ordner / f"{fid}_{i + 1:02d}.wav" for i, s in enumerate(segmente) if reel.saetze(s["sprech"])}
    fehlt = [p.name for i, p in pfade.items() if not p.is_file() and segmente[i].get("art") != "outro"]
    if fehlt:
        raise reel.ReelFehler("stimmen: Dateien fehlen: " + ", ".join(fehlt))
    return {i: p for i, p in pfade.items() if p.is_file()}


def straffen(a, sr, woerter, tempo="normal"):
    """Zu langsam gesprochene Aufnahme schneller machen, Tonhoehe bleibt; nie langsamer, hoechstens WAV_STRAFFUNG_MAX."""
    if not woerter or not len(a):
        return a
    faktor = min(WAV_STRAFFUNG_MAX, WAV_ZIEL_WPS.get(tempo, WAV_ZIEL_WPS["normal"]) / (woerter / (len(a) / sr)))
    if faktor < 1.02:
        return a
    p = subprocess.run([reel.ffmpeg_exe(), "-nostdin", "-v", "error", "-f", "s16le", "-ar", str(sr), "-ac", "1", "-i", "-",
                        "-af", f"atempo={faktor:.4f}", "-f", "s16le", "-"], input=a.astype("<i2").tobytes(), capture_output=True, timeout=120)
    if p.returncode != 0 or len(p.stdout) < 2:
        raise reel.ReelFehler("stimmen: Straffen fehlgeschlagen")
    return np.frombuffer(p.stdout[:len(p.stdout) // 2 * 2], np.int16).copy()


def lade_wav(pfad):
    """Beliebige WAV -> int16 mono 24 kHz, Stille am Rand getrimmt."""
    p = subprocess.run([reel.ffmpeg_exe(), "-nostdin", "-v", "error", "-i", str(pfad), "-ac", "1", "-ar", str(SR_STIMME),
                        "-f", "s16le", "-"], capture_output=True, timeout=120)
    if p.returncode != 0 or len(p.stdout) < 2:
        raise reel.ReelFehler(f"stimmen: {Path(pfad).name} ist leer oder nicht lesbar")
    a = np.frombuffer(p.stdout[:len(p.stdout) // 2 * 2], np.int16)
    betrag = np.abs(a.astype(np.int32))
    spitze = int(betrag.max())
    if spitze < 400:
        raise reel.ReelFehler(f"stimmen: {Path(pfad).name} enthaelt nur Stille")
    idx = np.flatnonzero(betrag > min(400, spitze * 0.05))
    return a[max(0, idx[0] - reel.STILLE_VOR): idx[-1] + reel.STILLE_NACH].copy()


def sprechpausen(a, sr, min_s=0.12):
    """[(von, bis)] in Sekunden: Pausen innerhalb der Aufnahme (Rand zaehlt nicht)."""
    h = int(sr * 0.01)
    n = len(a) // h
    if n < 3:
        return []
    rms = np.sqrt((a[:n * h].astype(np.float64).reshape(n, h) ** 2).mean(axis=1))
    still = rms < max(reel.STILLE_RMS, 0.05 * np.percentile(rms, 95))
    d = np.diff(np.concatenate([[0], still.astype(int), [0]]))
    return [(i * 0.01, j * 0.01) for i, j in zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1))
            if i > 0 and j < n and (j - i) * 0.01 >= min_s - 1e-9]


def wortzeiten_an_pausen(text, dauer, pausen):
    """reel.wortzeiten, aber Satzzeichen-Grenzen rasten an echten Sprechpausen ein (erst Satzenden, dann Kommas)."""
    ws = reel.sauber(text).split()
    grob = reel.wortzeiten(text, 0.0, dauer)
    anker = {}   # Index des letzten Worts vor der Grenze -> Pause
    frei = list(pausen)
    toleranz = max(0.6, 0.2 * dauer)
    for zeichen in (".!?", ",;:"):
        for i, w in enumerate(ws[:-1]):
            if w.rstrip("\"'\u201d\u2019)")[-1:] not in tuple(zeichen):
                continue
            unten = max([p[1] for j, p in anker.items() if j < i], default=0.0)
            oben = min([p[0] for j, p in anker.items() if j > i], default=dauer)
            passend = [p for p in frei if p[0] >= unten and p[1] <= oben and abs((p[0] + p[1]) / 2 - grob[i][2]) <= toleranz]
            if passend:
                anker[i] = min(passend, key=lambda p: abs((p[0] + p[1]) / 2 - grob[i][2]))
                frei.remove(anker[i])
    out, ab, t = [], 0, 0.0
    for i in sorted(anker) + [len(ws) - 1]:
        bis, weiter = anker.get(i, (dauer, dauer))
        out += reel.wortzeiten(" ".join(ws[ab:i + 1]), t, bis - t)
        ab, t = i + 1, weiter
    return out


# ---------- Sprechen ----------
def baue_stimme(segmente, voice, wav_pfad, folge, tempo=1.0, stimmen=None):
    """Wie reel.baue_stimme (setzt start/dauer/woerter, schreibt voice.wav), aber mit Vortrag je Szene oder fertigen WAVs."""
    serie = "emma" if folge.get("serie") == "emma" else "town"
    pfade = wav_pfade(stimmen, folge, segmente) if stimmen else None
    geladen = {i: lade_wav(p) for i, p in pfade.items()} if stimmen else {}
    stuecke, t, sr = [], reel.VORLAUF, SR_STIMME

    def lege(a, ab, db):
        stuecke.append((ab, np.clip(a.astype(np.float64) * 10 ** ((db + KOPFRAUM_DB) / 20), -32767, 32767).astype(np.int16)))

    for i, seg in enumerate(segmente):
        v = _vortrag(seg)
        if i:
            pause = v.get("pause_vor")
            t += reel.SZENEN_PAUSE if pause is None else float(pause)
        seg["start"], seg["woerter"] = t, []
        texte = reel.saetze(seg["sprech"])
        if not texte or (stimmen and i not in geladen):
            t += reel.STUMME_SZENE
        elif stimmen:
            a, _ = reel.kuerze_stille(geladen[i], sr, INNEN_PAUSE)
            a = straffen(a, sr, len(reel.sauber(seg["sprech"]).split()), v.get("tempo") or "normal")
            d = len(a) / sr
            seg["woerter"] = [(w, t + t0, t + t1) for w, t0, t1 in
                              wortzeiten_an_pausen(seg["sprech"], d, sprechpausen(a, sr))]
            lege(a, t, gain_db(v))
            t += d
        else:
            satz_tempo = tempo / TEMPO_FAKTOR[serie][v.get("tempo") or "normal"]
            for k, s in enumerate(texte):
                a, sr, wz = reel.synth_satz(voice, s, satz_tempo, max_innen=INNEN_PAUSE)
                d = len(a) / sr
                t += reel.SATZ_PAUSE if k else 0.0
                seg["woerter"] += [(w, t + t0, t + t1) for w, t0, t1 in wz] if wz else reel.wortzeiten(s, t, d)
                lege(a, t, gain_db(v))
                t += d
    t += reel.SZENEN_PAUSE
    for seg, naechstes in zip(segmente, segmente[1:]):
        seg["dauer"] = naechstes["start"] - seg["start"]
    segmente[-1]["dauer"] = t - segmente[-1]["start"]
    segmente[0]["dauer"] += segmente[0]["start"]
    segmente[0]["start"] = 0.0
    gesamt = np.zeros(int((t + reel.NACHLAUF) * sr), dtype=np.int16)
    for ts, a in stuecke:
        j = int(ts * sr)
        a = a[:len(gesamt) - j]
        gesamt[j:j + len(a)] = a
    _schreibe_wav(wav_pfad, gesamt, sr)
    return t + reel.NACHLAUF


def _schreibe_wav(pfad, daten, sr, kanaele=1):
    with wave.open(str(pfad), "wb") as w:
        w.setnchannels(kanaele)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(daten.tobytes())


# ---------- leise Saetze ----------
def satz_pegel(x, sr):
    """Mittel der lautesten 40 Prozent der 50-ms-Fenster (RMS) in dB; x auf -1..1."""
    r = np.sort(_fenster_rms(x, sr, 0.05))[::-1]
    return float(20 * np.log10(r[:max(1, round(0.4 * len(r)))].mean() + 1e-12))


def _huelle(x, sr):
    """0..1 je Sample: 1 wo gesprochen wird, weiche Rampen davor und danach; Sprechpausen bleiben 0."""
    h = max(1, int(sr * 0.01))
    r = _fenster_rms(x, sr, 0.01)
    an = r > max(reel.STILLE_RMS / 32768 * 0.25, 0.03 * np.percentile(r, 95))
    idx = np.flatnonzero(an)
    for i, j in zip(idx[:-1], idx[1:]):
        if 1 < j - i <= 15:   # Luecken bis 150 ms (Verschlusslaute) nicht pumpen lassen
            an[i:j] = True
    voll = np.zeros(len(x), bool)
    voll[:len(an) * h] = np.repeat(an, h)[:len(x)]
    rampe = max(1, int(sr * LEISE_RAMPE_S))
    stelle = np.flatnonzero(voll)
    if not len(stelle):
        return np.zeros(len(x))
    pos = np.arange(len(x))
    k = np.searchsorted(stelle, pos)
    abstand = np.minimum(np.abs(pos - stelle[np.minimum(k, len(stelle) - 1)]), np.abs(pos - stelle[np.maximum(k - 1, 0)]))
    return 0.5 + 0.5 * np.cos(np.pi * np.minimum(abstand / rampe, 1.0))


def _begrenzen(y, sr, deckel):
    """Weicher Spitzenbegrenzer: Verstaerkung nur rund um Ueberschreitungen zuruecknehmen."""
    if np.abs(y).max(initial=0) <= deckel:
        return y
    noetig = np.minimum(1.0, deckel / np.maximum(np.abs(y), 1e-12))
    b = max(1, int(sr * 0.005))
    tief = np.lib.stride_tricks.sliding_window_view(np.pad(noetig, 2 * b, mode="edge"), 2 * b + 1).min(axis=1)
    return y * np.convolve(tief, np.ones(2 * b + 1) / (2 * b + 1), mode="valid")


def leise_anheben(segmente, stimme_wav, ziel):
    """Saetze (je Szene), die mehr als LEISE_ABSTAND_DB unter dem Median liegen, in der Stimmspur auf diesen Abstand
    anheben. Schreibt nur dann nach `ziel` und gibt `ziel` zurueck; sonst `stimme_wav` unveraendert.
    Das Klangbett wird weiter aus der urspruenglichen Stimme gebaut."""
    with wave.open(str(stimme_wav), "rb") as w:
        sr, kanaele = w.getframerate(), w.getnchannels()
        roh = np.frombuffer(w.readframes(w.getnframes()), np.int16)
    x = roh.astype(np.float64) / 32768
    saetze = []   # (Nummer, Anfang, Ende) in Samples
    for nr, seg in enumerate(segmente or [], 1):
        woerter = seg.get("woerter")
        if not woerter:
            continue
        a, b = max(0, int(woerter[0][1] * sr)), min(len(x), int(woerter[-1][2] * sr))
        if b - a >= int(0.05 * sr) and np.abs(x[a:b]).max() > 0:
            saetze.append((nr, a, b))
        else:
            log.warning("Satz %d ist stumm: nicht angehoben", nr)
    if kanaele != 1 or not saetze:
        log.warning("Leise Saetze nicht geprueft: %s", "Stimme nicht mono" if kanaele != 1 else "keine Satzzeiten")
        return Path(stimme_wav)
    pegel = [satz_pegel(x[a:b], sr) for _, a, b in saetze]
    soll = float(np.median(pegel)) - LEISE_ABSTAND_DB
    neu = x.copy()
    rand = int(sr * LEISE_RAMPE_S)
    for (nr, a, b), p in zip(saetze, pegel):
        if p >= soll - 0.05:
            continue
        db = soll - p
        if db > LEISE_MAX_DB:
            log.warning("Satz %d braeuchte %.1f dB, angehoben nur %.1f dB", nr, db, LEISE_MAX_DB)
            db = LEISE_MAX_DB
        von, bis = max(0, a - rand), min(len(x), b + rand)
        huelle = _huelle(x[a:b], sr)
        huelle = np.concatenate([huelle[0] * np.linspace(0, 1, a - von), huelle, huelle[-1] * np.linspace(1, 0, bis - b)])
        neu[von:bis] = _begrenzen(x[von:bis] * 10 ** (db * huelle / 20), sr, 10 ** (LEISE_DECKEL_DB / 20))
        log.info("Satz %d um %.1f dB angehoben", nr, db)
    if np.array_equal(neu, x):
        return Path(stimme_wav)
    _schreibe_wav(ziel, np.clip(np.round(neu * 32768), -32768, 32767).astype(np.int16), sr)
    return Path(ziel)


# ---------- Klangbett ----------
def _lege_ton(spur, sr, t, klang, links=1.0, rechts=1.0):
    i = max(0, int(t * sr))
    k = klang[:max(0, len(spur) - i)]
    spur[i:i + len(k), 0] += k * links
    spur[i:i + len(k), 1] += k * rechts


def _spieluhr(f, sr, laenge=2.2, abkling=0.6):
    x = np.arange(int(laenge * sr)) / sr
    return (np.sin(2 * np.pi * f * x) + 0.3 * np.sin(2 * np.pi * f * 2.76 * x) * np.exp(-x / 0.15)) * np.exp(-x / abkling) * np.minimum(1, x / 0.004)


def _zupfen(f, sr):
    x = np.arange(int(0.6 * sr)) / sr
    return sum(np.sin(2 * np.pi * f * n * x) * np.exp(-x * (7 + 6 * n)) / n for n in (1, 2, 3, 4)) * np.minimum(1, x / 0.003)


def _teppich_town(n, sr, rng):
    t = np.arange(n) / sr
    spur = np.zeros((n, 2))
    for k in (0, 1):   # zwei leicht verstimmte Kanaele
        for f, amp in ((55.0, 0.5), (82.41, 0.35), (110.0, 0.4), (164.81, 0.25), (220.0, 0.18), (261.63, 0.10)):
            ff = f * (1 + (0.0015 if k else -0.0015))
            lfo = 0.8 + 0.2 * np.sin(2 * np.pi * rng.uniform(0.04, 0.11) * t + rng.uniform(0, 6.28))
            spur[:, k] += amp * lfo * np.sin(2 * np.pi * ff * t + rng.uniform(0, 6.28))
    anstieg = t / max(t[-1], 1e-9)
    spannung = sum(np.sin(2 * np.pi * f * t) for f in (329.63, 349.23, 493.88)) * (0.75 + 0.25 * np.sin(2 * np.pi * 3.1 * t))
    spur += (spannung * 0.09 * anstieg ** 1.5)[:, None]
    schicht = np.clip((anstieg - 0.66) / 0.08, 0, 1)   # neue Schicht ab etwa zwei Dritteln
    spur += (0.09 * schicht * (np.sin(2 * np.pi * 659.26 * t) + np.sin(2 * np.pi * 41.2 * t) * 2) * (0.7 + 0.3 * np.sin(2 * np.pi * 0.5 * t)))[:, None]
    leiter = (440.0, 493.88, 523.25, 587.33, 659.26, 698.46, 880.0)   # a-Moll
    wann = 1.0
    while wann < n / sr:
        seite = rng.uniform(0.6, 1.0)
        _lege_ton(spur, sr, wann, 0.55 * _spieluhr(float(rng.choice(leiter)), sr), seite, 1.6 - seite)
        wann += rng.uniform(1.6, 3.8)
    return spur


def _teppich_emma(n, sr, rng):
    t = np.arange(n) / sr
    spur = np.repeat((0.09 * (np.sin(2 * np.pi * 130.81 * t) + np.sin(2 * np.pi * 196.0 * t)))[:, None], 2, axis=1)
    leiter = (261.63, 293.66, 329.63, 392.0, 440.0, 523.25)
    wann, schlag = 0.0, 0
    while wann < n / sr:
        if schlag % 4 == 0 or rng.random() > 0.35:
            f = (130.81, 196.0)[(schlag // 4) % 2] if schlag % 4 == 0 else float(rng.choice(leiter))
            seite = rng.uniform(0.7, 1.0)
            _lege_ton(spur, sr, wann, _zupfen(f, sr), seite, 1.7 - seite)
        wann += 0.36
        schlag += 1
    return spur


def _db_rms(x):
    return 20 * np.log10(np.sqrt(np.mean(np.square(x))) + 1e-12)


def _fenster_rms(x, sr, s):
    h = max(1, int(sr * s))
    m = len(x) // h
    return np.sqrt((x[:m * h].reshape(m, h) ** 2).mean(axis=1)) if m else np.array([0.0])


def _lade_klang(name):
    """assets/klang/<name>.wav -> float mono 44,1 kHz. Nur Namen der festen Liste (kein Pfad aus der Folge)."""
    if not isinstance(name, str) or name not in stadt_story.KLAENGE:
        raise ValueError("unbekannter Klang")
    with wave.open(str(KLANG_ORDNER / f"{name}.wav"), "rb") as w:
        kanaele = w.getnchannels()
        if w.getframerate() != SR_BETT or w.getsampwidth() != 2 or kanaele not in (1, 2):
            raise ValueError("Format nicht 44,1 kHz 16 bit")
        a = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float64) / 32768
    a = a.reshape(-1, kanaele).mean(axis=1)
    if not len(a) or not a.any():
        raise ValueError("leer")
    return a


def _klang_start(k, seg, laenge):
    """Startzeit in Sekunden; laenge = Dauer des Geraeuschs."""
    wann = str(k.get("wann"))
    if wann == "ende":
        return max(0.0, seg["start"] + seg["dauer"] - laenge)
    if wann.startswith("wort:"):
        wort = stadt_story._wort(wann[5:])
        for w, t0, _ in seg.get("woerter") or []:
            if stadt_story._wort(w) == wort:
                return t0
        log.warning("Klang %s: Wort ohne Zeit, liegt am Szenenanfang", k.get("klang"))
    return seg["start"]


def _klangspur(klaenge, segmente, n, aktiv_kurve, stimm_ref, stille):
    """Stereo-Spur der gesetzten Geraeusche. `stille`: Sample-Anfaenge der verstummenden Fenster; ein Geraeusch von
    davor endet dort, ausser es ist mit wann=ende gezielt an diese Stelle gesetzt."""
    sr, fx = SR_BETT, np.zeros((n, 2))
    for k in klaenge if isinstance(klaenge, list) else []:
        try:
            name, nr = k["klang"], k["szene"]
            if not 1 <= nr <= len(segmente) or segmente[nr - 1].get("art") == "outro":
                raise ValueError("Szene gibt es nicht")
            a = _lade_klang(name)
            i = int(_klang_start(k, segmente[nr - 1], len(a) / sr) * sr)
        except (OSError, EOFError, wave.Error, ValueError, KeyError, TypeError) as e:
            log.warning("Klang %r fehlt in der Mischung: %s: %s", k.get("klang") if isinstance(k, dict) else k,
                        type(e).__name__, e)
            continue
        spitze = float(_fenster_rms(a, sr, 0.05).max()) if len(a) >= int(0.05 * sr) else float(np.sqrt(np.mean(a ** 2)))
        ende = n
        if k.get("wann") != "ende":
            ende = min([s for s in stille if s > i], default=n)
        stueck = a[:max(0, ende - i)].copy()
        if len(stueck) < len(a) and len(stueck):   # abgeschnitten (Folgenende oder Verstummen): weich ausblenden
            r = min(len(stueck), int((KLANG_AUSBLENDE if ende == n else 0.04) * sr))
            stueck[-r:] *= np.linspace(1, 0, r)
        unter, pause = ATMO_DB if name in ATMO else KLANG_DB
        db = pause + (unter - pause) * aktiv_kurve[i:i + len(stueck)]
        stueck *= stimm_ref / max(spitze, 1e-9) * 10 ** (-db / 20)
        _lege_ton(fx, sr, i / sr, stueck)
    return fx


def klangbett(folge, segmente, dauer, stimme_wav, ziel, teppich=True):
    """Stereo-WAV genau `dauer` lang. Fester Zufallskeim je Folgen-ID; town verstummt kurz vor den zwei
    staerksten Enthuellungen (pause_vor >= 0.5). teppich=False: ohne Musikteppich, nur Geraeusche."""
    sr, n = SR_BETT, int(round(dauer * SR_BETT))
    rng = np.random.default_rng(int(hashlib.sha256(str(folge.get("id")).encode()).hexdigest()[:16], 16))
    emma = folge.get("serie") == "emma"
    spur = (_teppich_emma if emma else _teppich_town)(n, sr, rng)

    with wave.open(str(stimme_wav), "rb") as w:
        vsr = w.getframerate()
        stimme = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float64) / 32768
    rms = _fenster_rms(stimme, vsr, 0.02)
    aktiv = rms > 0.01
    pegel = np.sqrt(np.mean(rms[aktiv] ** 2)) if aktiv.any() else 0.1
    # Mischung: Stimme x 0,8 und Mono auf Stereo (-3 dB); Bett so, dass sein mittlerer Pegel BETT_ABSTAND_DB darunter liegt
    soll = pegel * 0.8 * 0.7071 * 10 ** (-BETT_ABSTAND_DB / 20)
    spur *= soll / max(float(np.median(_fenster_rms(spur.mean(axis=1), sr, 0.1))), 1e-9)

    breit = np.convolve(aktiv.astype(float), np.ones(15) / 15, mode="same") if len(aktiv) >= 15 else aktiv.astype(float)
    aktiv_kurve = np.interp(np.arange(n) / sr, (np.arange(len(breit)) + 0.5) * 0.02, breit)
    ducken = 1 - (1 - DUCKEN) * aktiv_kurve
    spur *= ducken[:, None]
    spur *= np.minimum(1.0, 0.4 + 0.6 * np.arange(n) / (0.6 * sr))[:, None]   # weicher Einstieg, nie bei null
    spur *= np.minimum(1.0, 0.3 + 0.7 * (n - np.arange(n)) / (0.8 * sr))[:, None]
    if not teppich:
        spur *= 0.0

    stille = []
    if not emma:
        stark = [(float(_vortrag(seg)["pause_vor"]), i) for i, seg in enumerate(segmente) if _enthuellung(_vortrag(seg))]
        for i in sorted(i for _, i in sorted(stark)[-VERSTUMMEN_ANZAHL:]):
            seg, v = segmente[i], _vortrag(segmente[i])
            ende = int(seg["start"] * sr)
            anfang = max(0, ende - int(min(float(v["pause_vor"]), VERSTUMMEN_MAX) * sr))
            stille.append(anfang)
            huelle = np.zeros(ende - anfang)
            rampe = min(int(0.04 * sr), len(huelle))
            huelle[:rampe] = np.linspace(1, 0, rampe)
            spur[anfang:ende] *= huelle[:, None][:len(spur[anfang:ende])]
            x = np.arange(int(1.8 * sr)) / sr
            schlag = (np.sin(2 * np.pi * 55 * x) + 0.5 * np.sin(2 * np.pi * 110 * x)) * np.exp(-x / 0.5) * np.minimum(1, x / 0.03)
            _lege_ton(spur, sr, seg["start"], schlag * soll * 3.0)
    if folge.get("klaenge"):   # ohne Feld bleibt die Ausgabe bitgleich
        fx = _klangspur(folge["klaenge"], segmente, n, aktiv_kurve, pegel * 0.8 * 0.7071, stille)
        spitze_fx, spitze_bett = float(np.abs(fx).max(initial=0)), float(np.abs(spur).max(initial=0))
        if np.abs(spur + fx).max(initial=0) > KLANG_DECKEL:   # Summe wuerde uebersteuern: nur die Geraeusche leiser
            fx *= max(0.0, KLANG_DECKEL - spitze_bett) / max(spitze_fx, 1e-9)
        spur += fx
    daten = (np.clip(spur, -1, 1) * 32767).astype(np.int16)
    _schreibe_wav(ziel, daten, sr, 2)
    return Path(ziel)


# ---------- Hoerprobe ----------
def hoerprobe(folge_pfad, aus, config, root=reel.ROOT, stimmen=None):
    """Nur Ton, fertig gemischt und auf -14 LUFS normalisiert. Rueckgabe Dauer in Sekunden."""
    from . import stadt_vorrat
    folge = stadt_story.lade_folge(folge_pfad)
    with tempfile.TemporaryDirectory() as tmp:
        arbeit = Path(tmp)
        p = stadt_vorrat.stimme_festlegen(folge, config, {}, arbeit, root, stimmen=stimmen)
        wav, dauer = arbeit / "voice.wav", p["dauer"]
        bett = klangbett(folge, p["segs"], dauer, wav, arbeit / "bett.wav")
        laut = leise_anheben(p["segs"], wav, arbeit / "voice_laut.wav")
        roh = reel.messe_lautheit(dauer, laut, bett, bett_fertig=True)
        vor = reel._vorstufe(roh["input_i"]) if roh else ""
        werte = reel.messe_lautheit(dauer, laut, bett, vor, bett_fertig=True) if roh else None
        fc = (reel._audio_graph(dauer, 0, 1, bett_fertig=True)
              + f";[a0]{vor}{reel._loudnorm(werte)},aformat=sample_rates=44100:channel_layouts=stereo[a]")
        Path(aus).parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([reel.ffmpeg_exe(), "-nostdin", "-y", "-v", "error", "-i", str(laut), "-i", str(bett),
                        "-filter_complex", fc, "-map", "[a]", "-t", f"{dauer:.2f}", str(aus)], check=True, timeout=300)
        shutil.copy(laut, Path(aus).with_suffix(".stimme.wav"))
    return dauer


def main(argv=None):
    from .konfig import lade_config
    ap = argparse.ArgumentParser(description="Hoerprobe einer Barkington-Folge (nur Ton)")
    ap.add_argument("folge")
    ap.add_argument("--aus", required=True)
    ap.add_argument("--kokoro", help="Ordner mit den Kokoro-Dateien")
    ap.add_argument("--stimmen", help="Ordner mit <id>_<szene>.wav statt Kokoro")
    a = ap.parse_args(argv)
    config = lade_config(reel.ROOT / "config.yaml")
    if a.kokoro:
        config = {**config, "kokoro_dir": str(Path(a.kokoro).resolve())}
    dauer = hoerprobe(a.folge, a.aus, config, stimmen=a.stimmen)
    print(f"{a.aus}: {dauer:.1f} s")


if __name__ == "__main__":
    main()
