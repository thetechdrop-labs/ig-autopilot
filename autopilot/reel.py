"""Reel-Erzeugung: Drehbuch -> Pillow-Einzelbilder (1080x1920, 30 fps) -> ffmpeg -> MP4 + Titelbild.

Stile: A Terminal-Tipp (Stimme), B Hintergrund-Clip + Text + Stimme. Optik: heller Apple-Stil mit Glas.
Stimme: Kokoro-82M (kokoro-onnx, lokal, CPU). Wort-Untertitel: Satzgrenzen exakt (Länge je Satz-Audio), Wortzeiten innerhalb
des Satzes per Silbenschätzung (Vokalgruppen, Satzzeichen-Zuschlag). Keine Phonem-Ausrichtung.
"""
import json
import logging
import math
import re
import shutil
import subprocess
import wave
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFont

from . import beat, breitentest, pruefen, texte
from .konfig import ROOT
from .stadt_ids import grenze

log = logging.getLogger(__name__)

W, H, FPS = 1080, 1920, 30
MIN_DAUER, MAX_DAUER = 18.0, 45.0   # 45 s: Ziel 30-42 s (Korpus 42, Vorbild 43)
KUERZUNG_TEMPO = 0.95   # Notnagel bei zu langem Reel (nur wenn Kürzen per LLM ausfällt): tempo x 0,95 (bei fix 0,77 x 0,95 = 0,731, bewusst über dem Ziel 5,0)
KUERZUNG_PUFFER = 4.0   # Kürzungsziel in Sekunden unter max_dauer (Streuung der Sprechzeit je Wort)
TEMPOS = {"normal": 0.87, "schnell": 0.77, "fix": 0.77}   # Sprechtempo (tempo < 1 = schneller; speed = 1/tempo). Reels nutzen nur `fix` (Pilot 11.12.: 0,77 ergab 5,22 Silben/s; 0,80 ergab 13.12. nur 3,96-4,16 Silben/s, 0,74 ergab 14.12. Median 5,18 Silben/s (5,73 / 4,77 / 5,18), 0,77 zielt auf 4,5-5,0); normal/schnell nur für alte Log-Einträge und --erzwingen
MAX_DAUER_LANG = 62.0   # Variante laenge=lang (45-55 s Ziel)
FONT_DIR = ROOT / "assets" / "fonts"
# Heller Apple-Stil: Text #1D1D1F, Akzent Apple-Blau #0071E3, Glas-Karten; Schrift Inter (SF Pro nicht frei)
# Design-Parameter (Vertrag mit config.designs): Farben hex, Schriftgrößen, Milchglas-Anteil, Karussell-Layout.
# Reels nutzen akzent/ink/grau/weiss/hintergrund/schrift_titel/schrift_text/milch; verlauf_* und layout_karussell nur das Karussell.
DESIGN_STANDARD = {"akzent": "#0071E3", "ink": "#1D1D1F", "grau": "#6E6E73", "weiss": "#FFFFFF", "hintergrund": "#F7F8FC",
                   "verlauf_oben": "#F7F8FC", "verlauf_unten": "#DCE6FF", "schrift_titel": 108, "schrift_text": 64,
                   "milch": 0.38, "layout_karussell": "liste", "look": "hell"}
LAYOUTS = ("liste", "schritte", "vergleich", "karte")
LOOKS = ("hell", "glow")   # glow: dunkles Neon-Design mit Maskottchen (autopilot/glow.py), nur Reels; Karussell nutzt die Farben
_HEX = re.compile(r"#[0-9A-Fa-f]{6}")
_ZAHL = {"schrift_titel": (70, 130), "schrift_text": (40, 80), "milch": (0.2, 0.6)}


def design_voll(design=None):
    """Variante mit Standardwerten aufgefüllt; ungültige oder fehlende Werte -> Standard (nie eine Exception)."""
    d = dict(DESIGN_STANDARD)
    for k, v in (design if isinstance(design, dict) else {}).items():
        if k not in d:
            continue
        if k in _ZAHL:
            if isinstance(v, (int, float)) and not isinstance(v, bool) and _ZAHL[k][0] <= v <= _ZAHL[k][1]:
                d[k] = v
        elif k in ("layout_karussell", "look"):
            if v in (LAYOUTS if k == "layout_karussell" else LOOKS):
                d[k] = v
        elif isinstance(v, str) and _HEX.fullmatch(v):
            d[k] = v.upper()
    return d


def rgb(hexfarbe):
    h = hexfarbe.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def lade_designs(config):
    """{name: vollständiges Design}; `standard` immer vorhanden (= DESIGN_STANDARD, nie von der Config überschrieben)."""
    roh = config.get("designs") if isinstance(config.get("designs"), dict) else {}
    out = {str(n): design_voll(v) for n, v in roh.items() if n != "standard"}
    return {"standard": dict(DESIGN_STANDARD), **out}
GM = 50        # Rand um Glas-Karten für den weichen Schatten
SUB_Y = 1380   # Mitte des Untertitelblocks; Sicherheitsränder 90 links/rechts, 220 oben, 380 unten
SUB_Y_INTRO = 1500   # Mitte des Untertitelblocks im Intro, unter der Karte (Unterkante immer <= KARTE_ENDE_MAX 1420; Pille beginnt bei y 1433, Box bei y 1450); einzeilige Box endet bei y 1568, unten bleiben 320 px frei
SUB_MAX_ZEICHEN_INTRO = 13   # Intro-Gruppen kürzer als im Inhalt, damit die Pille einzeilig bleibt (zwei Zeilen reichten über die Sicherheitszone)
KARTE_ENDE_ZIEL, KARTE_ENDE_MAX = 1385, 1420   # Unterkante der Inhaltskarte im Titelbild: Ziel (Karte rückt hoch), harte Grenze (wird erzwungen, siehe _titelbild)
KARTE_TXT_MIN = 24     # Untergrenze der Kartenschrift, wenn die Grenze sonst nicht hält (Normalfall 42, bei langen Punkten bis 28; reicht auch 24 nicht, wird der Titel eine Stufe kleiner)
TITEL_OBEN_MIN = 340   # Titel beginnt frühestens hier (unter der Kategorie bei y 300)
SERIE_Y_INTRO = 240    # Serien-Zeile oben (innerhalb der 220-px-Oberkante), unten gehört der Platz dem Untertitel
STUMME_SZENE = 1.2   # Mindestdauer einer Szene ohne Sprechertext (Szene 1 gleich Hook): Bildtext bleibt kurz sichtbar, Stimme pausiert
SATZ_PAUSE, SZENEN_PAUSE, VORLAUF, NACHLAUF = 0.20, 0.35, 0.10, 0.40   # hörbare Pausen: rund 0,25 s zwischen Sätzen, 0,4 s zwischen Szenen (Hörprobe 16.12.2026, vorher 0,05)
STILLE_VOR, STILLE_NACH = 480, 720   # Kokoro-Rand je Satz: max. 20 ms vor / 30 ms nach dem ersten/letzten lauten Sample (24 kHz)
STILLE_INNEN, STILLE_RMS = 0.08, 120  # Kokoro-interne Pausen (Komma, Satzteile) werden auf max. 0,08 s gekürzt (Stille = RMS je 10 ms unter 120 von 32767)


class ReelFehler(Exception):
    pass


# ---------- Text ----------
def tokens(text):
    """'a *b c* d' -> [(wort, markiert)]."""
    out, an = [], False
    for teil in re.split(r"(\*)", text):
        if teil == "*":
            an = not an
        else:
            ws = teil.split()
            if ws and out and not teil[:1].isspace() and ws[0][0] in ".,;:!?":   # "*all day*." -> Satzzeichen klebt am Wort davor (kein Leerzeichen davor)
                out[-1] = (out[-1][0] + ws[0], out[-1][1])
                ws = ws[1:]
            out += [(w, an) for w in ws]
    return out


def sauber(text):
    return re.sub(r"\s+", " ", text.replace("*", "")).strip()


def silben(wort):
    w = re.sub(r"[^a-z]", "", wort.lower())
    n = len(re.findall(r"[aeiouy]+", w))
    if w.endswith("e") and n > 1 and not w.endswith(("le", "ee")):
        n -= 1
    return max(1, n)


def wortzeiten(text, start, dauer):
    """[(wort, t0, t1)] verteilt nach Silben (+Zuschlag für Satzzeichen am Wortende)."""
    ws = sauber(text).split()
    if not ws:
        return []
    g = [silben(w) + (0.6 if w[-1] in ",;:" else 0) + (1.0 if w[-1] in ".!?" else 0) for w in ws]
    t, out = start, []
    for w, gi in zip(ws, g):
        d = dauer * gi / sum(g)
        out.append((w, t, t + d))
        t += d
    return out


def ease_back(x):
    x = max(0.0, min(1.0, x))
    c1 = 1.4
    return 1 + (c1 + 1) * (x - 1) ** 3 + c1 * (x - 1) ** 2


# ---------- Schriften ----------
_FONTS = {}


def font(name, size, gewicht):
    key = (name, size, gewicht)
    if key not in _FONTS:
        f = ImageFont.truetype(str(FONT_DIR / f"{name}.ttf"), size)
        try:
            achsen = f.get_variation_axes()
            f.set_variation_by_axes([gewicht if a["name"] == b"Weight" else a["default"] for a in achsen])
        except (OSError, AttributeError):
            pass
        _FONTS[key] = f
    return _FONTS[key]


def umbrechen(toks, f, maxw):
    zeilen, cur, w = [], [], 0
    sp = f.getlength(" ")
    for t in toks:
        tw = f.getlength(t[0])
        if cur and w + sp + tw > maxw:
            zeilen.append(cur)
            cur, w = [], 0
        w += (sp if cur else 0) + tw
        cur.append(t)
    return zeilen + ([cur] if cur else [])


def text_ebene(text, f, maxw, farbe, marker_box, marker_text, platte=None, zeilenhoehe=1.22, pad=18, box_dy=0.0, stroke=0):
    """RGBA-Ebene mit zentriertem Text; markierte Wörter mit Box (marker_box) und Textfarbe marker_text."""
    zeilen = umbrechen(tokens(text), f, maxw)
    lh = int(f.size * zeilenhoehe)
    img = Image.new("RGBA", (maxw + 2 * pad + 40, lh * len(zeilen) + 2 * pad), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    sp = f.getlength(" ")
    for i, z in enumerate(zeilen):
        breite = sum(f.getlength(t[0]) for t in z) + sp * (len(z) - 1)
        x, y = (img.width - breite) / 2, pad + i * lh
        if platte:
            d.rounded_rectangle([x - 26, y + 4, x + breite + 26, y + lh - 2], 22, fill=platte)
        for j, (wort, m) in enumerate(z):
            tw = f.getlength(wort)
            if m and marker_box:
                nxt = j + 1 < len(z) and z[j + 1][1]
                d.rounded_rectangle([x - 10, y + f.size * (0.12 + box_dy), x + tw + (sp if nxt else 0) + 10, y + lh - f.size * (0.1 - box_dy)],
                                    14, fill=marker_box)
            d.text((x, y), wort, font=f, fill=marker_text if m else farbe, stroke_width=stroke, stroke_fill=(0, 0, 0))
            x += tw + sp
    return img


def pop(base, ebene, cx, cy, lt, dauer=0.45):
    """Sanftes Einblenden + 28 px Hochgleiten (ease-out), Ebene mittig auf (cx, cy)."""
    x = max(0.0, min(1.0, lt / dauer))
    e_out = 1 - (1 - x) ** 3
    e = ebene
    if x < 1:
        e = ebene.copy()
        e.putalpha(e.getchannel("A").point(lambda v: int(v * e_out)))
    base.alpha_composite(e, (int(cx - e.width / 2), int(cy - e.height / 2 + 28 * (1 - e_out))))


# ---------- Stimme (Kokoro-82M, ONNX, CPU) ----------
class Stimme:
    def __init__(self, kokoro, name, sprache):
        self.kokoro, self.name, self.sprache = kokoro, name, sprache


_VOICE = {}


def lade_stimme(root, config):
    from kokoro_onnx import Kokoro
    d = Path(root) / config.get("kokoro_dir", "assets/kokoro")
    model, stimmen = d / "kokoro-v1.0.onnx", d / "voices-v1.0.bin"
    if not model.is_file() or not stimmen.is_file():
        raise ReelFehler(f"Kokoro-Dateien fehlen in {d} (python -m autopilot.assets_laden)")
    if str(d) not in _VOICE:
        _VOICE[str(d)] = Kokoro(str(model), str(stimmen))
    name = config.get("stimme", "am_michael")
    return Stimme(_VOICE[str(d)], name, "en-gb" if name.startswith("b") else "en-us")


_PUNKT = set(",.;:!?…—–-\"'()[]")


def _phonem_laenge(wort, phonemize=None):
    """Erwartete Phonem-Länge eines Textworts: Zeichen des Phonem-Strings ohne Leerzeichen/Satzzeichen (phonemize: wort -> str),
    Rückfall Buchstaben-/Ziffernzahl (mindestens 1)."""
    if phonemize:
        try:
            n = sum(1 for c in phonemize(wort) if not c.isspace() and c not in _PUNKT)
            if n:
                return n
        except Exception:
            pass
    return max(1, sum(1 for c in wort if c.isalnum()))


def phonem_wortzeiten(timings, text, versatz=0.0, dauer=None, phonemize=None):
    """Phonem-Timings (Objekte mit .phoneme/.start/.end, Sekunden im ungetrimmten Audio) auf die Wörter von sauber(text).split()
    abbilden. Gleiche Wortzahl: Wortgrenzen sind die Leerzeichen im Phonem-String. Abweichende Wortzahl (espeak zieht zusammen
    oder teilt, z. B. "this one", "20%", "5x"): die Phonem-Timings (ohne Leerzeichen/Satzzeichen) sind die Zeitleiste, die Textwörter
    werden nach erwarteter Phonem-Länge (phonemize je Wort) darauf verteilt; Wortstarts rasten an Phonem-Wortgrenzen ein, wenn eine
    innerhalb ±1 Phonem liegt. Rückgabe [(wort, t0, t1)] relativ zum Satzstart (um `versatz` verschoben, in [0, dauer], monoton,
    lückenlos) oder None nur bei leeren Timings."""
    ws = sauber(text).split()
    if not timings or not ws:
        return None
    gruppen, akt = [], []
    for tm in timings:
        if tm.phoneme == " ":
            if akt:
                gruppen.append(akt)
            akt = []
        else:
            akt.append(tm)
    if akt:
        gruppen.append(akt)
    grenze = dauer if dauer is not None else float("inf")

    def klemme(x):
        return float(min(grenze, max(0.0, x - versatz)))
    if len(gruppen) == len(ws):
        starts = [klemme(g[0].start) for g in gruppen]
        ende = klemme(gruppen[-1][-1].end)
    else:
        seq, gstart = [], set()
        for tm in timings:
            if tm.phoneme == " ":
                gstart.add(len(seq))
            elif tm.phoneme not in _PUNKT:
                seq.append(tm)
        if not seq:
            return None
        log.info("Phonem-Wortzeiten: %d Phonem-Wörter, %d Textwörter: Verteilung nach Phonem-Länge", len(gruppen), len(ws))
        gstart.add(0)
        n = len(seq)
        lang = [_phonem_laenge(w, phonemize) for w in ws]
        gesamt, cum, idx = sum(lang), 0, [0]
        for li in lang[:-1]:
            cum += li
            b = round(cum / gesamt * n)
            nah = [g for g in gstart if abs(g - b) <= 1 and 0 < g < n]
            if nah:
                b = min(nah, key=lambda g: (abs(g - b), g))
            idx.append(min(n - 1, max(idx[-1], b)))
        starts = [klemme(seq[b].start) for b in idx]
        ende = klemme(seq[-1].end)
    starts[0] = 0.0
    for i in range(1, len(starts)):
        starts[i] = max(starts[i], starts[i - 1])   # monoton
    ende = max(ende, starts[-1])
    enden = starts[1:] + [ende]
    return list(zip(ws, starts, enden))


def kuerze_stille(a, sr, max_s=None, rms_grenze=None):
    """(Audio, Abbildung): schneidet Stillen im Satz auf `max_s` zusammen (Mitte wird entfernt). Abbildung `f(t)` rechnet Zeiten des
    Eingangs auf die des Ergebnisses um (für die Phonem-Wortzeiten)."""
    import numpy as np
    max_s = STILLE_INNEN if max_s is None else max_s
    rms_grenze = STILLE_RMS if rms_grenze is None else rms_grenze
    h = max(1, int(sr * 0.01))
    n = len(a) // h
    if n < 3:
        return a, lambda t: t
    rms = np.sqrt((a[:n * h].astype(np.float64).reshape(n, h) ** 2).mean(axis=1))
    still, schnitte, i = rms < rms_grenze, [], 0   # schnitte: (Start-Sample, Länge in Samples) der entfernten Mitte
    while i < n:
        if not still[i]:
            i += 1
            continue
        j = i
        while j < n and still[j]:
            j += 1
        zuviel = (j - i) * h - int(max_s * sr)
        if i > 0 and j < n and zuviel > 0:   # nur Stillen im Satz, Ränder regelt die Kappung in synth_satz
            schnitte.append((i * h + int(max_s * sr) // 2, zuviel))
        i = j
    if not schnitte:
        return a, lambda t: t
    teile, pos = [], 0
    for st, ln in schnitte:
        teile.append(a[pos:st])
        pos = st + ln
    teile.append(a[pos:])

    def abb(t):
        x = t * sr
        return (x - sum(min(ln, max(0.0, x - st)) for st, ln in schnitte)) / sr
    return np.concatenate(teile), abb


def synth_satz(voice, text, tempo=1.0, max_innen=None):
    """(int16-Audio, Samplerate, Wortzeiten). Wortzeiten: [(wort, t0, t1)] relativ zum Satzstart (Phonem-Timings des
    Kokoro-Modells mit `duration`-Ausgang) oder None (Modell ohne Timings, leere Timings): dann wortzeiten()."""
    import numpy as np
    zeiten = []
    if hasattr(voice.kokoro, "create_timed"):
        samples, sr, zeiten = voice.kokoro.create_timed(text, voice=voice.name, speed=1.0 / tempo, lang=voice.sprache)
    else:
        samples, sr = voice.kokoro.create(text, voice=voice.name, speed=1.0 / tempo, lang=voice.sprache)
    if not len(samples):
        raise ReelFehler(f"Kokoro lieferte kein Audio für: {text!r}")
    a = (np.clip(samples, -1, 1) * 32767).astype(np.int16)
    idx = np.flatnonzero(np.abs(a.astype(np.int32)) > 400)
    von = 0
    if idx.size:
        von = max(0, idx[0] - STILLE_VOR)
        a = a[von: idx[-1] + STILLE_NACH]
    a_lang = len(a)
    a, abb = kuerze_stille(a, sr, max_innen)
    try:
        tok = getattr(voice.kokoro, "tokenizer", None)
        ph = (lambda w: tok.phonemize(w, voice.sprache)) if tok is not None and hasattr(tok, "phonemize") else None
        wz = phonem_wortzeiten(zeiten, text, von / sr, a_lang / sr, ph)
        if wz and len(a) != a_lang:
            wz = [(w, abb(t0), abb(t1)) for w, t0, t1 in wz]
    except Exception as e:
        log.info("Phonem-Wortzeiten nicht möglich (%s): Silbenschätzung", type(e).__name__)
        wz = None
    return a, sr, wz


def saetze(text):
    return [s for s in re.split(r"(?<=[.!?])\s+", sauber(text)) if s]


def baue_stimme(segmente, voice, wav_pfad, tempo=1.0):
    """Setzt seg['start'], seg['dauer'], seg['woerter'] und schreibt voice.wav. Rückgabe: Gesamtdauer Stimme."""
    import numpy as np
    stuecke, t, sr = [], VORLAUF, 24000
    for seg in segmente:
        seg["start"], seg["woerter"] = t, []
        for s in saetze(seg["sprech"]):
            a, sr, wz = synth_satz(voice, s, tempo)
            d = len(a) / sr
            seg["woerter"] += [(w, t + t0, t + t1) for w, t0, t1 in wz] if wz else wortzeiten(s, t, d)
            stuecke.append((t, a))
            t += d + SATZ_PAUSE
        if not saetze(seg["sprech"]):
            t += STUMME_SZENE   # kein TTS-Aufruf mit leerem Text; Szene nicht auf Dauer 0 fallen lassen
        t += SZENEN_PAUSE - SATZ_PAUSE
        seg["dauer"] = t - seg["start"]
    segmente[0]["start"], segmente[0]["dauer"] = 0.0, segmente[0]["dauer"] + VORLAUF  # Hook ab Frame 1 sichtbar
    gesamt = np.zeros(int((t + NACHLAUF) * sr), dtype=np.int16)
    for ts, a in stuecke:
        i = int(ts * sr)
        gesamt[i:i + len(a)] = a
    with wave.open(str(wav_pfad), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(gesamt.tobytes())
    return t + NACHLAUF


OUTRO_HOEHE_MAX = 700   # höchste Textebene des Schlussbilds (Unterkante spätestens y 950, Handle-Ebene y 960-1060)
OUTRO_UNTEN = 950
OUTRO_ALT = ("Save this *for later*", "Save this for later.")   # bisheriger Schluss (kein/ungültiges outro)
OUTRO_MAX_WOERTER = 9        # gesprochen (Vertrag Welle 1)
OUTRO_MAX_BILD_WOERTER = 14  # Schlussbild
_OUTRO_VERBOTEN = re.compile(r"https?://|www\.|\blink in (?:the )?bio\b|\bdms?\b|\bcomment\s+\S", re.I)   # kein Link, kein DM-Versprechen, kein "Comment X"


def outro_aus(dreh):
    """(bild, sprech) aus dreh["outro"] = {"bild", "sprech"} oder None (fehlt/ungültig: alter Schluss, kein neuer Aufruf).
    Gültig: beide Texte nicht leer, sprech höchstens OUTRO_MAX_WOERTER Wörter, Bild höchstens OUTRO_MAX_BILD_WOERTER, kein Link/DM/Comment-Aufruf.
    Sternchen im Sprechtext fallen weg, im Bild bleibt genau eine Markierung (*Wort*), mehr oder offene Paare: keine Markierung."""
    o = dreh.get("outro") if isinstance(dreh, dict) else None
    if not isinstance(o, dict):
        return None
    bild, sprech = o.get("bild"), o.get("sprech")
    if not isinstance(bild, str) or not isinstance(sprech, str):
        return None
    bild = " ".join(bild.split())
    sprech = " ".join(sprech.replace("*", "").split())
    if not bild.replace("*", "").strip() or not sprech:
        return None
    if len(sprech.split()) > OUTRO_MAX_WOERTER or len(bild.replace("*", "").split()) > OUTRO_MAX_BILD_WOERTER:
        return None
    if _OUTRO_VERBOTEN.search(bild) or _OUTRO_VERBOTEN.search(sprech):
        return None
    if bild.count("*") not in (0, 2):
        bild = bild.replace("*", "")
    return bild, sprech


def wort_schluss_aus(dreh):
    """(bild, sprech) des Wort-Schlusses oder None. Gilt nur, wenn dreh["wort_schluss"] genau dem entspricht, was
    breitentest.wort_schluss für das Wort ergibt (nur der Code setzt es; alles Abweichende, auch vom Modell, zählt nicht)."""
    ws = dreh.get("wort_schluss") if isinstance(dreh, dict) else None
    if not isinstance(ws, dict):
        return None
    try:
        soll = breitentest.wort_schluss(ws.get("wort"))
    except ValueError:
        return None
    return (soll["bild"], soll["sprech"]) if ws == soll else None


def glow_renderer():
    """GlowRenderer mit größerem Spielraum für das Schlussbild: glow.py gibt dem Schlusstitel nur (112, 92) und höchstens zwei Zeilen,
    ein langer outro-Text liefe in das Lesezeichen (y 560). Hier: weiter bis Schrift 56, bis die Ebene über y 550 endet.
    Der alte Text 'Save this for later' bleibt bei 112 (pixelgleich). TODO: nach Änderung in glow._szene (outro) entfällt das."""
    from .glow import GlowRenderer

    class GlowMitOutro(GlowRenderer):
        def _titel(self, text, groessen):
            if tuple(groessen) != (112, 92):   # nur der Schlusstitel (glow._szene, art == "outro")
                return super()._titel(text, groessen)
            for g in (112, 92, 76, 66, 56):
                e = text_ebene(text.upper(), font("Inter", g, 900), 900, (255, 255, 255), None, self.acc, zeilenhoehe=1.12)
                if e.height <= 300:
                    break
            return e
    return GlowMitOutro


def segmente_aus(dreh):
    """Intro (Titelbild, spricht den Hook), Inhaltsszenen, Schluss: Wort-Schluss, dreh["outro"] (sonst 'Save this for later')."""
    doppelt = bool(dreh["szenen"]) and texte.gleicher_satz(dreh["szenen"][0].get("sprechertext"), dreh["hook"]) \
        and not any(dreh["szenen"][0].get(k) for k in ("code", "liste", "zustand", "ui"))   # Szene 1 wiederholt nur den Hook: ganz überspringen
    szenen = dreh["szenen"][1:] if doppelt else dreh["szenen"]   # Renderer nummeriert Inhaltsszenen selbst neu (nr), keine Kopplung an dreh["szenen"]-Index
    segs = [{"bild": dreh["titel_hook"], "sprech": dreh["hook"], "code": None, "liste": None, "art": "intro",
             "kategorie": dreh.get("kategorie", "AI workflows"), "serie": dreh.get("serie", "AI workflows, one tip at a time"), "handle": dreh.get("handle"),
             "punkte": [s["bildtext"] for s in szenen]}]
    for i, s in enumerate(szenen):
        sprech = s.get("sprechertext", "")
        if i == 0 and not doppelt and texte.gleicher_satz(sprech, dreh["hook"]):
            sprech = ""   # Szene 1 wiederholt den Hook, trägt aber Bild-Beat (code/liste/zustand/ui): bleibt stumm (STUMME_SZENE)
        segs.append({"bild": s["bildtext"], "sprech": sprech, "code": s.get("code"),
                     "liste": s.get("liste"), "art": "inhalt",
                     "zustand": s.get("zustand"), "ui": s.get("ui")})
    bild, sprech = wort_schluss_aus(dreh) or outro_aus(dreh) or OUTRO_ALT
    segs.append({"bild": bild, "sprech": sprech, "code": None, "liste": None, "art": "outro",
                 "handle": dreh.get("handle")})
    return segs


# ---------- Hintergrund, Musik ----------
def blob_hintergrund_init(kw=108, kh=192):
    """Vorberechnung für den bewegten Stil-B-Hintergrund (niedrige Auflösung, wird weich hochskaliert)."""
    import numpy as np
    yy, xx = np.mgrid[0:kh, 0:kw]
    return {"x": xx / kw, "y": yy / kh}


# (Farbe, Radius, Mittelpunkt x/y, Amplitude x/y, Tempo x/y, Phase): zartes Blau, Violett, Pfirsich, Mint
BLOBS = [((120, 170, 255), 0.34, 0.25, 0.20, 0.22, 0.14, 0.11, 0.09, 0.0),
         ((178, 150, 255), 0.30, 0.75, 0.35, 0.20, 0.16, 0.08, 0.12, 1.7),
         ((255, 184, 150), 0.32, 0.30, 0.72, 0.22, 0.15, 0.10, 0.07, 3.1),
         ((140, 215, 240), 0.28, 0.78, 0.82, 0.18, 0.13, 0.12, 0.10, 4.6),
         ((205, 170, 255), 0.26, 0.50, 0.52, 0.25, 0.20, 0.07, 0.13, 5.9)]


def blob_frame(t, g, milch=None, design=None):
    """Sanft wandernde Farbflächen auf fast weißem Grund, darüber weiße Milchglas-Schicht -> RGBA-Bild."""
    import numpy as np
    d = design_voll(design)
    milch = d["milch"] if milch is None else milch
    basis = np.array(rgb(d["hintergrund"]), dtype=np.float32)
    out = np.empty(g["x"].shape + (3,), dtype=np.float32)
    out[:] = basis
    for farbe, r, cx, cy, ax, ay, vx, vy, ph in BLOBS:
        mx = cx + ax * math.sin(t * vx * 2 * math.pi / 3 + ph)
        my = cy + ay * math.cos(t * vy * 2 * math.pi / 3 + ph * 1.3)
        w = np.exp(-(((g["x"] - mx) / r) ** 2 + ((g["y"] - my) / (r * 0.75)) ** 2) * 1.6) * 0.85
        out += w[..., None] * (np.array(farbe, dtype=np.float32) - basis)
    out = np.clip(out * (1 - milch) + 255 * milch, 0, 255).astype(np.uint8)
    klein = Image.fromarray(out, "RGB")
    return klein.resize((W, H), Image.BICUBIC).convert("RGBA")


def synth_musik(ziel, sekunden=48):
    """Ruhige Pad-Spur komplett per ffmpeg-Synthese (Sinus-Akkorde Am-F-C-G), kein Fremdmaterial."""
    akkorde = [(110, 220, 261.63, 329.63), (87.31, 174.61, 261.63, 349.23),
               (130.81, 261.63, 329.63, 392.0), (98.0, 196.0, 293.66, 392.0)]
    seg = sekunden / len(akkorde)
    eingaben, teile = [], []
    for i, ak in enumerate(akkorde):
        for f in ak:
            eingaben += ["-f", "lavfi", "-t", f"{seg + 1}", "-i", f"sine=frequency={f}:sample_rate=44100"]
        teile.append("".join(f"[{i * 4 + k}:a]" for k in range(4)) +
                     f"amix=inputs=4:normalize=0,volume=0.5,afade=t=in:d=2,afade=t=out:st={seg - 1:.1f}:d=2,"
                     f"adelay={int(i * (seg - 1) * 1000)}|{int(i * (seg - 1) * 1000)}[c{i}]")
    fc = ";".join(teile) + ";" + "".join(f"[c{i}]" for i in range(4)) + \
        f"amix=inputs=4:normalize=0,lowpass=f=900,tremolo=f=0.15:d=0.3,aecho=0.8:0.6:700:0.3,volume=0.9,afade=t=in:d=1.5[a]"
    cmd = [ffmpeg_exe(), "-y", "-v", "error", *eingaben, "-filter_complex", fc, "-map", "[a]", "-t", str(sekunden),
           "-ac", "2", "-c:a", "aac", "-b:a", "128k", str(ziel)]
    subprocess.run(cmd, check=True)
    return Path(ziel)


def waehle_musik(musik_dir, datum_index, arbeitsdir):
    dateien = sorted(p for p in Path(musik_dir).glob("*") if p.suffix.lower() in (".m4a", ".mp3", ".wav", ".ogg"))
    if dateien:
        return dateien[datum_index % len(dateien)]
    return synth_musik(Path(arbeitsdir) / "musik_synth.m4a")


# ---------- Bilder ----------
def weicher_hintergrund(design=None):
    """Fast weiß mit zartem Blau/Violett; größer als das Bild, damit er langsam driften kann."""
    from PIL import ImageFilter
    w, h = W + 160, H + 240
    img = Image.new("RGB", (w // 4, h // 4), rgb(design_voll(design)["hintergrund"]))
    d = ImageDraw.Draw(img)
    for cx, cy, r, c in ((0.15, 0.12, 0.45, (205, 223, 255)), (0.95, 0.35, 0.40, (226, 214, 255)),
                         (0.2, 0.85, 0.5, (214, 232, 255)), (0.9, 0.95, 0.35, (233, 222, 255))):
        d.ellipse([w // 4 * (cx - r), h // 4 * (cy - r * 0.6), w // 4 * (cx + r), h // 4 * (cy + r * 0.6)], fill=c)
    return img.filter(ImageFilter.GaussianBlur(40)).resize((w, h), Image.BICUBIC).convert("RGBA")


def karte(breite, hoehe, radius=44, alpha=185, design=None):
    """Milchige Glas-Karte: weicher Schatten, Verlauf von oben nach unten, feiner heller Rand + Glanzkante.
    Bild hat GM Rand rundum (Schatten); Karte beginnt bei (GM, GM)."""
    from PIL import ImageFilter
    e = Image.new("RGBA", (breite + 2 * GM, hoehe + 2 * GM), (0, 0, 0, 0))
    sch = Image.new("RGBA", e.size, (0, 0, 0, 0))
    ImageDraw.Draw(sch).rounded_rectangle([GM, GM + 22, GM + breite, GM + hoehe + 22], radius, fill=(40, 60, 120, 60))
    e.alpha_composite(sch.filter(ImageFilter.GaussianBlur(26)))
    fl = Image.new("RGBA", (breite, hoehe))
    fd = ImageDraw.Draw(fl)
    wz = rgb(design_voll(design)["weiss"])
    for y in range(hoehe):
        fd.line([(0, y), (breite, y)], fill=(*wz, int(alpha + 40 * (1 - y / hoehe)) if alpha < 215 else alpha))
    m = Image.new("L", (breite, hoehe), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, breite - 1, hoehe - 1], radius, fill=255)
    e.paste(fl, (GM, GM), m)
    d = ImageDraw.Draw(e)
    d.rounded_rectangle([GM, GM, GM + breite - 1, GM + hoehe - 1], radius, outline=(255, 255, 255, 235), width=2)
    d.arc([GM + 3, GM + 3, GM + 2 * radius, GM + 2 * radius], 180, 270, fill=(255, 255, 255, 255), width=2)
    d.line([(GM + radius, GM + 2), (GM + breite - radius, GM + 2)], fill=(255, 255, 255, 255), width=2)
    return e


def untertitel_ebene(gruppe, aktiv, f, design=None):
    """Wort-Untertitel (1-3 Wörter) auf heller Glaspille: dunkle Schrift, aktives Wort Apple-Blau."""
    from PIL import ImageFilter
    dz = design_voll(design)
    acc, ink = rgb(dz["akzent"]), rgb(dz["ink"])
    toks = [(w, i == aktiv) for i, w in enumerate(gruppe)]
    zeilen = umbrechen(toks, f, 820)
    lh = int(f.size * 1.2)
    sp = f.getlength(" ")
    bs = [sum(f.getlength(t[0]) for t in z) + sp * (len(z) - 1) for z in zeilen]
    pw, ph = int(max(bs) + 90), lh * len(zeilen) + 34
    img = Image.new("RGBA", (W, ph + 2 * GM), (0, 0, 0, 0))
    x0, y0 = (W - pw) // 2, GM
    sch = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(sch).rounded_rectangle([x0, y0 + 14, x0 + pw, y0 + ph + 14], ph // 2, fill=(30, 50, 110, 70))
    img.alpha_composite(sch.filter(ImageFilter.GaussianBlur(18)))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([x0, y0, x0 + pw, y0 + ph], min(ph // 2, 60), fill=(255, 255, 255, 232), outline=(255, 255, 255, 255), width=2)
    for i, z in enumerate(zeilen):
        x = (W - bs[i]) / 2
        for w, m in z:
            d.text((x, y0 + 14 + i * lh), w, font=f, fill=acc if m else ink)
            x += f.getlength(w) + sp
    return img


def untertitel_gruppen(woerter, n=3, max_zeichen=17):
    """Gruppen aus 1-3 Wörtern; neue Gruppe bei Satzende oder wenn die Zeichen zu viele werden."""
    gr, cur = [], []
    for w in woerter:
        if cur and sum(len(x[0]) for x in cur) + len(w[0]) > max_zeichen:
            gr.append(cur)
            cur = []
        cur.append(w)
        if len(cur) >= n or w[0][-1] in ".!?":
            gr.append(cur)
            cur = []
    if cur:
        gr.append(cur)
    return gr


UNTERTITEL_VARIANTEN = ("gruppe", "zeile")
ZEILE_FONT, ZEILE_PAD, ZEILE_GAP, ZEILE_MAX_B, ZEILE_HOEHE = 68, 14, 14, 900, 100


def _norm_wort(w):
    return re.sub(r"[^a-z0-9]", "", w.lower())


def markierte_woerter(seg):
    """Normalisierte Schlüsselwörter einer Szene: mit *Sternchen* markierte Wörter aus Bildtext und Sprechertext."""
    out = set()
    for q in (seg.get("bild"), seg.get("sprech")):
        if isinstance(q, str):
            out |= {_norm_wort(w) for w, m in tokens(q) if m}
    out.discard("")
    return out


def zeile_breite(woerter, f=None):
    """Breite einer Untertitel-Zeile (Wörter in Boxen) für Strings oder (wort, ...)-Tupel."""
    f = f or font("Inter", ZEILE_FONT, 700)
    ws = [f.getlength(w if isinstance(w, str) else w[0]) + 2 * ZEILE_PAD for w in woerter]
    return sum(ws) + ZEILE_GAP * (len(ws) - 1)


def untertitel_gruppen_zeile(woerter, n=5, max_breite=ZEILE_MAX_B):
    """Gruppen für die Variante `zeile`: bis n Wörter, Breite höchstens max_breite (68 px Inter Bold), neue Gruppe bei Satzende."""
    f = font("Inter", ZEILE_FONT, 700)
    gr, cur = [], []
    for w in woerter:
        if cur and zeile_breite(cur + [w], f) > max_breite:
            gr.append(cur)
            cur = []
        cur.append(w)
        if len(cur) >= n or w[0][-1] in ".!?":
            gr.append(cur)
            cur = []
    if cur:
        gr.append(cur)
    return gr


def untertitel_zeile(gruppe, aktiv, f, design=None):
    """Variante `zeile` (Entwurf V2, Zeile mit Box): Wörter in einer Zeile ohne Pille; aktives Wort in gefüllter Box
    (glow: weiß mit dunkler Schrift; hell: Akzent mit weißer Schrift), übrige grau, Schlüsselwörter in Akzentfarbe.
    gruppe: Liste von Wort oder (Wort, schluessel). Ebene 1080 x (100 + 120), Box-Oberkante bei y 60 (gleiche Lage wie glow.untertitel_ebene)."""
    from PIL import ImageFilter
    dz = design_voll(design)
    glow = dz["look"] == "glow"
    acc = rgb(dz["akzent"])
    grau = (160, 160, 160) if glow else rgb(dz["grau"])
    items = [(g, False) if isinstance(g, str) else (g[0], bool(g[1])) for g in gruppe]
    f = font("Inter", ZEILE_FONT, 700)
    ws = [f.getlength(t) + 2 * ZEILE_PAD for t, _ in items]
    gesamt = sum(ws) + ZEILE_GAP * (len(ws) - 1)
    e = Image.new("RGBA", (W, ZEILE_HOEHE + 120), (0, 0, 0, 0))
    x0, y = (W - gesamt) / 2, 60
    if glow:   # weicher Schein hinter der aktiven Box
        gl, x = Image.new("RGBA", e.size, (0, 0, 0, 0)), x0
        for i, w in enumerate(ws):
            if i == aktiv:
                ImageDraw.Draw(gl).rounded_rectangle([x, y, x + w, y + ZEILE_HOEHE], 26, fill=acc + (110,))
            x += w + ZEILE_GAP
        e.alpha_composite(gl.filter(ImageFilter.GaussianBlur(20)))
    d, x = ImageDraw.Draw(e), x0
    for i, ((t, key), w) in enumerate(zip(items, ws)):
        if i == aktiv:
            d.rounded_rectangle([x, y, x + w, y + ZEILE_HOEHE], 26, fill=(255, 255, 255) if glow else acc)
            col = (8, 8, 10) if glow else (255, 255, 255)
        else:
            col = acc if key else grau
        d.text((x + ZEILE_PAD, y + ZEILE_HOEHE / 2), t, font=f, fill=col, anchor="lm")
        x += w + ZEILE_GAP
    return e


def liste_karte(items, num_size, txt_size, n_sicht, breite=900, hmax=None, design=None, min_txt=None):
    """Glas-Karte mit nummerierter Liste; n_sicht Zeilen sichtbar (Platz für alle reserviert). Rand GM.
    Mit hmax schrumpft die Schrift in 10-%-Schritten, bis die Karte passt; ohne min_txt stoppt sie bei txt_size <= 28 (Karte bleibt dann höher),
    mit min_txt nie unter min_txt (Karte bleibt dann höher)."""
    dz = design_voll(design)
    acc, ink = rgb(dz["akzent"]), rgb(dz["ink"])
    while True:
        fn, ft = font("Inter", num_size, 700), font("Inter", txt_size, 600)
        zeilen = [umbrechen([(w, False) for w in sauber(t).split()], ft, breite - 2 * 44 - num_size - 30) for t in items]
        lh = int(txt_size * 1.2)
        hoehen = [max(int(num_size * 1.2), lh * len(z)) + 20 for z in zeilen]
        hg = sum(hoehen) + 64
        if hmax is None or hg <= hmax or txt_size <= (28 if min_txt is None else min_txt):
            break
        if min_txt is None:   # alte Schrittfolge, unverändert (Karussell, Inhaltsliste)
            num_size, txt_size = int(num_size * 0.9), int(txt_size * 0.9)
        else:   # letzter Schritt endet genau bei min_txt
            neu = max(int(txt_size * 0.9), min_txt)
            num_size, txt_size = int(num_size * neu / txt_size), neu
    e = karte(breite, hg, design=design)
    d = ImageDraw.Draw(e)
    y = GM + 32
    for i, (z, h) in enumerate(zip(zeilen, hoehen)):
        if i < n_sicht:
            d.text((GM + 44, y), str(i + 1), font=fn, fill=acc)
            for k, zl in enumerate(z):
                d.text((GM + 44 + num_size + 30, y + k * lh + ((int(num_size * 1.2) - lh) // 2 if len(z) == 1 else 0)),
                       " ".join(t[0] for t in zl), font=ft, fill=ink)
        y += h
    return e


# Titel-Ebene ist bei y 650 zentriert; unten endet sie vor der Karte (y 960, Rand 10 px -> y 950), also Halbhöhe <= 300 -> Höhe <= 600
# (oben dann y >= 350, unter der Kategorie bei y 300). 3 Zeilen bei 160 px messen 588 px.
TITEL_HOEHE_MAX = 600
TITEL_NOTSTUFEN = (88, 76, 64, 52, 44, 36)   # unter der kleinsten Stufe weiter verkleinern, bis jedes Wort <= 880 px passt (sonst abgeschnitten)
# Stil B (hell): Lage von Szenennummer und Bildtext (_layout_b); Oberkante = Sicherheitsrand oben (siehe SUB_Y), Unterkante aus dem Untertitel
B_NUM_Y, B_TEXT_Y = 560, 860
B_ABSTAND = 30          # Nummer-Unterkante mindestens so weit über der Text-Oberkante
B_OBEN = 220            # Block beginnt frühestens hier
B_RAND_UNTEN = 20       # Abstand Bildtext-Unterkante zur Untertitel-Pille
B_SCHRIFT_STEP, B_SCHRIFT_MIN = 8, 72
B_SCHRIFT_NOT = (64, 56, 48, 40)   # nur wenn der Block auch bei B_SCHRIFT_MIN nicht zwischen B_OBEN und Untertitelzone passt
TITEL_GROESSEN = {"kurz": (240, 210, 180, 160), "lang": (140, 120, 100)}   # Titelbild Frame 0 je hooktext


class Renderer:
    hg3d = None          # bewegter 3D-Hintergrund (hintergrund3d.HG3D) oder None = Hintergrund wie bisher
    hg3d_fehler = None   # Kurztext, falls der Loop mitten im Render ausfiel (danach normaler Hintergrund)

    def __init__(self, stil, segmente, gesamt, design=None, untertitel="gruppe", hooktext=None, hg3d=None):
        self.hg3d = hg3d
        self.hooktext = hooktext
        self.stil, self.segs, self.gesamt = stil, segmente, gesamt
        self.untertitel = untertitel if untertitel in UNTERTITEL_VARIANTEN else "gruppe"
        self.design = design_voll(design)
        self.acc, self.ink, self.grau = (rgb(self.design[k]) for k in ("akzent", "ink", "grau"))
        self.gruppen = []   # Intro und Inhalt getrennt gruppiert: keine Gruppe über die Titelkarte hinweg; Untertitel ab dem ersten Wort
        for arten in (("intro",), ("inhalt",)):
            if self.untertitel == "zeile":   # Wörter als (wort, t0, t1, schluessel)
                woerter = []
                for s in segmente:
                    if s["art"] in arten:
                        mk = markierte_woerter(s)
                        woerter += [(w[0], w[1], w[2], _norm_wort(w[0]) in mk) for w in s["woerter"]]
                self.gruppen += untertitel_gruppen_zeile(woerter)
            else:
                self.gruppen += untertitel_gruppen([w for s in segmente if s["art"] in arten for w in s["woerter"]],
                                                   max_zeichen=SUB_MAX_ZEICHEN_INTRO if arten == ("intro",) else 17)
        glow = self.design["look"] == "glow"
        self.hg = weicher_hintergrund(self.design) if stil == "A" and not glow else None   # B: bewegte Blobs (blob_frame)
        self.blob = blob_hintergrund_init() if stil == "B" and not glow else None
        self._cache = {}
        self.sub_f = font("Inter", 84, 700)
        n = 0
        for s in segmente:
            if s["art"] == "inhalt":
                n += 1
                s["nr"] = n
            if not glow:
                self._vorbereiten(s)
        self.glow = None
        if glow:
            self.glow = glow_renderer()(self)

    def _outro_ebene(self, bild):
        """Schlussbild: Schrift 104 abwärts, bis die Ebene höchstens OUTRO_HOEHE_MAX hoch ist; Standardtext bleibt 104 (eine Zeile)."""
        for g in (104, 88, 76, 64, 56):
            e = text_ebene(bild, font("Inter", g, 700), 900, self.ink, None, self.acc)
            if e.height <= OUTRO_HOEHE_MAX:
                break
        return e

    def _vorbereiten(self, s):
        if s["art"] == "intro":
            s["ebene"] = self._titelbild(s)
        elif s["art"] == "outro":
            s["ebene"] = self._outro_ebene(s["bild"])
            if s.get("handle"):   # dezent, nur in den letzten Sekunden
                s["handle_e"] = text_ebene(s["handle"], font("Inter", 52, 600), 900, self.grau, None, self.grau)
        elif self.stil == "A":
            if s["liste"]:
                s["ebene"] = text_ebene(s["bild"], font("Inter", 80, 700), 900, self.ink, None, self.acc)
            else:
                s["term"] = self._terminal_layout(s)
        else:
            self._layout_b(s)

    def _layout_b(self, s):
        """Stil B (hell): Szenennummer und Bildtext als Block. Normalfall Nummer-Mitte y 560, Text-Mitte y 860 (Schrift = schrift_titel).
        Hält zwischen Nummer-Unterkante und Text-Oberkante nicht B_ABSTAND px, wird die Textschrift in B_SCHRIFT_STEP-Schritten bis B_SCHRIFT_MIN
        verkleinert; reicht das nicht, rückt der Block (Text bleibt unter der Nummer) nach oben, höchstens bis zur Oberkante y B_OBEN.
        Die Unterkante bleibt über der Untertitelzone (B_UNTEN); weitere Notstufen unter B_SCHRIFT_MIN nur, wenn der Block sonst nicht passt."""
        num = text_ebene(str(s["nr"]), font("Inter", 130, 700), 300, self.acc, None, self.acc)
        hn = num.height
        gr = self.design["schrift_titel"]
        stufen = list(range(gr, B_SCHRIFT_MIN - 1, -B_SCHRIFT_STEP)) if gr > B_SCHRIFT_MIN else [gr]
        if stufen[-1] > B_SCHRIFT_MIN:
            stufen.append(B_SCHRIFT_MIN)
        stufen += list(B_SCHRIFT_NOT)
        for g in stufen:
            e = text_ebene(s["bild"], font("Inter", g, 700), 900, self.ink, None, self.acc, zeilenhoehe=1.12)
            num_y, text_y = B_NUM_Y, B_TEXT_Y
            if text_y - e.height / 2 - (num_y + hn / 2) >= B_ABSTAND and text_y + e.height / 2 <= self._b_unten():
                break   # Normalposition passt
            if g > B_SCHRIFT_MIN:
                continue   # erst verkleinern, dann verschieben
            oben = max(B_TEXT_Y - e.height / 2, num_y + hn / 2 + B_ABSTAND)   # Text-Oberkante (nicht höher als bisher, nie in die Nummer)
            ueber = oben + e.height - self._b_unten()
            num_y, text_y = B_NUM_Y - max(0.0, ueber), oben + e.height / 2 - max(0.0, ueber)
            if num_y - hn / 2 >= B_OBEN:
                break
        s["ebene"], s["num"], s["num_y"], s["text_y"] = e, num, num_y, text_y

    def _b_unten(self):
        """Obergrenze der Untertitelzone: Oberkante der höchsten Untertitel-Pille (2 Zeilen, siehe untertitel_ebene) abzüglich B_RAND_UNTEN."""
        lh = int(self.sub_f.size * 1.2)
        return SUB_Y - (2 * lh + 34) / 2 - B_RAND_UNTEN

    def _titelbild(self, s):
        """Einheitliches Titelbild (Frame 1): Kategorie klein blau, Titel groß dunkel + blaues Schlüsselwort,
        Glas-Karte mit Inhaltsliste, Serien-Zeile. Karte und Serie liegen innerhalb der 380-px-Unterkante."""
        e = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(e)
        d.text((W / 2, 300), s["kategorie"], font=font("Inter", 46, 600), fill=self.acc, anchor="mm")
        stufen = [("kurz", g) for g in TITEL_GROESSEN["kurz"]] if self.hooktext == "kurz" else []
        stufen += [("lang", g) for g in TITEL_GROESSEN["lang"] + TITEL_NOTSTUFEN]   # kurz: passt keine große Stufe (langes Wort), weiter mit lang-Stufen

        def ebene(art, gr):
            zh = 1.15 if art == "kurz" else 1.05   # kurz: mehr Zeilenhöhe, damit Unterlängen (g) nicht abgeschnitten werden
            return text_ebene(s["bild"], font("Inter", gr, 700), 900, self.ink, None, self.acc, zeilenhoehe=zh), zh

        def passt(t, zh, art, gr):
            f = font("Inter", gr, 700)
            hoch = t.height <= min(3 * int(gr * zh) + 40, TITEL_HOEHE_MAX)   # bis 3 Zeilen
            breit = all(f.getlength(w) <= 880 for w in s["bild"].replace("*", "").split())   # kein Wort breiter als die Ebene
            klein = gr <= TITEL_GROESSEN["lang"][-1] and t.height <= TITEL_HOEHE_MAX   # ab der kleinsten lang-Stufe zählt Breite und Höhe <= TITEL_HOEHE_MAX (sonst ragt der Titel über TITEL_OBEN_MIN)
            return breit, breit and (hoch or klein)

        def lage(t, kh):
            """(Titel-Mitte, Karten-Oberkante): Titel und Karte rücken bei hoher Karte nach oben, damit darunter der Untertitel (Mitte y SUB_Y_INTRO) Platz hat."""
            mitte, ktop = 650, 960
            if ktop + kh > KARTE_ENDE_ZIEL:
                ktop = KARTE_ENDE_ZIEL - kh
                mitte = min(mitte, ktop - 20 - t.height // 2)
                if mitte - t.height // 2 < TITEL_OBEN_MIN:
                    mitte = TITEL_OBEN_MIN + (t.height + 1) // 2   # Oberkante genau TITEL_OBEN_MIN (int(mitte - Höhe / 2))
                    ktop = TITEL_OBEN_MIN + t.height + 20
            return mitte, ktop

        i0 = next((i for i, (art, gr) in enumerate(stufen) if passt(*ebene(art, gr), art, gr)[1]), len(stufen) - 1)
        k1 = liste_karte(s["punkte"], 52, 42, 99, hmax=470, design=self.design)   # Normalfall
        for i in range(i0, len(stufen)):
            art, gr = stufen[i]
            t, zh = ebene(art, gr)
            if i > i0 and not passt(t, zh, art, gr)[0]:
                continue   # kleinere Stufe nur, wenn kein Wort breiter als die Ebene
            k = k1
            mitte, ktop = lage(t, k.height - 2 * GM)
            if ktop + k.height - 2 * GM > KARTE_ENDE_MAX:   # Karte zu hoch: wirklich verfügbare Höhe unter diesem Titel, Schrift bis KARTE_TXT_MIN
                frei = KARTE_ENDE_MAX - TITEL_OBEN_MIN - t.height - 20
                k = liste_karte(s["punkte"], 52, 42, 99, hmax=frei, design=self.design, min_txt=KARTE_TXT_MIN)
                mitte, ktop = lage(t, k.height - 2 * GM)
            if ktop + k.height - 2 * GM <= KARTE_ENDE_MAX:
                break   # passt; sonst nächste (kleinere) Titelstufe, bei der letzten bleibt es beim kleinsten Ergebnis
        self.titel_groesse = gr
        kh = k.height - 2 * GM
        if ktop + kh > KARTE_ENDE_MAX:   # nur bei Titel ueber texte.MAX_WOERTER_TITEL Woertern (pruefe_drehbuch lehnt ab) oder Wort breiter als die Ebene
            log.warning("Titelbild: Karte endet bei y %d (Grenze %d), Titel %r", ktop + kh, KARTE_ENDE_MAX, s["bild"][:60])
        e.alpha_composite(t, (int((W - t.width) / 2), int(mitte - t.height / 2)))
        e.alpha_composite(k, (90 - GM, ktop - GM))
        s["karte_unten"] = ktop + kh   # Unterkante der Karte (Test: Untertitel darunter)
        s["titel_oben"] = int(mitte - t.height / 2)   # Oberkante der Titel-Ebene (Test: >= TITEL_OBEN_MIN)
        d.text((W / 2, SERIE_Y_INTRO), s["serie"] + (f"  ·  {s['handle']}" if s.get("handle") else ""), font=font("Inter", 36, 500), fill=self.grau, anchor="mm")
        return e

    def _terminal_layout(self, s):
        f = font("JetBrainsMono", 44, 600)
        cw = f.getlength("M")
        cols = int(780 // cw)
        zeichen, row = [], 0
        for z in umbrechen_zeichen(s["bild"], cols - 2):
            zeichen.append(("> ", 0, row, "prompt"))
            for ch, m, c in z:
                zeichen.append((ch, c + 2, row, "mark" if m else "text"))
            row += 1
        if s["code"]:
            teile = umbrechen_text(s["code"], cols - 2)
            for k, t in enumerate(teile):
                zeichen.append(("$ " if k == 0 else "  ", 0, row, "prompt"))
                for c, ch in enumerate(t):
                    zeichen.append((ch, c + 2, row, "code"))
                row += 1
        return {"f": f, "cw": cw, "zeichen": zeichen, "hoehe": 130 + row * 70, "n": sum(1 for z in zeichen if z[3] != "prompt")}

    def seg_bei(self, t):
        akt = self.segs[0]
        for s in self.segs:
            if s["start"] <= t:
                akt = s
        return akt

    def hg3d_aus(self, fehler):
        """Loop ausgefallen: Kurztext merken, ab jetzt normaler Hintergrund (nie ein Ausfall des Reels)."""
        from . import hintergrund3d
        self.hg3d_fehler = hintergrund3d.kurzfehler(fehler)
        try:
            self.hg3d.schliessen()
        except Exception:
            pass
        self.hg3d = None

    def _grund(self, t):
        if self.hg3d is not None and not self.glow:   # Look hell (A und B): Loop statt Verlauf/Blobs; glow nutzt ihn in glow.py
            try:
                return self.hg3d.frame(t)
            except Exception as e:
                self.hg3d_aus(e)
        if self.hg is None:
            return blob_frame(t, self.blob, design=self.design)
        ox, oy = int(80 + 60 * math.sin(t * 0.35)), int(120 + 90 * math.cos(t * 0.27))
        return self.hg.crop((ox, oy, ox + W, oy + H))

    def frame(self, t):
        if self.glow:
            return self.glow.frame(t)
        s = self.seg_bei(t)
        lt = max(0.0, t - s["start"])
        img = self._grund(t)
        if s["art"] == "intro":
            img.alpha_composite(s["ebene"])           # ohne Animation: Frame 1 lesbar
            self._untertitel(img, t, SUB_Y_INTRO)     # Wort-Untertitel ab dem ersten Wort, unter der Karte
            return img
        if s["art"] == "outro":
            pop(img, s["ebene"], W / 2, min(860, OUTRO_UNTEN - s["ebene"].height / 2), lt)   # mehrzeilig: nach oben, nie in den Handle
            if "handle_e" in s:
                pop(img, s["handle_e"], W / 2, 1010, max(0.0, lt - 0.3))
            return img
        if beat.hat_beat(s):   # Bild-Beat (Paket B/C); bei Fehler bisherige Szene
            if beat.zeichne(img, s, lt, t, self):
                self._untertitel(img, t)
                return img
            img = self._grund(t)
        if self.stil == "A":
            if s["liste"]:
                pop(img, s["ebene"], W / 2, 540, lt)
                n = min(len(s["liste"]), int((lt - 0.3) / 0.4) + 1) if lt >= 0.3 else 0
                key = ("liste", tuple(s["liste"]), n)
                if key not in self._cache:
                    tx = self.design["schrift_text"]
                    self._cache[key] = liste_karte(s["liste"], round(tx * 90 / 64), tx, n, hmax=620, design=self.design)
                img.alpha_composite(self._cache[key], (90 - GM, 700 - GM))
            else:
                self._frame_terminal(img, s, lt)
        else:
            pop(img, s["num"], W / 2, s["num_y"], lt)
            pop(img, s["ebene"], W / 2, s["text_y"], lt)
        self._untertitel(img, t)
        return img

    def _frame_terminal(self, img, s, lt):
        """macOS-artiges Fenster: Glas-Karte, drei Punkte oben links, Mono-Text."""
        tm = s["term"]
        top, h = 520, tm["hoehe"]
        key = ("fenster", h)
        if key not in self._cache:
            e = karte(900, h, radius=28, alpha=225, design=self.design)
            d = ImageDraw.Draw(e)
            for j, c in enumerate(((255, 95, 87), (254, 188, 46), (40, 200, 64))):
                d.ellipse([GM + 30 + j * 40, GM + 28, GM + 52 + j * 40, GM + 50], fill=c)
            self._cache[key] = e
        pop(img, self._cache[key], W / 2, top + h / 2, lt)
        if lt < 0.3:
            return
        d = ImageDraw.Draw(img)
        x0, y0, f, cw = 90 + 40, top + 90, tm["f"], tm["cw"]
        cps = max(18, min(45, tm["n"] / max(0.5, (s["dauer"] - 0.3) * 0.7)))
        n = int((lt - 0.3) * cps)
        gez, letzte = 0, (x0, y0)
        for ch, col, row, art in tm["zeichen"]:
            if art != "prompt":
                if gez >= n:
                    break
                gez += 1
            x, y = x0 + col * cw, y0 + row * 70
            d.text((x, y), ch, font=f, fill={"prompt": (142, 142, 147), "text": self.ink, "mark": self.acc, "code": self.ink}[art])
            letzte = (x + cw, y)
        if int(lt * 2) % 2 == 0:
            d.rectangle([letzte[0] + 4, letzte[1] + 6, letzte[0] + 4 + cw * 0.6, letzte[1] + 58], fill=self.acc)

    def _sub_wahl(self, t):
        """(Gruppe, Index des aktiven Worts) zur Zeit t oder None."""
        for g in self.gruppen:
            if g[0][1] - 0.02 <= t < g[-1][2] + 0.15:
                return g, max((i for i, w in enumerate(g) if w[1] <= t), default=0)

    def _untertitel(self, img, t, y=SUB_Y):
        wahl = self._sub_wahl(t)
        if wahl:
            g, aktiv = wahl
            key = ("sub", self.untertitel, tuple(w[0] for w in g), aktiv) + (tuple(w[3] for w in g) if self.untertitel == "zeile" else ())
            if key not in self._cache:
                self._cache[key] = (untertitel_zeile([(w[0], w[3]) for w in g], aktiv, self.sub_f, self.design) if self.untertitel == "zeile"
                                    else untertitel_ebene([w[0] for w in g], aktiv, self.sub_f, self.design))
            e = self._cache[key]
            img.alpha_composite(e, (0, int(y - e.height / 2)))


def umbrechen_zeichen(text, cols):
    """Zeichenweise Zeilen [(ch, markiert, spalte)] mit Wortumbruch bei cols Zeichen."""
    zeilen, cur, n, vorher = [], [], 0, False
    for wort, m in tokens(text):
        if cur and n + 1 + len(wort) > cols:
            zeilen.append(cur)
            cur, n = [], 0
        if cur:
            cur.append((" ", m and vorher, n))
            n += 1
        vorher = m
        for ch in wort:
            cur.append((ch, m, n))
            n += 1
    return zeilen + ([cur] if cur else [])


def umbrechen_text(text, cols):
    """Zeilen (Strings). Ursprungszeilen und Mehrfach-Leerzeichen bleiben erhalten; Umbruch nur an Leerzeichen,
    nur Wörter länger als cols brechen hart."""
    zeilen = []
    for orig in text.split("\n"):
        cur, anfang = "", True
        for tok in re.split(r"( +)", orig):
            if not tok:
                continue
            if tok[0] == " ":
                if anfang:  # Einrückung der Ursprungszeile bleibt
                    cur = tok[:cols]
                elif cur and len(cur) + len(tok) <= cols:
                    cur += tok
                elif cur and len(cur) < cols:
                    zeilen.append(cur.rstrip())  # Leerraum am Umbruch entfällt
                    cur = ""
                continue
            if cur and len(cur) + len(tok) > cols:
                zeilen.append(cur.rstrip())
                cur = ""
            while len(tok) > cols:
                if cur:
                    zeilen.append(cur.rstrip())
                    cur = ""
                zeilen.append(tok[:cols])
                tok = tok[cols:]
                anfang = False
            cur += tok
            anfang = False
        zeilen.append(cur.rstrip())
    return zeilen


# ---------- ffmpeg ----------
def ffmpeg_exe():
    """Pfad zu ffmpeg: System-ffmpeg, sonst die statische Binärdatei aus dem PyPI-Paket imageio-ffmpeg (kein apt)."""
    pfad = shutil.which("ffmpeg")
    if pfad:
        return pfad
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def _probe_aus_text(text):
    """Streams/Dauer aus der Textausgabe von `ffmpeg -i` (imageio-ffmpeg liefert kein ffprobe), Form wie ffprobe-JSON."""
    info = {"streams": [], "format": {}}
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", text)
    if m:
        info["format"]["duration"] = str(int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)))
    for z in text.splitlines():
        m = re.search(r"Stream #\S+: (Video|Audio): (\w+)(.*)", z)
        if not m:
            continue
        art, codec, rest = m.group(1).lower(), m.group(2), m.group(3)
        st = {"codec_type": art, "codec_name": codec}
        if art == "video":
            g = re.search(r"[, ](\d{2,5})x(\d{2,5})\b", rest)
            f = re.search(r"([\d.]+) fps", rest) or re.search(r"([\d.]+) tbr", rest)
            if g:
                st["width"], st["height"] = int(g.group(1)), int(g.group(2))
            if f:
                st["r_frame_rate"] = f"{round(float(f.group(1)) * 1000)}/1000"
        info["streams"].append(st)
    return info


def ffprobe(pfad):
    exe = shutil.which("ffprobe")
    if exe:
        r = subprocess.run([exe, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(pfad)],
                           capture_output=True, text=True, check=True)
        return json.loads(r.stdout)
    r = subprocess.run([ffmpeg_exe(), "-hide_banner", "-i", str(pfad)], capture_output=True, text=True)  # rc 1 normal
    return _probe_aus_text(r.stderr)


def pruefe_ausgabe(pfad, max_dauer=None):
    max_dauer = max_dauer or MAX_DAUER
    """Fehlerliste: Format laut Plan (1080x1920, 30 fps, H.264+AAC, 8-20 s) plus pruefen.pruefe_video."""
    f = pruefen.pruefe_video(pfad)
    if f:
        return f
    info = ffprobe(pfad)
    v = next((s for s in info["streams"] if s["codec_type"] == "video"), None)
    a = next((s for s in info["streams"] if s["codec_type"] == "audio"), None)
    if not v or v["codec_name"] != "h264":
        f.append("Video nicht H.264")
    else:
        if (v["width"], v["height"]) != (W, H):
            f.append(f"Maße {v['width']}x{v['height']}")
        n, d = map(int, v["r_frame_rate"].split("/"))
        if round(n / d) != FPS:
            f.append(f"fps {n}/{d}")
    if not a or a["codec_name"] != "aac":
        f.append("Ton fehlt/nicht AAC")
    dauer = float(info["format"]["duration"])
    if not MIN_DAUER <= dauer <= max_dauer:
        f.append(f"Dauer {dauer:.1f}s außerhalb {MIN_DAUER:.0f}-{max_dauer:.0f}s")
    return f


def hintergrund_eingabe(stil, dauer):
    """Stil A: statischer heller Grund; Stil B: Hintergrund liegt schon im gepipten Frame (blob_frame)."""
    return ["-f", "lavfi", "-i", f"color=c=0xF5F6FB:s={W}x{H}:r={FPS}:d={dauer:.2f}"], "[0:v]null"


ZIEL_LUFS = -14.0    # integrierte Lautheit, Vorbilder liegen bei -14,1 (Messung scout-2026-12-09), eigene Reels lagen bei -23,4
ZIEL_TP = -1.5       # True Peak in dBTP, Ziel für die fertige Datei
ZIEL_LRA = 11
# Rohmischung: -23 LUFS bei -6 dBTP (Spitzenabstand ca. 17 dB). loudnorm allein erreicht wegen des True-Peak-Ziels nur ca. -17 bis -15 LUFS.
# Darum Drei-Schritt-Kette: (1) Messlauf, (2) Pegelanhebung auf Ziel + Spitzenbegrenzer, (3) Messlauf + loudnorm linear auf -14 / -1,5 dBTP.
LIMIT_LINEAR = 0.7   # Spitzenbegrenzer nach der Anhebung (= -3,1 dBFS), loudnorm hebt danach höchstens ca. 1 dB nach
MAX_ANHEBUNG_DB = 24


def _audio_graph(dauer, wav_idx, musik_idx, bett_fertig=False):
    """Audiozweig bis zum Label [a0] (Stimme + Musikbett, noch nicht normalisiert). wav_idx None = ohne Stimme."""
    musik_vol = 0.063   # -24 dB
    blende = f"afade=t=in:d=0.6,afade=t=out:st={dauer - 1.2:.2f}:d=1.2,volume={musik_vol},"
    if bett_fertig:   # Klangbett der Serie stadt: Pegel und Blenden stecken schon in der Datei
        blende = ""
    fc = (f"[{musik_idx}:a]atrim=0:{dauer:.2f},asetpts=PTS-STARTPTS,{blende}"
          f"aformat=sample_rates=44100:channel_layouts=stereo[m];")
    if wav_idx is not None:
        fc += (f"[{wav_idx}:a]volume=0.8,aformat=sample_rates=44100:channel_layouts=stereo,apad[s];"
               f"[s][m]amix=inputs=2:duration=longest:normalize=0[a0]")
    else:
        fc += "[m]anull[a0]"
    return fc


def _loudnorm(messwerte=None):
    """loudnorm-Filter auf -14 LUFS / -1,5 dBTP. Mit Messwerten (Lauf 1) linear zweistufig, sonst einstufig (dynamisch)."""
    f = f"loudnorm=I={ZIEL_LUFS}:TP={ZIEL_TP}:LRA={ZIEL_LRA}"
    if messwerte:
        f += (f":measured_I={messwerte['input_i']}:measured_TP={messwerte['input_tp']}:measured_LRA={messwerte['input_lra']}"
              f":measured_thresh={messwerte['input_thresh']}:offset={messwerte['target_offset']}:linear=true")
    return f


def _vorstufe(input_i):
    """Pegelanhebung der Rohmischung auf das LUFS-Ziel plus Spitzenbegrenzer (leer, wenn nicht messbar)."""
    if input_i is None:
        return ""
    gain = max(-MAX_ANHEBUNG_DB, min(MAX_ANHEBUNG_DB, ZIEL_LUFS - input_i))
    return f"volume={gain:.2f}dB,alimiter=limit={LIMIT_LINEAR}:level=disabled:attack=2:release=30,"


def _messwerte_lesen(stderr):
    """Letzter JSON-Block aus der loudnorm-Ausgabe (print_format=json) -> dict mit endlichen Zahlen oder None."""
    m = re.findall(r"\{[^{}]*\}", stderr or "", flags=re.S)
    if not m:
        return None
    try:
        d = json.loads(m[-1])
        w = {k: float(d[k]) for k in ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset")}
    except (ValueError, KeyError, TypeError):
        return None
    return w if all(math.isfinite(v) for v in w.values()) else None


def messe_lautheit(dauer, wav, musik, vorstufe="", bett_fertig=False):
    """Lauf 1 der zweistufigen Normalisierung: nur Audio (kein Video, daher Sekundenbruchteile), gleiche Filterkette wie der
    Endschritt. Rückgabe: Messwerte für loudnorm oder None (dann einstufig, siehe rendere)."""
    cmd = [ffmpeg_exe(), "-nostdin", "-hide_banner", "-y", "-v", "info"]
    if wav:
        cmd += ["-i", str(wav)]
    cmd += ["-stream_loop", "-1", "-i", str(musik)]
    fc = _audio_graph(dauer, 0 if wav else None, 1 if wav else 0, **({"bett_fertig": True} if bett_fertig else {})) + f";[a0]{vorstufe}{_loudnorm()}:print_format=json[a]"
    cmd += ["-filter_complex", fc, "-map", "[a]", "-t", f"{dauer:.2f}", "-f", "null", "-"]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    except (subprocess.TimeoutExpired, OSError) as e:
        log.warning("Lautheitsmessung nicht möglich (%s): einstufig", type(e).__name__)
        return None
    w = _messwerte_lesen(p.stderr) if p.returncode == 0 else None
    if w is None:
        log.warning("Lautheitsmessung ohne brauchbaren Messwert (rc=%s): einstufig", p.returncode)
    else:
        log.info("Lautheit vor Normalisierung: %.1f LUFS, %.1f dBTP, LRA %.1f", w["input_i"], w["input_tp"], w["input_lra"])
    return w


def rendere(renderer, dauer, wav, musik, ziel, bett_fertig=False):
    """Video aus Einzelbildern (stdin) + Audio. Ton wird am Ende auf -14 LUFS / -1,5 dBTP normalisiert (loudnorm, für alle
    Varianten/Designs gleich): zweistufig mit Messlauf `messe_lautheit`, bei Fehlschlag einstufig."""
    stil = renderer.stil
    bg_args, bg_filter = hintergrund_eingabe(stil, dauer)
    bett = {"bett_fertig": True} if bett_fertig else {}
    roh = messe_lautheit(dauer, wav, musik, **bett)
    vorstufe = _vorstufe(roh["input_i"]) if roh else ""
    messwerte = messe_lautheit(dauer, wav, musik, vorstufe, **bett) if roh else None
    cmd = [ffmpeg_exe(), "-nostdin", "-y", "-v", "error", *bg_args,
           "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-"]
    if wav:
        cmd += ["-i", str(wav)]
    cmd += ["-stream_loop", "-1", "-i", str(musik)]
    mi = 3 if wav else 2
    fc = (f"{bg_filter},scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,fps={FPS}[bg];"
          f"[bg][1:v]overlay=shortest=1,format=yuv420p[v];"
          + _audio_graph(dauer, 2 if wav else None, mi, **bett)
          + f";[a0]{vorstufe}{_loudnorm(messwerte)},aformat=sample_rates=44100:channel_layouts=stereo[a]")
    cmd += ["-filter_complex", fc, "-map", "[v]", "-map", "[a]", "-t", f"{dauer:.2f}", "-r", str(FPS),
            "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", "-profile:v", "high",
            "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-movflags", "+faststart", str(ziel)]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        for i in range(int(round(dauer * FPS))):
            p.stdin.write(renderer.frame(i / FPS).tobytes())
        p.stdin.close()
    except BrokenPipeError:
        pass
    err = p.stderr.read().decode(errors="replace")
    if p.wait() != 0:
        raise ReelFehler("ffmpeg: " + err[-600:])


def tonspur(dauer, wav, musik, ziel):
    """Nur der Ton eines fertigen Klangbetts, gleiche Kette, Lautheit und Länge wie in `rendere` (AAC in m4a)."""
    roh = messe_lautheit(dauer, wav, musik, bett_fertig=True)
    vorstufe = _vorstufe(roh["input_i"]) if roh else ""
    messwerte = messe_lautheit(dauer, wav, musik, vorstufe, bett_fertig=True) if roh else None
    cmd = [ffmpeg_exe(), "-nostdin", "-y", "-v", "error"]
    if wav:
        cmd += ["-i", str(wav)]
    cmd += ["-stream_loop", "-1", "-i", str(musik)]
    fc = (_audio_graph(dauer, 0 if wav else None, 1 if wav else 0, bett_fertig=True)
          + f";[a0]{vorstufe}{_loudnorm(messwerte)},aformat=sample_rates=44100:channel_layouts=stereo[a]")
    cmd += ["-filter_complex", fc, "-map", "[a]", "-t", f"{dauer:.2f}", "-c:a", "aac", "-b:a", "160k", "-ar", "44100",
            "-movflags", "+faststart", str(ziel)]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    if p.returncode != 0:
        raise ReelFehler("ffmpeg: " + p.stderr[-600:])
    return Path(ziel)


def ton_tauschen(video, ton, ziel):
    """`video` mit der Tonspur `ton`; das Bild wird nur kopiert."""
    p = subprocess.run([ffmpeg_exe(), "-nostdin", "-y", "-v", "error", "-i", str(video), "-i", str(ton), "-map", "0:v:0",
                        "-map", "1:a:0", "-c", "copy", "-movflags", "+faststart", str(ziel)],
                       capture_output=True, text=True, timeout=120)
    if p.returncode != 0:
        raise ReelFehler("ffmpeg: " + p.stderr[-600:])
    return Path(ziel)


def titelbild(video, ziel, t=0.1):
    subprocess.run([ffmpeg_exe(), "-y", "-v", "error", "-ss", str(t), "-i", str(video), "-frames:v", "1", "-q:v", "2", str(ziel)],
                   check=True)
    return Path(ziel)


def _sprech_woerter(dreh):
    """hook plus alle sprechertext (Wörter, Marker nicht mitgezählt); Szene 1 gleich Hook zählt nicht (wird nicht gesprochen)."""
    return texte.sprech_woerter(dreh)


def _kuerzen_per_callback(dreh, kuerzen, ziel):
    """kuerzen(ziel_woerter) -> neues Drehbuch; Ergebnis ins Drehbuch `dreh` zurückschreiben (nur sprechertext je Szene,
    gleiche Szenenzahl). Jeder Fehler -> False (Aufrufer nimmt den Notnagel); `dreh` bleibt dann unverändert."""
    try:
        neu = kuerzen(ziel)
        alt, nsz = dreh.get("szenen") or [], (neu or {}).get("szenen")
        if not (isinstance(nsz, list) and len(nsz) == len(alt)
                and all(isinstance(x, dict) and isinstance(x.get("sprechertext"), str) and x["sprechertext"].strip() for x in nsz)):
            raise ValueError("gekürztes Drehbuch ohne passende Szenen")
        if _sprech_woerter(neu) >= _sprech_woerter(dreh):
            raise ValueError("gekürztes Drehbuch nicht kürzer")
    except Exception as e:
        log.warning("Kürzen fehlgeschlagen (%s: %s): Notnagel schnellere Stimme", type(e).__name__, str(e)[:120])
        return False
    for s, n in zip(alt, nsz):
        s["sprechertext"] = n["sprechertext"]
    return True


class DreidRenderer(Renderer):
    """3D-Reel (dreid.rendere_bilder): Blender-PNGs auf 1080x1920 skaliert (jedes Bild mehrfach bei 30 fps), darüber die Wort-Untertitel."""

    def __init__(self, segmente, gesamt, ordner, render_fps, design=None, untertitel="gruppe", story=False):
        self.hooktext = None
        self.story = bool(story)   # Story-Arm: genau 1 Wort, gross, weiss mit dunkler Kontur, Bildmitte (statt Pille)
        self.stil, self.segs, self.gesamt = "B", segmente, gesamt
        self.untertitel = untertitel if untertitel in UNTERTITEL_VARIANTEN else "gruppe"
        self.design = {**design_voll(design), "ink": DESIGN_STANDARD["ink"]}   # Untertitel-Pille ist hell: dunkle Schrift (glow-ink wäre weiß)
        self.acc, self.ink, self.grau = (rgb(self.design[k]) for k in ("akzent", "ink", "grau"))
        self.gruppen = []
        for arten in (("intro",), ("inhalt",)):
            if self.untertitel == "zeile":
                woerter = []
                for s in segmente:
                    if s["art"] in arten:
                        mk = markierte_woerter(s)
                        woerter += [(w[0], w[1], w[2], _norm_wort(w[0]) in mk) for w in s["woerter"]]
                self.gruppen += untertitel_gruppen_zeile(woerter)
            else:
                self.gruppen += untertitel_gruppen([w for s in segmente if s["art"] in arten for w in s["woerter"]],
                                                   max_zeichen=SUB_MAX_ZEICHEN_INTRO if arten == ("intro",) else 17)
        self.hg = self.blob = self.glow = None
        self._cache = {}
        self.sub_f = font("Inter", 84, 700)
        self.pngs = sorted(Path(ordner).glob("f_*.png"))
        if not self.pngs:
            raise ReelFehler("3D: keine Bilder")
        self.render_fps = render_fps
        self._bild = (None, None)
        self.story_woerter = story_woerter(segmente) if self.story else []

    def _story_wort(self, t):
        """Wort (bereinigt) zur Zeit t: das zuletzt begonnene, solange es nicht laenger als STORY_HALTEN her ist, sonst None."""
        akt = None
        for w in self.story_woerter:
            if w[1] - 0.02 <= t:
                akt = w
            else:
                break
        if akt and t < max(akt[2], akt[1] + 0.25) + STORY_HALTEN:
            return akt[0]

    def _grund3d(self, idx):
        if self._bild[0] != idx:
            with Image.open(self.pngs[idx]) as im:
                self._bild = (idx, im.convert("RGBA").resize((W, H), Image.LANCZOS))
        return self._bild[1].copy()

    def frame(self, t):
        img = self._grund3d(min(int(t * self.render_fps + 1e-6), len(self.pngs) - 1))
        if self.story:
            wort = self._story_wort(t)
            if wort:
                key = ("story", wort)
                if key not in self._cache:
                    self._cache[key] = story_wort_bild(wort)
                e = self._cache[key]
                img.alpha_composite(e, ((W - e.width) // 2, int(STORY_Y - e.height / 2)))
        else:
            self._untertitel(img, t)
        return img


STORY_Y = 740          # Mitte des Story-Worts (39 % der Hoehe; Figuren stehen darunter, Instagram-UI bleibt frei)
STORY_HALTEN = 0.35    # Sekunden, die ein Wort nach seinem Ende stehen bleibt (kurze Luecken ohne Flackern)
STORY_BREITE = 940     # groesste Wortbreite (Rand 70 px)


def story_woerter(segmente):
    """[(Wort ohne Randzeichen, Start, Ende)] aller Segmente in Sprechreihenfolge, leere Woerter entfallen."""
    out = []
    for seg in segmente:
        for w in seg.get("woerter") or []:
            wort = str(w[0]).strip(".,;:!?\"“”()[]{}—–-…*")
            if wort:
                out.append((wort, float(w[1]), float(w[2])))
    return sorted(out, key=lambda x: x[1])


def story_wort_bild(wort, groesse=170, farbe=(255, 255, 255, 255)):
    """RGBA-Bild eines Worts: weiss, dunkle Kontur, Schatten; Schriftgroesse schrumpft, bis das Wort in STORY_BREITE passt."""
    from PIL import ImageFilter
    f = font("Inter", groesse, 800)
    rand = max(8, groesse // 14)
    while groesse > 60 and f.getlength(wort) + 2 * rand > STORY_BREITE:
        groesse -= 6
        rand = max(8, groesse // 14)
        f = font("Inter", groesse, 800)
    bw = int(f.getlength(wort)) + 2 * rand + 40
    bh = int(groesse * 1.45) + 2 * rand + 40
    img = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
    sch = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
    ImageDraw.Draw(sch).text((bw // 2, bh // 2 + 8), wort, font=f, fill=(0, 0, 0, 150), anchor="mm", stroke_width=rand, stroke_fill=(0, 0, 0, 150))
    img.alpha_composite(sch.filter(ImageFilter.GaussianBlur(7)))
    ImageDraw.Draw(img).text((bw // 2, bh // 2), wort, font=f, fill=farbe, anchor="mm", stroke_width=rand, stroke_fill=(24, 22, 32, 255))
    return img


def story_an_segmente(dreh, segs):
    """3D-Story: set/figuren aus dreh["story"]["szenen"] an die Segmente (Zuordnung ueber den gesprochenen Satz, sonst der Reihe nach;
    der Schluss behaelt die letzte Szene). Ohne story: nichts."""
    sz = (dreh.get("story") or {}).get("szenen") if isinstance(dreh.get("story"), dict) else None
    if not isinstance(sz, list) or not sz:
        return segs
    j, letzte = 0, None
    for seg in segs:
        if seg["art"] == "outro":
            if letzte:
                seg["set"], seg["figuren"] = letzte
            continue
        k = next((n for n in range(j, len(sz)) if texte.gleicher_satz(sz[n].get("satz"), seg["sprech"])), None)
        if k is None:
            k = min(j, len(sz) - 1)
        seg["set"], seg["figuren"] = sz[k].get("set"), list(sz[k].get("figuren") or [])
        letzte = (seg["set"], seg["figuren"])
        j = k + 1
    return segs


# ---------- Serie Barkington (Art stadt) ----------
STADT_GELB = (255, 218, 10, 255)
STADT_WORT_Y = 560      # ein Wort, fett, gelb, im oberen Drittel
STADT_REGEL_S = 2.5     # so lange steht die Regelzeile hoechstens (Feld regelzeile)
STADT_REGEL_AB = 80     # in zwei Zeilen kleiner: dann drei Zeilen
STADT_REGEL_DREI = 88   # drei Zeilen hoechstens so gross, sonst stoesst der Block an Serienzeile oder Haar
STADT_REGEL_DREI_Y = 490   # Mitte des Blocks aus drei Zeilen: etwas hoeher, Haar und Gesicht bleiben frei
STADT_KOPF_Y = 270      # Serienzeile, knapp unter dem oberen Sicherheitsrand (220)
STADT_KARTE_S = 1.5     # Schlusskarte "Follow for Part N" in den letzten Sekunden
STADT_KARTE_GESPROCHEN_S = 1.7   # mit gesprochenem Schlusssatz: ab seinem Einsatz, mindestens so lang
STADT_KARTE_Y = STADT_WORT_Y   # an der Stelle des Untertitels, darunter liegen die Gesichter
STADT_KARTE_H = 90      # halbe Hoehe der Karte
STADT_MORGEN = "Follow for a new story every day"   # stille Schlusszeile bei Einzelfolgen, letztem Teil und Emma
STADT_MORGEN_S = 2.2    # etwas laenger als die Karte: sieben Woerter
STADT_MORGEN_Y = 392    # Lage der Schlusszeile: zwischen Serienzeile und Untertitel, dort liegt nie ein Gesicht
STADT_ZOOM = 0.08       # langsamer Zoom je Szene, abwechselnd hinein und heraus
STADT_ZOOM_VOLL = 0.045   # bei mehr als 2 Figuren oder Aufschriften: Raender knapp, weniger Zoom
STADT_SPRUNG = 0.13     # zusaetzlicher Bildsprung in langen Szenen mit hoechstens einer Figur (wirkt wie ein Schnitt)
STADT_SPRUNG_AB_S = 3.0   # erst ab dieser Szenenlaenge
STADT_ANKER = (0.5, 0.6)  # Punkt, der beim Zoom stehen bleibt (Gesichter liegen zwischen 0,34 und 0,66 der Hoehe)
STADT_HELL_ZIEL = 116     # mittlere Helligkeit, an die dunkle Szenen zu 60 % herangefuehrt werden
STADT_SATT = 1.14
# config.stadt.optik.tonwert: (Helligkeitsziel, Anteil der Heranfuehrung, Saettigung) je szene["zeit"]
STADT_NACH_ZEIT = {"tag": (116, 0.6, 1.10), "abend": (100, 0.45, 1.08), "nacht": (92, 0.45, 1.08)}


def naechster_teil(folge):
    """Teilnummer fuer die Schlusskarte: nur bei schluss part_next und teil < teile, sonst None."""
    teil, teile = folge.get("teil"), folge.get("teile")
    if folge.get("schluss") == "part_next" and isinstance(teil, int) and isinstance(teile, int) and teil < teile:
        return teil + 1
    return None


def stadt_segmente(folge, schlusssatz=""):
    """Ein Segment je Szene (sprech = satz, szene = Szenen-Dict). Outro (szene None) bei gesprochenem Schlusssatz
    (`outro.sprech` aus stadt_story.als_drehbuch) oder Schlusskarte."""
    def seg(art, sprech, szene):
        return {"bild": "", "sprech": sprech, "code": None, "liste": None, "art": art, "szene": szene}
    segs = [seg("inhalt" if i else "intro", str(s.get("satz") or ""), s) for i, s in enumerate(folge.get("szenen") or [])]
    if not segs:
        raise ReelFehler("stadt: Folge ohne Szenen")
    if schlusssatz or naechster_teil(folge):
        segs.append(seg("outro", schlusssatz, None))
    return segs


def _zeilen(text, f, breite):
    zeilen = []
    for wort in str(text).split():
        if zeilen and f.getlength(zeilen[-1] + " " + wort) <= breite:
            zeilen[-1] += " " + wort
        else:
            zeilen.append(wort)
    return zeilen


def stadt_titel(text, breite=STORY_BREITE - 100):
    """(Zeilen, Schriftgroesse) fuer das Titelbild: hoechstens zwei Zeilen, sonst kleiner, damit Gesichter und Augen frei bleiben."""
    for groesse in range(140, 59, -4):
        f = font("Inter", groesse, 800)
        zeilen = _zeilen(text, f, breite)
        if len(zeilen) <= 2 and (groesse == 140 or all(f.getlength(z) <= breite for z in zeilen)):
            break
    return zeilen, groesse


def stadt_dauer(segs, dauer):
    """Ein gesprochener Schlusssatz haelt die Karte mindestens STADT_KARTE_GESPROCHEN_S: sonst Ende entsprechend spaeter."""
    s = segs[-1]
    if s["art"] == "outro" and s.get("woerter"):
        dauer = max(dauer, s["start"] + STADT_KARTE_GESPROCHEN_S)
        s["dauer"] = dauer - s["start"]
    return dauer


def stadt_kopfzeile(folge):
    """Serienzeile: Emma mit eigener Zaehlung, Mehrteiler "<BOGEN> · PART n OF m", Einzelfolgen nur der Ortsname."""
    if folge.get("serie") == "emma":
        return f"EMMA & MAX · EP {folge.get('folge')}"
    teil, teile = folge.get("teil"), folge.get("teile")
    if isinstance(teil, int) and isinstance(teile, int) and 1 <= teil <= teile and teile > 1:
        bogen = re.sub(r"[^A-Z0-9 ]+", " ", str(folge.get("bogen") or "").upper()).strip()
        return f"{bogen if 0 < len(bogen) <= 14 else 'BARKINGTON'} · PART {teil} OF {teile}"
    return "BARKINGTON"


def stadt_look(zeit, nach_zeit):
    """(Helligkeitsziel, Anteil, Saettigung). Ohne Schalter fuer jede Szene wie bisher, mit Schalter je Tageszeit (unbekannt = tag)."""
    if not nach_zeit:
        return STADT_HELL_ZIEL, 0.6, STADT_SATT
    return STADT_NACH_ZEIT.get(zeit if isinstance(zeit, str) else None, STADT_NACH_ZEIT["tag"])


def stadt_tonwert(bild, hell=STADT_HELL_ZIEL, anteil=0.6):
    """Tonwertkurve (256 Werte) fuer eine Szene: etwas mehr Kontrast, dunkle Szenen Richtung `hell`, helle bleiben gleich hell."""
    hist = bild.convert("L").histogram()
    n = sum(hist) or 1
    mittel = sum(i * h for i, h in enumerate(hist)) / n
    ziel = mittel + anteil * max(0.0, hell - mittel)

    def kurve(g):
        out = []
        for i in range(256):
            v = (i / 255) ** g
            out.append(255 * (0.75 * v + 0.25 * v * v * (3 - 2 * v)))
        return out
    unten, oben = 0.4, 1.3   # Gamma: kleiner = heller; unten begrenzt, sonst rauschen schwarze Flaechen
    for _ in range(14):
        g = (unten + oben) / 2
        k = kurve(g)
        if sum(k[i] * h for i, h in enumerate(hist)) / n > ziel:
            unten = g
        else:
            oben = g
    return [int(round(x)) for x in kurve((unten + oben) / 2)]


class StadtRenderer(DreidRenderer):
    """3D-Bilder mit Zoom und Tonwerten je Szene, gelbem Einzelwort, Serienzeile (`stadt_kopfzeile`, Emma auf dunklem Schild) und Schlusskarte."""

    def __init__(self, segmente, gesamt, ordner, render_fps, folge, design=None, tempo=None):
        """tempo (config.stadt.tempo): Schnitte und Fahrt stecken schon in den Bildern, hier dann weder Zoom noch Bildsprung."""
        super().__init__(segmente, gesamt, ordner, render_fps, design, story=True)
        self.ruhig = bool(tempo)
        self.nach_zeit = bool((design or {}).get("stadt_nach_zeit"))   # im design, damit er mit dem Plan des Vorrats wandert
        self.folge = folge
        self.emma = folge.get("serie") == "emma"
        self.kopf = stadt_kopfzeile(folge)
        self.morgen_ab = gesamt - STADT_MORGEN_S
        self._ton, self._bild_ok = {}, True
        self.sprung = [None if self.ruhig else self._sprungzeit(s) for s in segmente]
        teil = naechster_teil(folge)
        self.karte = f"Follow for Part {teil}" if teil else None
        # Karte und Untertitel teilen sich den Platz: die Karte wartet, bis der letzte Satz der Geschichte zu Ende ist
        outro = next((s.get("start") for s in segmente if s["art"] == "outro"), None)
        self.karte_ab = max(gesamt - STADT_KARTE_S, outro or 0)
        if any(s["art"] == "outro" and s.get("woerter") for s in segmente):
            self.karte_ab = outro   # Karte und Stimme gleichzeitig
        if self.karte:   # der gesprochene Schlusssatz steht schon auf der Karte
            self.story_woerter = story_woerter([s for s in segmente if s["art"] != "outro"])
        self.regel = stadt_regel(segmente[0]) if folge.get("regelzeile") is True else None   # (Bild, bis Sekunde)
        if self.regel:
            _, bis, satz_ende = self.regel
            if satz_ende <= bis:   # der Satz stand ganz da: keines seiner Woerter ein zweites Mal
                self.story_woerter = [w for w in self.story_woerter if w[1] >= satz_ende - 1e-3]

    def _setze(self, img, text, y, groesse, farbe=(255, 255, 255, 255)):
        key = ("stadt", text, groesse, farbe)
        if key not in self._cache:
            self._cache[key] = story_wort_bild(text, groesse, farbe)
        e = self._cache[key]
        img.alpha_composite(e, ((W - e.width) // 2, int(y - e.height / 2)))

    def _kopfzeile(self, img, y, groesse):
        if self.emma:
            if ("schild", groesse) not in self._cache:
                e = story_wort_bild(self.kopf, groesse, (255, 255, 255, 255))
                self._cache["schild", groesse] = e.width + groesse // 2, e.height + groesse // 6
            b, h = self._cache["schild", groesse]
            ImageDraw.Draw(img, "RGBA").rounded_rectangle(((W - b) // 2, y - h // 2, (W + b) // 2, y + h // 2), radius=h // 2, fill=(24, 22, 32, 255))
        self._setze(img, self.kopf, y, groesse)

    @staticmethod
    def _voll(szene):
        """Knapper Bildrand: mehr als zwei Figuren oder eine Aufschrift, die ganz lesbar bleiben muss."""
        return len(szene.get("figuren") or []) > 2 or bool(szene.get("aufschrift"))

    def _sprungzeit(self, seg):
        """Zeitpunkt des Bildsprungs: Wortanfang nahe der Szenenmitte, sonst None (kurz, mehrere Figuren, Aufschrift)."""
        szene, dauer = seg.get("szene") or {}, seg.get("dauer") or 0
        if not szene or dauer < STADT_SPRUNG_AB_S or len(szene.get("figuren") or []) != 1 or self._voll(szene):
            return None
        mitte = seg["start"] + dauer / 2
        zeiten = [w[1] for w in seg.get("woerter") or [] if abs(w[1] - mitte) <= dauer / 4]
        return min(zeiten, key=lambda z: abs(z - mitte)) if zeiten else mitte

    def _szene(self, t):
        for i in range(len(self.segs) - 1, 0, -1):
            if self.segs[i].get("start", 0) <= t + 1e-6:
                return i
        return 0

    def _grundbild(self, t):
        """Bild zur Zeit t mit Zoom und Tonwerten der Szene; jeder Fehler: unveraendertes Bild bis zum Ende des Videos."""
        idx = min(int(t * self.render_fps + 1e-6), len(self.pngs) - 1)
        if self._bild_ok:
            try:
                return self._szenenbild(t, idx)
            except Exception as e:
                self._bild_ok = False
                log.warning("Stadt: Zoom und Tonwerte aus (%s)", type(e).__name__)
        return self._grund3d(idx)

    def _szenenbild(self, t, idx):
        i = self._szene(t)
        seg = self.segs[i]
        szene = seg.get("szene") or {}
        with Image.open(self.pngs[idx]) as roh:
            im = roh.convert("RGB")
        zeit = next((s["szene"].get("zeit") for s in reversed(self.segs[:i + 1]) if s.get("szene")), None)   # Outro: letzte Szene
        hell, anteil, satt = stadt_look(zeit, self.nach_zeit)
        if i not in self._ton:
            mitte = min(int((seg["start"] + seg["dauer"] / 2) * self.render_fps), len(self.pngs) - 1)
            with Image.open(self.pngs[mitte]) as m:
                self._ton[i] = stadt_tonwert(m.convert("RGB").resize((90, 160)), hell, anteil) * 3
        p = min(1.0, max(0.0, (t - seg["start"]) / max(seg["dauer"], 0.1)))
        z = 1.0 if self.ruhig else 1 + (STADT_ZOOM_VOLL if self._voll(szene) else STADT_ZOOM) * (1 - p if i % 2 else p)
        if self.sprung[i] is not None and t >= self.sprung[i]:
            z += STADT_SPRUNG
        b, h = im.width / z, im.height / z
        x, y = (im.width - b) * STADT_ANKER[0], (im.height - h) * STADT_ANKER[1]
        im = im.resize((W, H), Image.BICUBIC, box=(x, y, x + b, y + h))
        return ImageEnhance.Color(im.point(self._ton[i])).enhance(satt).convert("RGBA")

    def frame(self, t):
        img = self._grundbild(t)
        self._kopfzeile(img, STADT_KOPF_Y, 48)
        karte = self.karte and t >= self.karte_ab
        regel = self.regel if self.regel and not karte and t < self.regel[1] else None
        wort = None if karte or regel else self._story_wort(t)
        if regel:
            img.alpha_composite(regel[0], (0, 0))
        elif wort:
            self._setze(img, wort, STADT_WORT_Y, 132, STADT_GELB)
        if karte:
            ImageDraw.Draw(img, "RGBA").rounded_rectangle((90, STADT_KARTE_Y - STADT_KARTE_H, W - 90, STADT_KARTE_Y + STADT_KARTE_H), radius=48,
                                                          fill=(24, 22, 32, 225))
            self._setze(img, self.karte, STADT_KARTE_Y, 100)
        elif not self.karte and t >= self.morgen_ab:
            ImageDraw.Draw(img, "RGBA").rounded_rectangle((70, STADT_MORGEN_Y - 50, W - 70, STADT_MORGEN_Y + 50), radius=40, fill=(24, 22, 32, 225))
            self._setze(img, STADT_MORGEN, STADT_MORGEN_Y, 50)
        return img

    def cover(self, ziel):
        """Titelbild: Bild aus der ersten Szene mit Folgennummer und Titel (im mittleren 3:4-Ausschnitt des Profils)."""
        erste = self.segs[0]
        t = erste["start"] + erste["dauer"] / 2
        img = self._grundbild(t)
        self._kopfzeile(img, 420, 60 if len(self.kopf) > 16 else 72)
        zeilen, groesse = stadt_titel(self.folge.get("titel") or "")
        for i, zeile in enumerate(zeilen):
            self._setze(img, zeile, 600 + i * round(170 * groesse / 140), groesse, STADT_GELB)
        img.convert("RGB").save(ziel, "JPEG", quality=92)
        return Path(ziel)


def stadt_regelzeilen(satz):
    """(Zeilen, Schriftgroesse) der Regelzeile: zwei Zeilen in STORY_BREITE; faellt sie dabei unter STADT_REGEL_AB, drei Zeilen,
    wenn sie damit groesser wird. None, wenn der Satz nie lesbar passt."""
    beste = None
    for hoechstens, ab in ((2, 104), (3, STADT_REGEL_DREI)):
        for groesse in range(ab, 23, -4):
            f, breite = font("Inter", groesse, 800), STORY_BREITE - 2 * max(8, groesse // 14)
            zeilen = _zeilen(satz, f, breite)
            if len(zeilen) <= hoechstens and all(f.getlength(z) <= breite for z in zeilen):
                if beste is None or groesse > beste[1]:
                    enger = [_zeilen(satz, f, b) for b in range(int(breite * 0.6), int(breite), 10)]   # gleich lange Zeilen, kein einzelnes Wort unten
                    beste = next((z for z in enger if len(z) == len(zeilen)), zeilen), groesse
                break
        if beste and beste[1] >= STADT_REGEL_AB:
            break
    return beste


def stadt_regel(seg):
    """Erster Satz von Szene 1 als stehende Zeile: (Ebene W x H, sichtbar bis Sekunde, Ende des Satzes); None ohne (passenden) Satz.
    Er steht hoechstens STADT_REGEL_S und nie in den naechsten Satz hinein; ein einzelner kurzer Satz bis Szenenende."""
    saetze = re.split(r"(?<=[.!?])\s+", " ".join(str((seg.get("szene") or {}).get("satz") or "").split()), maxsplit=1)
    passt = saetze[0] and stadt_regelzeilen(saetze[0])
    if not passt:
        return None
    start, ende = float(seg.get("start", 0.0)), float(seg.get("start", 0.0)) + float(seg.get("dauer", 0.0))
    woerter, n = seg.get("woerter") or [], len(saetze[0].split())
    satz_ende = float(woerter[n - 1][2]) if len(saetze) > 1 and len(woerter) > n else ende
    if len(saetze) > 1 and len(woerter) > n:
        ende = float(woerter[n][1])
    zeilen, groesse = passt
    ebene, hoch = Image.new("RGBA", (W, H), (0, 0, 0, 0)), round(groesse * 1.2)
    mitte = STADT_REGEL_DREI_Y if len(zeilen) > 2 else STADT_WORT_Y
    for i, zeile in enumerate(zeilen):
        e = story_wort_bild(zeile, groesse, STADT_GELB)
        ebene.alpha_composite(e, ((W - e.width) // 2, int(mitte + (i - (len(zeilen) - 1) / 2) * hoch - e.height / 2)))
    return ebene, min(start + STADT_REGEL_S, ende), satz_ende


def erzeuge_reel(dreh, outdir, config, env, name="reel", root=ROOT, datum_index=0, design=None, laenge=None, tempo=None, untertitel=None, hooktext=None, kuerzen=None, dreid=None, hg3d_motiv=None, stimmen=None):
    """Drehbuch -> (video_pfad, cover_pfad, info). Stimme/Musik/Hintergrund nach Stil.
    kuerzen: optionaler Rückruf kuerzen(ziel_woerter) -> gekürztes Drehbuch (LLM-Aufruf liegt in erzeugen.py, reel.py bleibt ohne LLM).
    Erste Synthese > max_dauer: Kürzen mit gleichem Tempo; Rückruf ohne Erfolg oder weiter zu lang: Tempo x KUERZUNG_TEMPO; dann ReelFehler."""
    max_dauer = MAX_DAUER_LANG if laenge == "lang" else MAX_DAUER
    folge = None
    if dreid:   # 3D-Reel: Blender-Bilder (autopilot/dreid.py), Stimme/ffmpeg/Prüfung unverändert; kürzere Höchstdauer aus config.dreid
        from . import dreid as dreid_modul
        if dreid == "stadt":   # Serie: eigene Höchstdauer (config.stadt, 80 s), MAX_DAUER bleibt für alle anderen
            folge, scfg = dreh["stadt"], dreid_modul.stadt_config(config)
            max_dauer = float(grenze(folge.get("id"), "max_dauer", scfg["max_dauer"]))
        else:
            max_dauer = min(max_dauer, float(dreid_modul.dreid_config(config)["max_dauer"]))
        design = {**(design or lade_designs(config).get("glow") or {}), "look": "glow"}
    stil = dreh.get("stil") or "B" if folge else dreh["stil"]
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    arbeit = out / f"{name}_tmp"
    arbeit.mkdir(exist_ok=True)
    dreh.setdefault("serie", config.get("serie", "AI workflows, one tip at a time"))
    segs = stadt_segmente(folge, str((dreh.get("outro") or {}).get("sprech") or "")) if folge else segmente_aus(dreh)
    if folge:
        serie = "emma" if folge.get("serie") == "emma" else "town"
        config = {**config, "stimme": folge.get("stimme") or scfg[f"stimme_{serie}"]}
    if dreid == "figur":   # Story-Arm: weibliche ruhige Stimme aus config.dreid, Szenen (set/figuren) an die Segmente
        config = {**config, "stimme": dreid_modul.dreid_config(config)["stimme"]}
        story_an_segmente(dreh, segs)
    if stimmen and not folge:
        raise ReelFehler("stimmen: nur fuer die Serie stadt")
    wav = None
    voice = None if stimmen else lade_stimme(root, config)
    wav = arbeit / "voice.wav"
    t0 = TEMPOS.get(tempo or "normal", TEMPOS["normal"])
    if folge:   # Stimme und Tempo je Serie (town/emma); kein Kürzen: die Geschichte bleibt wörtlich
        t0, kuerzen = round(1.0 / float(scfg[f"speed_{serie}"]), 4), None
        dreh.setdefault("woerter", sum(len(s["sprech"].split()) for s in segs))
    sprich = baue_stimme
    if folge:
        from . import stadt_ton
        if stimmen or stadt_ton.hat_vortrag(folge):   # ohne Vortrag und ohne WAVs: Stimme wie bisher
            def sprich(segs, voice, wav, tempo):
                return stadt_ton.baue_stimme(segs, voice, wav, folge, tempo=tempo, stimmen=stimmen)
        if scfg.get("tempo"):   # schneller und mit kurzen Pausen; Zeiten stimmen danach fuer Untertitel, Mund, Schnitte und Geraeusche
            from . import stadt_stimme
            langsam = sprich

            def sprich(segs, voice, wav, tempo):
                langsam(segs, voice, wav, tempo=tempo)
                return stadt_stimme.raffe(segs, wav, scfg["tempo"]["stimme"], scfg["tempo"]["pause_max_s"])
    gesamt = sprich(segs, voice, wav, tempo=t0)   # Dauer und Untertitel-Zeiten kommen aus dem echten Audio
    # Log-Felder bleiben im Drehbuch (setdefault): ein Design-Rückfall ruft erzeuge_reel erneut mit dem gekürzten Drehbuch auf
    dreh.setdefault("woerter", _sprech_woerter(dreh))
    dreh.setdefault("dauer_erste_synthese", round(gesamt, 1))
    if gesamt > max_dauer and kuerzen is not None and not dreh.get("kuerzung_versucht"):
        dreh["kuerzung_versucht"] = True   # höchstens ein Kürzen je Drehbuch, auch bei Fehlschlag (Design-Rückfall ruft erzeuge_reel erneut auf)
        ziel = int(math.floor(_sprech_woerter(dreh) * (max_dauer - KUERZUNG_PUFFER) / gesamt))
        log.info("Zu lang (%.1fs > %.0fs): Kürzen auf %d Wörter (gleiches Tempo %.3f)", gesamt, max_dauer, ziel, t0)
        if _kuerzen_per_callback(dreh, kuerzen, ziel):
            dreh["woerter_gekuerzt"] = _sprech_woerter(dreh)
            dreh["qualitaet_vor_kuerzung"] = True   # Gate-Note gehört zum alten Text
            segs = segmente_aus(dreh)
            if dreid == "figur":
                story_an_segmente(dreh, segs)
            gesamt = baue_stimme(segs, voice, wav, tempo=t0)
    if gesamt > max_dauer and not stimmen:   # fertige Stimmen werden nie im Tempo veraendert
        # Notnagel: Relativ statt absolut, sonst fiele "normal" (0,87) auf 0,77 = "schnell"; das echte Tempo steht in info["tempo_wert"].
        t0 = round(t0 * KUERZUNG_TEMPO, 3)
        log.info("Zu lang (%.1fs), Notnagel: schnellere Stimme (tempo %.3f)", gesamt, t0)
        gesamt = sprich(segs, voice, wav, tempo=t0)
    if gesamt > max_dauer:
        raise ReelFehler(f"Reel {gesamt:.1f}s länger als {max_dauer:.0f}s")
    dauer = max(gesamt, MIN_DAUER + 0.3)
    if folge:
        dauer = stadt_dauer(segs, dauer)
        musik, bett = stadt_ton.klangbett(folge, segs, dauer, wav, arbeit / "klangbett.wav"), {"bett_fertig": True}
    else:
        musik, bett = waehle_musik(Path(root) / "musik", datum_index, arbeit), {}
    video = out / f"{name}.mp4"
    if folge:
        auftrag = design_voll(design)
        if (scfg.get("optik") or {}).get("tonwert"):
            auftrag["stadt_nach_zeit"] = True
            design = {**(design or {}), "stadt_nach_zeit": True}
        ordner, dinfo = dreid_modul.rendere_bilder(dreid, segs, dauer, wav, auftrag, config, arbeit, folge=folge)
        renderer = StadtRenderer(segs, dauer, ordner, scfg["render_fps"], folge, design, tempo=scfg.get("tempo"))
    elif dreid:
        ordner, dinfo = dreid_modul.rendere_bilder(dreid, segs, dauer, wav, design_voll(design), config, arbeit)
        renderer = DreidRenderer(segs, dauer, ordner, dreid_modul.dreid_config(config)["render_fps"], design, untertitel=untertitel or "gruppe", story=dreid == "figur")
    else:
        hg3d, hg3d_fehler = None, None
        if hg3d_motiv:   # 3D-Hintergrund (Schalter und Hälfte entscheidet erzeugen.py); jeder Fehler: normaler Hintergrund
            from . import hintergrund3d
            try:
                hg3d = hintergrund3d.HG3D(hg3d_motiv, "dunkel" if design_voll(design)["look"] == "glow" else "hell", root=root)
            except Exception as e:
                hg3d_fehler = hintergrund3d.kurzfehler(e)
                log.warning("3D-Hintergrund %s nicht nutzbar (%s): normaler Hintergrund", str(hg3d_motiv)[:20], hg3d_fehler)
        renderer = Renderer(stil, segs, dauer, design, untertitel=untertitel or "gruppe", hooktext=hooktext, hg3d=hg3d)
    try:
        misch = stadt_ton.leise_anheben(segs, wav, arbeit / "voice_laut.wav") if folge else wav
        rendere(renderer, dauer, misch, musik, video, **bett)
        if not dreid and getattr(renderer, "hg3d_fehler", None):
            # Loop fiel mitten im Render aus: das Reel hätte einen Hintergrundwechsel mitten im Bild. Einfachste sichere Lösung:
            # komplett neu mit normalem Hintergrund rendern (selten, kostet einen Renderlauf); Fehlertext bleibt für das Log.
            log.warning("3D-Hintergrund fiel mitten im Render aus (%s): Reel wird mit normalem Hintergrund neu gerendert", renderer.hg3d_fehler)
            hg3d_fehler = renderer.hg3d_fehler
            renderer = Renderer(stil, segs, dauer, design, untertitel=untertitel or "gruppe", hooktext=hooktext, hg3d=None)
            renderer.hg3d_fehler = hg3d_fehler
            rendere(renderer, dauer, wav, musik, video)
    finally:
        if not dreid and getattr(renderer, "hg3d", None) is not None:
            renderer.hg3d.schliessen()
    cover = renderer.cover(out / f"{name}_cover.jpg") if folge else titelbild(video, out / f"{name}_cover.jpg")
    fehler = pruefe_ausgabe(video, max_dauer)
    if fehler:
        raise ReelFehler("; ".join(fehler))
    ohne = None
    if folge:   # Zusatztonspur ohne Musikteppich (für Posts mit Song); ein Fehler kostet nur den Song
        from . import stadt_vorrat
        ohne = stadt_vorrat.tonspur_ohne(folge, segs, dauer, wav, arbeit, out / f"{name}.ohne.m4a")
    shutil.rmtree(arbeit, ignore_errors=True)
    if dreid:
        return video, cover, {"dauer": dauer, "hintergrund": "3d", "tempo_wert": t0, "woerter": dreh.get("woerter"),
                              "woerter_gekuerzt": dreh.get("woerter_gekuerzt"), "dauer_erste_synthese": dreh.get("dauer_erste_synthese"),
                              "dreid": dreid, **dinfo, **({"ohne": ohne} if ohne else {})}
    if hg3d_motiv:
        hg3d_fehler = getattr(renderer, "hg3d_fehler", None) or hg3d_fehler
    info = {"dauer": dauer, "hintergrund": "blobs" if stil == "B" else "verlauf", "tempo_wert": t0,
            "woerter": dreh.get("woerter"), "woerter_gekuerzt": dreh.get("woerter_gekuerzt"),
            "dauer_erste_synthese": dreh.get("dauer_erste_synthese")}
    if hg3d_motiv:   # nur mit Schalter und gewählter Hälfte; sonst bleibt info wie bisher
        info.update({"hg3d": "3d_" + str(hg3d_motiv) if getattr(renderer, "hg3d", None) is not None else "standard", "hg3d_fehler": hg3d_fehler})
    return video, cover, info
