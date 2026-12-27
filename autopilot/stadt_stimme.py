"""Stimme einer Folge mit Qwen3-TTS CustomVoice sprechen und als stimme-<id>.zip im Release-Entwurf `stadt-vorrat` ablegen.

Repository und Logs sind oeffentlich, die Geschichten geheim: nichts Gedrucktes enthaelt Text, nur Folgen-ID, Szenennummer
und Zahlen. Ausgaben der Modelle sind stumm, Ausnahmen werden auf ihren Typ gekuerzt.
CLI (Workflow-Job `stimme`, eigene Pakete): python -m autopilot.stadt_stimme <id>"""
import contextlib
import hashlib
import json
import logging
import os
import re
import subprocess
import sys
import tempfile
import time
import wave
import zipfile
from pathlib import Path

import numpy as np

from .stadt_ids import ID_MUSTER

SR = 24000
MAX_DATEI = 20_000_000                     # Bytes je Datei im ZIP (eine Szene hat unter 1 MB)
SPRECHER = {"town": "Aiden", "emma": "Serena"}
GRUNDTON = {
    "town": "A storyteller building suspense, speaking to one listener in the dark, natural brisk pace.",
    "emma": "A dry, sarcastic, fed-up British woman.",
}
TON = {
    "neutral": "Plain and clear, quietly engaged.",
    "geheimnisvoll": "Low and mysterious, as if hinting at a secret.",
    "fluestern": "Whisper, very quiet and close to the microphone.",
    "aengstlich": "Frightened and tense, voice unsteady.",
    "froh": "Warm and happy, with a smile in the voice.",
    "traurig": "Sad and subdued, soft and heavy.",
    "genervt": "Annoyed and exasperated.",
    "trocken": "Completely deadpan and flat, understated.",
    "dringend": "Urgent and alarmed, pressing forward.",
}
TEMPO = {"langsam": "Speak slowly.", "normal": "Speak at a natural pace.", "schnell": "Speak fast."}
BRITISCH = {"mom": "mum", "mommy": "mummy", "color": "colour", "colors": "colours", "gray": "grey", "neighbor": "neighbour",
            "neighbors": "neighbours", "favorite": "favourite", "honor": "honour", "harbor": "harbour", "humor": "humour",
            "flavor": "flavour", "neighborhood": "neighbourhood", "center": "centre", "theater": "theatre", "meter": "metre",
            "pajamas": "pyjamas", "realize": "realise", "realized": "realised", "recognize": "recognise",
            "recognized": "recognised", "apologize": "apologise", "apologized": "apologised", "traveled": "travelled",
            "traveling": "travelling", "plow": "plough", "curb": "kerb", "tire": "tyre", "cozy": "cosy", "mold": "mould",
            "okay": "ok", "jewelry": "jewellery", "toward": "towards", "learned": "learnt",
            "mister": "mr", "missus": "mrs", "doctor": "dr"}
ZAHLEN = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
          "seventeen eighteen nineteen twenty").split()


def anweisung(serie, v):
    teile = [GRUNDTON[serie], TON[v.get("ton") or "neutral"], TEMPO[v.get("tempo") or "normal"]]
    if v.get("betont"):
        teile.append("Put stress on: " + ", ".join(v["betont"]) + ".")
    return " ".join(teile)


def woerter(text):
    w = re.findall(r"[a-z0-9]+", re.sub(r"['’‘]", "", text.lower()))
    w = [ZAHLEN[int(x)] if x.isdigit() and int(x) < len(ZAHLEN) else x for x in w]
    return [BRITISCH.get(x, x) for x in w]


def fehler(soll, gehoert):
    """Word edit distance; 0 if only the word boundaries differ."""
    a, b = woerter(soll), woerter(gehoert)
    if "".join(a) == "".join(b):
        return 0
    z = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        alt, z[0] = z[0], i
        for j, y in enumerate(b, 1):
            alt, z[j] = z[j], min(z[j] + 1, z[j - 1] + 1, alt + (x != y))
    return z[-1]


def kuerze(x, rand=0.03):
    """Cut edge silence to 30 ms; the level stays as it is."""
    hop = SR // 100
    if len(x) < hop:
        return x[:0]
    db = 10 * np.log10((x[:len(x) // hop * hop].reshape(-1, hop).astype(float) ** 2).mean(axis=1) + 1e-12)
    laut = np.where(db > max(db.max() - 45, -60))[0]
    if not len(laut):
        return x[:0]
    r = int(rand * SR)
    return x[max(0, laut[0] * hop - r): (laut[-1] + 1) * hop + r]


def streuung(x, fmin=70, fmax=450, grenze=0.20):
    """Standard deviation of the pitch in semitones (YIN, 40 ms window, 10 ms hop)."""
    hop, w, tmin, tmax = SR // 100, SR // 25, int(SR / fmax), int(SR / fmin)
    x = np.asarray(x, float)
    if len(x) < w:
        return 0.0
    y = np.concatenate([x, np.zeros(tmax)])
    f = y[np.arange(w + tmax)[None, :] + hop * np.arange((len(x) - w) // hop + 1)[:, None]]
    leise = 10 * np.log10((f[:, :w] ** 2).mean(axis=1) + 1e-12)
    f = f[leise > leise.max() - 35]
    a, b = np.fft.rfft(f[:, :w], 4096), np.fft.rfft(f, 4096)
    kreuz = np.fft.irfft(np.conj(a) * b, 4096)[:, :tmax + 1]
    q = np.concatenate([np.zeros((len(f), 1)), np.cumsum(f ** 2, axis=1)], axis=1)
    e = q[:, w:w + tmax + 1] - q[:, :tmax + 1]
    d = np.maximum(e[:, :1] + e - 2 * kreuz, 0)
    d[:, 0] = 0
    c = np.ones_like(d)
    c[:, 1:] = d[:, 1:] * np.arange(1, tmax + 1) / (np.cumsum(d[:, 1:], axis=1) + 1e-12)
    f0 = np.full(len(f), np.nan)
    for k, z in enumerate(c):
        unter = np.where(z[tmin:tmax] < grenze)[0]
        if len(unter):
            t = tmin + unter[0]
            while t + 1 < tmax and z[t + 1] < z[t]:
                t += 1
            n = z[t - 1] - 2 * z[t] + z[t + 1]
            f0[k] = SR / (t + (0.5 * (z[t - 1] - z[t + 1]) / n if n else 0))
    g = f0.copy()
    for i in np.where(~np.isnan(f0))[0]:     # median of 5 frames drops octave jumps
        nb = f0[max(0, i - 2):i + 3]
        nb = nb[~np.isnan(nb)]
        g[i] = np.median(nb) if len(nb) >= 2 else np.nan
    g = g[~np.isnan(g)]
    if not len(g):
        return 0.0
    st = 12 * np.log2(g / np.median(g))
    return float(st[np.abs(st) <= 12].std())


def gueltig(k, tempo):
    return k["fehler"] == 0 and k["vorlauf"] <= 0.6 and (1.8 if tempo == "langsam" else 2.2) <= k["wps"] <= 4.6


def waehle(fassungen, tempo):
    """Valid: largest pitch spread up to 7 semitones. None valid: fewest word errors, then closest to the rules."""
    gut = [k for k in fassungen if gueltig(k, tempo)]
    if gut:
        unter = [k for k in gut if k["streuung"] <= 7]
        return max(unter, key=lambda k: k["streuung"]) if unter else min(gut, key=lambda k: k["streuung"])
    unten = 1.8 if tempo == "langsam" else 2.2
    return min(fassungen, key=lambda k: (k["fehler"], k["vorlauf"] > 0.6, max(unten - k["wps"], k["wps"] - 4.6, 0),
                                         k["streuung"] > 7, -k["streuung"]))


def szene(nr, serie, sz, sprich, hoer):
    """Beste Fassung einer Szene, oder None, wenn das Modell zweimal hintereinander keinen Ton liefert."""
    satz, v = " ".join(sz["satz"].split()), sz.get("vortrag") or {}
    tempo, regie, alle = v.get("tempo") or "normal", anweisung(serie, v), []

    def fassung(n):
        for versuch in range(2):
            keim = nr * 100 + n + versuch * 50
            try:
                roh, sr = sprich(satz, SPRECHER[serie], regie, keim)
                if sr != SR:
                    raise ValueError("sample rate")
                x = kuerze(np.asarray(roh, np.float32))
                if len(x) < SR // 5:
                    raise ValueError("empty")
                gehoert, vorlauf = hoer(x)
                k = {"ton": x, "dauer": len(x) / SR, "wps": len(woerter(satz)) * SR / len(x),
                     "streuung": streuung(x), "fehler": fehler(satz, gehoert), "vorlauf": vorlauf}
                print(f"szene {nr} fassung {n}: {k['dauer']:.2f} s, {k['wps']:.2f} W/s, {k['streuung']:.1f} HT, "
                      f"fehler {k['fehler']}, vorlauf {vorlauf:.2f}", flush=True)
                return k
            except Exception as e:           # nur der Typ, die Meldung koennte den Text zitieren
                print(f"szene {nr} fassung {n} versuch {versuch + 1}: {type(e).__name__}", flush=True)

    for n in range(6):
        if n >= 3 and any(gueltig(k, tempo) for k in alle):
            break
        k = fassung(n)
        if k:
            alle.append(k)
        elif not alle:
            return None
    best = waehle(alle, tempo)
    best["markierung"] = "" if gueltig(best, tempo) else "pruefen"
    best["fassungen"] = len(alle)
    return best


def schreibe_wav(pfad, x):
    with wave.open(str(pfad), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((np.clip(x, -1, 1) * 32767).round().astype("<i2").tobytes())


# ---------- Sprechtempo der fertigen Tonspur ----------
PAUSE_SCHLUSS_S = 0.6   # vor dem letzten Satz der Geschichte darf es laenger still sein
PAUSE_GEPLANT_S = 0.5   # ab diesem pause_vor will die Regie die Stille genau so lang


def _stille(a, sr, min_s=0.12):
    """[(von, bis)] in Samples: stille Stellen ab min_s zwischen gesprochenen (Anfang und Ende der Spur zaehlen nicht)."""
    h = sr // 100
    n = len(a) // h
    if n < 3:
        return []
    rms = np.sqrt((a[:n * h].astype(np.float64).reshape(n, h) ** 2).mean(axis=1))
    laut = rms[rms > 0]
    still = rms < max(120, 0.05 * np.percentile(laut, 95) if len(laut) else 0)
    d = np.diff(np.concatenate([[0], still.astype(int), [0]]))
    return [(i * h, j * h) for i, j in zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1)) if i > 0 and j < n and (j - i) * h >= min_s * sr]


def raffe(segmente, wav_pfad, faktor, pause_max_s):
    """Tonspur an Ort und Stelle kuerzen: Pausen hoechstens pause_max_s (vor dem letzten Satz PAUSE_SCHLUSS_S), dann mit gleicher
    Tonhoehe um `faktor` schneller. Eine geplante Pause (pause_vor ab PAUSE_GEPLANT_S) ist danach so lang wie geplant.
    start, dauer und woerter der Segmente wandern mit. Rueckgabe: neue Dauer in Sekunden."""
    from . import reel
    with wave.open(str(wav_pfad), "rb") as w:
        sr = w.getframerate()
        a = np.frombuffer(w.readframes(w.getnframes()), np.int16)
    stumm = [(s["start"] * sr, (s["start"] + s["dauer"]) * sr) for s in segmente if not s.get("woerter")]   # Bild ohne Text: bleibt stehen
    gesprochen = [s for s in segmente if s.get("woerter") and s.get("art") != "outro"]
    schluss = gesprochen[-1]["woerter"][0][1] * sr if len(gesprochen) > 1 else -1
    geplant = []   # (Sample, Sekunden): Einsatz eines Segments mit geplanter Pause
    for s in segmente:
        p = ((s.get("szene") or {}).get("vortrag") or {}).get("pause_vor")
        if s.get("woerter") and type(p) in (int, float) and p >= PAUSE_GEPLANT_S:
            geplant.append((s["start"] * sr, p))
    schnitte = []   # (Anfang, Laenge) der entfernten Mitte einer Pause; Laenge < 0: so viel Stille kommt dazu
    for von, bis in _stille(a, sr):
        for x, y in stumm:
            if x < bis and y > von:   # Stille reicht in ein stummes Segment: nur das laengere Stueck davor oder danach
                von, bis = (von, int(x)) if x - von >= bis - y else (int(y), bis)
        erlaubt = (max(pause_max_s, PAUSE_SCHLUSS_S) if von - 0.05 * sr <= schluss <= bis + 0.05 * sr else pause_max_s) * faktor
        plan = next((q * faktor for t, q in geplant if von - 0.05 * sr <= t <= bis + 0.05 * sr), None)
        erlaubt = plan or erlaubt
        zuviel = int(bis - von - erlaubt * sr)
        if zuviel > 0:
            schnitte.append((von + int(erlaubt * sr) // 2, zuviel))
        elif plan and zuviel < 0:   # zu knapp eingebaut: nach dem Beschleunigen waere sie kuerzer als geplant
            schnitte.append(((von + bis) // 2, zuviel))
    teile, pos, blende = [], 0, max(1, sr // 200)
    for st, laenge in schnitte + [(len(a), 0)]:
        teil = a[pos:st].astype(np.float64)
        r = min(blende, len(teil))
        if pos and r:   # 5 ms weich, damit ein Atemrest nicht knackt
            teil[:r] *= np.linspace(0, 1, r)
        if st < len(a) and r:
            teil[-r:] *= np.linspace(1, 0, r)
        teile.append(teil)
        if laenge < 0:
            teile.append(np.zeros(-laenge))
        pos = st + max(laenge, 0)
    kurz = np.concatenate(teile).round().astype("<i2")
    neu = kurz
    if faktor > 1.001:
        p = subprocess.run([reel.ffmpeg_exe(), "-nostdin", "-v", "error", "-f", "s16le", "-ar", str(sr), "-ac", "1", "-i", "-",
                            "-af", f"atempo={faktor:.4f}", "-f", "s16le", "-"], input=kurz.tobytes(), capture_output=True, timeout=300)
        if p.returncode != 0 or len(p.stdout) < len(kurz):   # weniger als die Haelfte: ffmpeg ist gescheitert
            raise reel.ReelFehler("Stimme: Beschleunigen fehlgeschlagen")
        neu = np.frombuffer(p.stdout[:len(p.stdout) // 2 * 2], "<i2")
    mass, dauer = len(neu) / len(kurz), len(neu) / sr

    def zeit(t):
        x = t * sr
        return float(min(dauer, max(0.0, (x - sum(min(n, max(0.0, x - st)) if n > 0 else n * (x > st) for st, n in schnitte)) * mass / sr)))
    for s in segmente:
        ende = zeit(s["start"] + s["dauer"])
        s["start"] = zeit(s["start"])
        s["dauer"] = ende - s["start"]
        s["woerter"] = [(w, zeit(t0), zeit(t1)) for w, t0, t1 in s.get("woerter") or []]
    with wave.open(str(wav_pfad), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes(neu.tobytes())
    return dauer


# ---------- ZIP einer Folge ----------
def pruefsumme(folge):
    """Ueber Serie (bestimmt die Stimme), Saetze und Vortrag: eine alte Stimme passt nie zu einer geaenderten Geschichte."""
    inhalt = [folge["serie"], [[s["satz"], s.get("vortrag") or {}] for s in folge["szenen"]]]
    return hashlib.sha256(json.dumps(inhalt, sort_keys=True).encode()).hexdigest()


def entpacke(paket, folge, ziel):
    """WAVs aus `paket` nach `ziel`. False, ohne etwas zu schreiben: unlesbar, ohne oder mit fremder Pruefsumme, eine Szene
    fehlt oder das ZIP enthaelt irgendeinen anderen Namen (Pfade eingeschlossen)."""
    fid, n = folge["id"], len(folge["szenen"])
    noetig = [f"{fid}_{i:02d}.wav" for i in range(1, n + 1)]
    erlaubt = {*noetig, f"{fid}_{n + 1:02d}.wav", "stimme.json", "werte.json"}   # n+1: Schlusssatz, freiwillig
    try:
        with zipfile.ZipFile(paket) as z:
            namen = z.namelist()
            if (len(set(namen)) != len(namen) or not set(namen) <= erlaubt or not set(noetig) <= set(namen)
                    or any(i.file_size > MAX_DATEI for i in z.infolist())):
                return False
            if json.loads(z.read("stimme.json"))["pruefsumme"] != pruefsumme(folge):
                return False
            toene = {name: z.read(name) for name in namen if name.endswith(".wav")}
        Path(ziel).mkdir(parents=True, exist_ok=True)
        for name, daten in toene.items():
            (Path(ziel) / name).write_bytes(daten)
    except Exception:
        return False
    return True


def lauf(fid, root, ordner, gh, lade_modelle):
    """Eine Folge aus dem Entwurf sprechen. Rueckgabe Exit-Code; ein ZIP entsteht nur mit allen Szenen."""
    from . import stadt_story
    start, ordner = time.time(), Path(ordner)
    try:
        if not re.fullmatch(ID_MUSTER, fid):
            raise SystemExit("ungueltige Folgen-ID")
        name, namen = f"stimme-{fid}.zip", gh.liste()
        gh.lade([f"{fid}.json"] + ([name] if name in namen else []), ordner)
        folge = stadt_story.lade_folge(ordner / f"{fid}.json")
        if folge["id"] != fid:
            raise SystemExit(f"{fid}: Folge passt nicht zur ID")
        if name in namen and entpacke(ordner / name, folge, ordner / "alt"):
            print(f"{fid}: schon eingesprochen", flush=True)
            return 0
        sprich, hoer = lade_modelle()
        werte, dateien, fehlt = [], [], []
        for nr, sz in enumerate(folge["szenen"], 1):
            t = time.time()
            k = szene(nr, folge["serie"], sz, sprich, hoer)
            if k is None:
                fehlt.append(nr)
                continue
            datei = ordner / f"{fid}_{nr:02d}.wav"
            schreibe_wav(datei, k["ton"])
            dateien.append(datei)
            werte.append({"szene": nr, "dauer": round(k["dauer"], 3), "woerter_pro_s": round(k["wps"], 2),
                          "streuung": round(k["streuung"], 2), "wortfehler": k["fehler"], "markierung": k["markierung"],
                          "fassungen": k["fassungen"], "rechen_s": round(time.time() - t, 1)})
        if fehlt or not werte:
            raise SystemExit(f"{fid} unvollstaendig, Szenen ohne Ton: {fehlt}; kein ZIP")
        outro = stadt_story.als_drehbuch(folge).get("outro")
        if outro:   # Schlusssatz als Nummer n+1, ruhig; ohne Ton bleibt die Karte stumm
            nr = len(folge["szenen"]) + 1
            k = szene(nr, folge["serie"], {"satz": outro["sprech"]}, sprich, hoer)
            if k:
                datei = ordner / f"{fid}_{nr:02d}.wav"
                schreibe_wav(datei, k["ton"])
                dateien.append(datei)
        paket = ordner / name
        with zipfile.ZipFile(paket, "w") as z:
            for d in dateien:
                z.write(d, d.name)
            z.writestr("werte.json", json.dumps(werte, indent=1))
            z.writestr("stimme.json", json.dumps({"pruefsumme": pruefsumme(folge)}))
        gh.hoch(paket)
        print(f"{fid} fertig: {len(werte)} Szenen, {sum(w['dauer'] for w in werte):.1f} s Ton, "
              f"{sum(w['markierung'] != '' for w in werte)} pruefen, {time.time() - start:.0f} s Rechenzeit", flush=True)
        return 0
    except SystemExit as e:
        print(e, flush=True)
    except Exception as e:                   # kein Traceback: er koennte den Text zitieren
        print(f"{fid}: Abbruch {type(e).__name__} in Zeile {e.__traceback__.tb_lineno}", flush=True)
    return 1


@contextlib.contextmanager
def stumm():
    """Bibliotheken duerfen nicht ins oeffentliche Log schreiben, solange sie den Text verarbeiten."""
    sys.stdout.flush(); sys.stderr.flush()
    alt = os.dup(1), os.dup(2)
    with open(os.devnull, "w") as null:
        os.dup2(null.fileno(), 1); os.dup2(null.fileno(), 2)
        try:
            yield
        finally:
            sys.stdout.flush(); sys.stderr.flush()
            os.dup2(alt[0], 1); os.dup2(alt[1], 2)
            os.close(alt[0]); os.close(alt[1])


def modelle():
    t = time.time()
    with stumm():
        import torch
        from faster_whisper import WhisperModel
        from qwen_tts import Qwen3TTSModel
        torch.set_num_threads(4)
        tts = Qwen3TTSModel.from_pretrained("Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice", device_map="cpu", dtype=torch.float32)
        asr = WhisperModel("small.en", device="cpu", compute_type="int8")
    print(f"Modelle geladen in {time.time() - t:.0f} s", flush=True)

    def sprich(satz, sprecher, regie, keim):
        with stumm():
            torch.manual_seed(keim)
            w, sr = tts.generate_custom_voice(text=satz, language="English", speaker=sprecher, instruct=regie)
        return w[0], sr

    def hoer(x):
        """(Text, Sekunden Ton vor dem ersten Wort)"""
        with stumm():
            x16 = np.interp(np.arange(0, len(x), SR / 16000), np.arange(len(x)), x).astype(np.float32)
            teile = list(asr.transcribe(x16, language="en", beam_size=5, temperature=0.0,
                                        condition_on_previous_text=False, word_timestamps=True)[0])
        w = [w for s in teile for w in (s.words or [])]
        return " ".join(s.text.strip() for s in teile), float(w[0].start) if w else 0.0

    return sprich, hoer


def main(argv=None):
    from .konfig import ROOT
    from .stadt_vorrat import Gh
    argv = sys.argv[1:] if argv is None else argv
    for leise in ("autopilot.stadt_story", "autopilot.texte"):    # ihre Meldungen koennen Drehbuchtext enthalten
        logging.getLogger(leise).disabled = True
    if len(argv) != 1:
        print("Aufruf: python -m autopilot.stadt_stimme <id>")
        return 2
    with tempfile.TemporaryDirectory() as tmp:
        return lauf(argv[0], ROOT, tmp, Gh(ROOT), modelle)


if __name__ == "__main__":
    sys.exit(main())
