"""Speak one story episode with Qwen3-TTS CustomVoice and store the takes in a DRAFT release.

The repository and its logs are public, the story texts are secret: nothing printed here may
contain text, only episode id, scene number and figures. Model output is muted, and exceptions
are reduced to their type.
"""
import contextlib, json, os, re, subprocess, sys, tempfile, time, wave, zipfile
from pathlib import Path
import numpy as np

SR = 24000
TAG = "stadt-vorrat"
AUFTRAG = "stimmauftrag.zip"
NACHAUFTRAG = "stimmauftrag-nach.zip"      # single scenes to redo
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
    teile = [GRUNDTON[serie], TON[v["ton"]], TEMPO[v.get("tempo", "normal")]]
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


def enthaelt(gehoert, muss):
    return f" {' '.join(woerter(muss))} " in f" {' '.join(woerter(gehoert))} "


def szene(nr, serie, sz, sprich, hoer, muss=None):
    """Best take of one scene, or None if the model gave no sound twice in a row."""
    satz, v = sz["satz"], sz["vortrag"]
    tempo, regie, alle = v.get("tempo", "normal"), anweisung(serie, v), []

    def fassung(n):
        for versuch in range(2):
            keim = nr * 100 + n + versuch * 50 + (1000 if muss else 0)   # a redo needs new seeds
            try:
                roh, sr = sprich(satz, SPRECHER[serie], regie, keim)
                if sr != SR:
                    raise ValueError("sample rate")
                x = kuerze(np.asarray(roh, np.float32))
                if len(x) < SR // 5:
                    raise ValueError("empty")
                gehoert, vorlauf = hoer(x)
                k = {"ton": x, "dauer": len(x) / SR, "wps": len(woerter(satz)) * SR / len(x),
                     "streuung": streuung(x), "fehler": fehler(satz, gehoert), "vorlauf": vorlauf, "gehoert": gehoert}
                print(f"szene {nr} fassung {n}: {k['dauer']:.2f} s, {k['wps']:.2f} W/s, {k['streuung']:.1f} HT, "
                      f"fehler {k['fehler']}, vorlauf {vorlauf:.2f}", flush=True)
                return k
            except Exception as e:           # type only, the message may quote the text
                print(f"szene {nr} fassung {n} versuch {versuch + 1}: {type(e).__name__}", flush=True)

    for n in range(6):
        if not muss and n >= 3 and any(gueltig(k, tempo) for k in alle):
            break
        k = fassung(n)
        if k:
            alle.append(k)
        elif not alle:
            return None
    mit = [k for k in alle if muss and enthaelt(k["gehoert"], muss)]     # wording first, then as usual
    best = waehle(mit or alle, tempo)
    best["wort_erkannt"] = bool(mit)
    best["markierung"] = "" if gueltig(best, tempo) and (mit or not muss) else "pruefen"
    best["fassungen"] = len(alle)
    return best


def schreibe_wav(pfad, x):
    with wave.open(str(pfad), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((np.clip(x, -1, 1) * 32767).round().astype("<i2").tobytes())


def entwurf(gh):
    """Raise unless the release is readable and still a draft."""
    rc, out, _ = gh(["view", TAG, "--json", "isDraft"])
    if rc != 0:
        raise SystemExit(f"Entwurf {TAG} mit diesem Token nicht lesbar (gh rc {rc}); keine oeffentliche Ablage als Ersatz")
    if json.loads(out)["isDraft"] is not True:
        raise SystemExit(f"Release {TAG} ist kein Entwurf: Abbruch")


def hole(gh, ordner, auftrag, name):
    entwurf(gh)
    if gh(["download", TAG, "--pattern", auftrag, "--dir", str(ordner), "--clobber"])[0] != 0:
        raise SystemExit(f"{auftrag} nicht aus dem Entwurf ladbar")
    with zipfile.ZipFile(ordner / auftrag) as z:
        return json.loads(z.read(name))


def lege_ab(gh, ordner, name, dateien):
    paket = ordner / name
    with zipfile.ZipFile(paket, "w") as z:
        for d in dateien:
            z.write(d, d.name)
    entwurf(gh)
    if gh(["upload", TAG, str(paket), "--clobber"])[0] != 0:
        raise SystemExit(f"{name}: Hochladen in den Entwurf fehlgeschlagen")
    entwurf(gh)


def nach(sid, ordner, gh, lade_modelle):
    """Redo one scene: six takes, the required words must be heard. Own ZIP, episode ZIPs stay."""
    a = hole(gh, ordner, NACHAUFTRAG, f"{sid}.json")
    sprich, hoer = lade_modelle()
    k = szene(int(sid[-2:]), a["serie"], a, sprich, hoer, muss=a["muss"])
    if k is None:
        raise SystemExit(f"{sid} ohne Ton; kein ZIP")
    datei = ordner / f"{sid}.wav"
    schreibe_wav(datei, k["ton"])
    (ordner / "werte.json").write_text(json.dumps({
        "dauer": round(k["dauer"], 3), "woerter_pro_s": round(k["wps"], 2), "streuung": round(k["streuung"], 2),
        "wortfehler": k["fehler"], "wort_erkannt": k["wort_erkannt"], "markierung": k["markierung"],
        "fassungen": k["fassungen"], "gehoert": k["gehoert"]}, indent=1))    # text: draft only, never printed
    lege_ab(gh, ordner, f"stimme-nach-{sid}.zip", [datei, ordner / "werte.json"])
    print(f"{sid} fertig: {k['dauer']:.2f} s, {k['streuung']:.1f} HT, Wort erkannt {k['wort_erkannt']}; "
          "Release ist weiter Entwurf", flush=True)
    return 0


def lauf(fid, ordner, gh, lade_modelle):
    start = time.time()
    try:
        if not re.fullmatch(r"[a-z]\d\d(_\d\d)?", fid):
            raise SystemExit("ungueltige Folgen-ID")
        if "_" in fid:
            return nach(fid, ordner, gh, lade_modelle)
        folge = hole(gh, ordner, AUFTRAG, f"{fid}.json")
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
        (ordner / "werte.json").write_text(json.dumps(werte, indent=1))
        lege_ab(gh, ordner, f"stimme-{fid}.zip", dateien + [ordner / "werte.json"])
        print(f"{fid} fertig: {len(werte)} Szenen, {sum(w['dauer'] for w in werte):.1f} s Ton, "
              f"{sum(w['markierung'] != '' for w in werte)} pruefen, {time.time() - start:.0f} s Rechenzeit; "
              f"Release ist weiter Entwurf", flush=True)
        return 0
    except SystemExit as e:
        print(e, flush=True)
    except Exception as e:                   # no traceback: it may quote the text
        print(f"{fid}: Abbruch {type(e).__name__} in Zeile {e.__traceback__.tb_lineno}", flush=True)
    return 1


def gh_cli(args):
    p = subprocess.run(["gh", "release", *args], capture_output=True, text=True, timeout=600)
    return p.returncode, p.stdout, p.stderr


@contextlib.contextmanager
def stumm():
    """Libraries must not write into the public log while they handle the text."""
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
        """(text, seconds of sound before the first word)"""
        with stumm():
            x16 = np.interp(np.arange(0, len(x), SR / 16000), np.arange(len(x)), x).astype(np.float32)
            teile = list(asr.transcribe(x16, language="en", beam_size=5, temperature=0.0,
                                        condition_on_previous_text=False, word_timestamps=True)[0])
        w = [w for s in teile for w in (s.words or [])]
        return " ".join(s.text.strip() for s in teile), float(w[0].start) if w else 0.0

    return sprich, hoer


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        sys.exit(lauf(sys.argv[1], Path(tmp), gh_cli, modelle))
