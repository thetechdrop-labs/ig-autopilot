"""3D-Renderer: ruft Blender headless (`blender -b --python`) und liefert PNG-Bilder fuer reel.DreidRenderer.

rendere_bilder(art, segs, dauer, wav, design, config, arbeit) -> (ordner, info); jeder Abbruch wirft DreidFehler.
BLENDER_BIN aus der Umgebung (Standard `blender`). CLI: python -m autopilot.dreid --probe <drehbuch.json> --art mg|figur"""
import argparse
import json
import logging
import math
import os
import re
import shutil
import signal
import struct
import subprocess
import sys
import time
import traceback
import wave
from array import array
from pathlib import Path

from .konfig import ROOT
from .stadt_ids import grenze

log = logging.getLogger(__name__)

ARTEN = ("mg", "figur", "stadt")
SKRIPTE = Path(__file__).resolve().parent / "dreid_blender"
STANDARD = {"slots": ["06:10", "18:10"], "render_fps": 15, "aufloesung": [720, 1280], "samples": 12, "timeout_s": 1200, "max_dauer": 35,
            "engine": "WORKBENCH", "engine_mg": "EEVEE", "stimme": "bf_emma"}
STORY_SPEED = 0.92      # Kokoro-Sprechgeschwindigkeit der Story-Stimme (figur): trocken, vorwurfsvoll; im echten Slot statt waehle_tempo
ENGINES = ("WORKBENCH", "EEVEE", "CYCLES")
PROBE_BILDER = 10        # nach so vielen Bildern wird die Gesamtzeit hochgerechnet
RMS_HZ = 60
DESIGN_3D = {"akzent": "#FF8A3D", "ink": "#FFFFFF", "hintergrund": "#08080A"}


# Serie Barkington (Art stadt): eigener Block `stadt` in config.yaml
STADT_STANDARD = {"slots": {"14:10": "A", "18:10": "E", "23:10": "B"}, "render_fps": 30, "aufloesung": [720, 1280], "samples": 12,
                  "engine": "EEVEE", "max_dauer": 80, "timeout_s": 7200, "stimme_town": "am_puck", "speed_town": 1.05,
                  "stimme_emma": "bf_emma", "speed_emma": 0.92}
# Unterblock `tempo` (Schnitte, Fahrt, Sprechtempo): Standard, kleinster und groesster Wert. Ohne den Block bleibt alles wie vorher.
TEMPO_GRENZEN = {"max_s": (2.6, 1.7, 10.0), "erster_s": (1.4, 0.8, 10.0), "fahrt": (1.0, 0.0, 2.0), "ruhe": (1.8, 0.0, 3.0),
                 "stimme": (1.2, 1.0, 1.2), "pause_max_s": (0.35, 0.1, 2.0)}


class DreidFehler(Exception):
    pass


def dreid_config(config):
    """Block `dreid` der Config mit Standardwerten; ungueltige Werte -> Standard."""
    roh = (config or {}).get("dreid")
    out = dict(STANDARD)
    for k, v in (roh if isinstance(roh, dict) else {}).items():
        if k in ("render_fps", "samples", "timeout_s", "max_dauer") and isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0:
            out[k] = v
        elif k == "aufloesung" and isinstance(v, (list, tuple)) and len(v) == 2 and all(isinstance(x, int) and 16 <= x <= 4096 for x in v):
            out[k] = list(v)
        elif k == "slots" and isinstance(v, list):
            out[k] = v
        elif k in ("engine", "engine_mg") and isinstance(v, str) and v.upper() in ENGINES:
            out[k] = v.upper()
        elif k == "stimme" and isinstance(v, str) and re.fullmatch(r"[a-z]{2}_[a-z]+", v):
            out[k] = v
    return out


def tempo_werte(roh):
    """Unterblock `tempo` mit Standardwerten, ausserhalb der Grenzen gekappt; None, wenn er fehlt oder kein Objekt ist."""
    if not isinstance(roh, dict):
        return None
    out = {}
    for k, (standard, unten, oben) in TEMPO_GRENZEN.items():
        v = roh.get(k)
        gut = isinstance(v, (int, float)) and not isinstance(v, bool) and v == v
        out[k] = float(min(oben, max(unten, v))) if gut else standard
    return out


def optik_werte(roh):
    """Unterblock `optik`: nur eingeschaltete Schalter (true; licht auch "ohne_linking"). Leer = alles wie bisher."""
    if not isinstance(roh, dict):
        return {}
    return {k: roh[k] for k in ("tonwert", "licht", "nah") if roh.get(k) is True or (k == "licht" and roh.get(k) == "ohne_linking")}


def stadt_config(config):
    """Block `stadt` der Config mit Standardwerten; ungueltige Werte -> Standard."""
    roh = (config or {}).get("stadt")
    out = dict(STADT_STANDARD)
    for k, v in (roh if isinstance(roh, dict) else {}).items():
        if k in ("render_fps", "samples", "timeout_s", "max_dauer", "speed_town", "speed_emma"):
            if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0:
                out[k] = v
        elif k == "aufloesung" and isinstance(v, (list, tuple)) and len(v) == 2 and all(isinstance(x, int) and 16 <= x <= 4096 for x in v):
            out[k] = list(v)
        elif k == "slots" and isinstance(v, dict):
            out[k] = v
        elif k == "engine" and isinstance(v, str) and v.upper() in ENGINES:
            out[k] = v.upper()
        elif k in ("stimme_town", "stimme_emma") and isinstance(v, str) and re.fullmatch(r"[a-z]{2}_[a-z]+", v):
            out[k] = v
        elif k == "tempo" and tempo_werte(v):
            out[k] = tempo_werte(v)
        elif k == "optik" and optik_werte(v):
            out[k] = optik_werte(v)
    return out


def waehle_engine(art, cfg):
    """DREID_ENGINE (Umgebung) vor config.dreid.engine (figur) bzw. engine_mg (mg); ungueltig -> CYCLES."""
    e = (os.environ.get("DREID_ENGINE") or cfg["engine_mg" if art == "mg" else "engine"]).upper()
    return e if e in ENGINES else "CYCLES"


def blender_bin():
    return os.environ.get("BLENDER_BIN") or "blender"


def rms_kurve(wav, hz=RMS_HZ):
    """Lautstaerke je 1/hz s, auf 0..1 normiert (95. Perzentil = 1), leicht geglaettet. Ohne Datei/Stimme: [0.0]."""
    try:
        with wave.open(str(wav), "rb") as w:
            sr, n, ch = w.getframerate(), w.getnframes(), w.getnchannels()
            roh = array("h")
            roh.frombytes(w.readframes(n))
    except (OSError, EOFError, wave.Error, TypeError):
        return [0.0]
    if ch > 1:
        roh = roh[::ch]
    fen = max(1, int(sr / hz))
    werte = []
    for i in range(0, len(roh), fen):
        blk = roh[i:i + fen]
        werte.append(math.sqrt(sum(x * x for x in blk) / len(blk)) / 32768.0 if blk else 0.0)
    if not werte:
        return [0.0]
    ref = sorted(werte)[int(0.95 * (len(werte) - 1))]
    if ref < 1e-4:
        return [0.0] * len(werte)
    norm = [min(1.0, w / ref) for w in werte]
    glatt, a = [], 0.0
    for w in norm:
        a = a * 0.45 + w * 0.55
        glatt.append(round(a, 3))
    return glatt


def png_groesse(pfad):
    """(breite, hoehe) aus dem PNG-Kopf oder None."""
    try:
        with open(pfad, "rb") as f:
            kopf = f.read(24)
    except OSError:
        return None
    if len(kopf) < 24 or kopf[:8] != b"\x89PNG\r\n\x1a\n" or kopf[12:16] != b"IHDR":
        return None
    return struct.unpack(">II", kopf[16:24])


def _stoppen(p):
    """Beendet den ganzen Prozessbaum (Popen mit start_new_session): unter xvfb-run haengen Blender und Xvfb als Kinder am Wrapper."""
    try:
        try:
            pgid = os.getpgid(p.pid)
        except ProcessLookupError:
            pgid = p.pid
        if pgid == os.getpgrp():   # Sicherung: nie die eigene Gruppe toeten
            raise OSError("eigene Prozessgruppe")
        os.killpg(pgid, signal.SIGKILL)
    except (OSError, AttributeError):
        try:
            p.kill()
        except OSError:
            pass
    try:
        p.wait(timeout=10)
    except Exception:
        pass


def _log_ende(logpfad, zeilen=6, maxlen=400):
    """Letzte Zeilen des Blender-Logs, gekuerzt; Home-Pfade (Benutzername) werden unkenntlich gemacht."""
    try:
        text = Path(logpfad).read_text(errors="replace")
    except OSError:
        return ""
    ende = " | ".join(z.strip() for z in text.strip().splitlines()[-zeilen:] if z.strip())
    ende = re.sub(r"(/Users|/home)/[^/\s]+", r"\1/~", ende)
    return ende[-maxlen:]


class EngineFehler(DreidFehler):
    """Blender lief mit einer GL-Engine (WORKBENCH/EEVEE) nicht durch (rc != 0, z. B. kein GL-Kontext): Rueckfall auf CYCLES."""


# Handlungen (Serie stadt): (Sekunden Vorlauf vor dem Wort, Dauer ohne `bis`; None = bis Szenenende)
HANDLUNG_ZEIT = {"laeuten": (0.1, None), "husten": (0.05, 1.15), "sinken": (0.1, 0.55), "kratzen": (0.1, 1.0), "schreiben": (0.1, 0.8),
                 "anlegen": (0.1, 0.5), "klatschen": (0.15, None), "tragen": (0.1, None)}
REIHE_VORLAUF = 0.15   # Schnitt auf die Halsbandreihe vor ihrem Namen


def _wort_kern(w):
    return re.sub(r"[^\w']+", "", str(w).replace("’", "'").lower())


BEWEGUNG_S = 0.45   # wie dreid_blender/stadt_bewegung.DAUER
ZEIGER_S = 1.2      # wie stadt_bewegung.ZEIGER_S
WURF_S = 0.35       # wie stadt_bewegung.WURF_S: Flug bis zum Treffer
KIPP_S = 0.55       # wie stadt_bewegung.KIPP_S: Umfallen samt Nachfedern
GLAS_S = 0.8        # wie stadt_glas.FLUG_S: so lange steigt der Glasinhalt
FLUG_S = 0.6        # wie stadt_bewegung.FLUG_S: so lange fliegt ein Lichtpunkt
AUGEN_AUF_S = 1.25  # so lange blinzelt am Filmanfang niemand


def augen_auf(szene, folge, start):
    """Feld augen_auf (Sekunde im Film) fuer Szene 1: nur mit regelzeile oder `ab` in Sekunden, sonst leer."""
    zahl = any(isinstance(b.get("ab"), (int, float)) and not isinstance(b.get("ab"), bool) for b in (szene or {}).get("bewegung") or [])
    return {"augen_auf": round(start + AUGEN_AUF_S, 4)} if szene and (zahl or (folge or {}).get("regelzeile") is True) else {}


def loese_handlungen(szene, woerter, start, ende):
    """Handlungen am Wort -> Handlungen mit t0/t1 (Sekunden im Film), nie ueber start/ende der Szene hinaus. `bis` (optional): Wort, mit dessen
    Ende die Handlung fertig ist. Halsbandliste: `reihen` = [[Name, Zeit]] fuer jeden gesprochenen Namen. Szene ohne die Felder: unveraendert."""
    if not isinstance(szene, dict):
        return szene
    if szene.get("leerer_tisch") and szene.get("set") != "school":
        raise DreidFehler("leerer_tisch gibt es nur im Set school")
    band = szene["aufschrift"].get("collar") if isinstance(szene.get("aufschrift"), dict) else None
    if not szene.get("handlungen") and not isinstance(band, list) and not szene.get("bewegung") and not szene.get("klasse_ab"):
        return szene
    zeiten = [(_wort_kern(w[0]), float(w[1]), float(w[2])) for w in woerter]

    def finde(wort, n=1, ab=-1.0):
        treffer = [z for z in zeiten if z[0] == _wort_kern(wort) and z[1] >= ab]
        if not wort or not isinstance(n, int) or not 1 <= n <= len(treffer):
            raise DreidFehler(f"handlung: Wort {wort!r} (n={n}) kommt in der Szene {len(treffer)}-mal vor")
        return treffer[n - 1]
    out, da = [], {f.get("id") for f in szene.get("figuren") or []}
    for h in szene.get("handlungen") or []:
        art, wer = h.get("art"), h.get("wer")
        if art not in HANDLUNG_ZEIT:
            raise DreidFehler(f"handlung: unbekannte Art {art!r}")
        if (wer is not None or art in ("husten", "sinken", "anlegen", "tragen")) and wer not in da:
            raise DreidFehler(f"handlung {art}: {wer!r} steht nicht in der Szene")
        if art == "tragen" and len(da) != 3:
            raise DreidFehler("handlung tragen: braucht genau zwei Helfer neben der getragenen Figur")
        if art == "klatschen" and not da and szene.get("menge") is not True:
            raise DreidFehler("handlung klatschen: niemand in der Szene")
        vor, dauer = HANDLUNG_ZEIT[art]
        _, w0, _ = finde(h.get("wort"), h.get("n", 1))
        t0 = max(start, w0 - vor)
        t1 = finde(h["bis"], 1, w0)[2] if h.get("bis") else ende if dauer is None else t0 + dauer
        out.append({"art": art, "t0": round(t0, 4), "t1": round(min(t1, ende), 4), **({"wer": wer} if wer else {})})
    neu = {**szene, "handlungen": out} if out else dict(szene)
    if szene.get("bewegung"):
        def wann(b):
            ab = b.get("ab")
            if isinstance(ab, (int, float)) and not isinstance(ab, bool):   # Sekunden seit Szenenbeginn
                if not 0 <= ab <= ende - start:
                    raise DreidFehler(f"bewegung {b.get('art')}: ab={ab} liegt nicht in der Szene (0 bis {ende - start:.2f} s)")
                return start + ab
            return None if ab is None else finde(ab, b.get("n", 1))[1]
        worte = [wann(b) for b in szene["bewegung"]]
        dauern = [{"licht": FLUG_S, "zeiger": ZEIGER_S, "kippen": KIPP_S, "wurf": WURF_S, "glas": GLAS_S}.get(b.get("art"), BEWEGUNG_S) for b in szene["bewegung"]]
        zeit = [None if w is None else round(max(start, min(w, ende - d)), 4) for w, d in zip(worte, dauern)]   # ganz innerhalb der Szene, sonst sieht man den Uebergang nicht
        belegt, tueren = {}, {}
        teil_von = lambda b: ({"weg": "da", "aufstehen": "sitz"}.get(b["art"], b["art"]), b.get("wer"), b.get("hand"))
        gemischt = {t: start for t in map(teil_von, szene["bewegung"])
                    if len({isinstance(b["ab"], str) for b in szene["bewegung"] if teil_von(b) == t and b.get("ab") is not None}) == 2}
        for k in sorted((k for k, w in enumerate(worte) if w is not None), key=lambda k: worte[k]):   # am Szenenende auf denselben Beginn geklemmt: Reihenfolge der Woerter behalten
            b = szene["bewegung"][k]
            if b["art"] in ("tuer", "riegel") or b["art"] == "gehen" and b.get("ziel") == "herein":
                # je Tuer bleibt die Reihenfolge der Woerter ueber alle Arten erhalten: sonst ginge nach dem Klemmen die Tuer vor dem Riegel auf
                nrn = (1, 2, 3) if b.get("nr") == "alle" else (b.get("nr", 2),)
                for n in nrn:
                    if n in tueren:
                        davor, wort = tueren[n]
                        zeit[k] = round(max(zeit[k], davor if wort == worte[k] else davor + 0.05), 4)
                tueren.update({n: (zeit[k], worte[k]) for n in nrn})
                continue
            teil = teil_von(b)
            art_ab = isinstance(b["ab"], str)
            if teil in gemischt:   # Wort und Zahl fuer dasselbe Teil: nach der Zeit, der spaetere Uebergang erst nach dem frueheren
                zeit[k] = round(max(zeit[k], gemischt[teil]), 4)
                gemischt[teil] = zeit[k] + dauern[k]
            marke = (worte[k], art_ab)
            while belegt.get((*teil, zeit[k]), marke) != marke:   # zweimal dasselbe Wort bleibt ein Fehler
                zeit[k] = round(zeit[k] + 0.05, 4)
            belegt[(*teil, zeit[k])] = marke
        neu["bewegung"] = [{**{k: v for k, v in b.items() if k not in ("ab", "n")}, "t0": t0} for b, t0 in zip(szene["bewegung"], zeit)]
    if szene.get("klasse_ab"):
        neu["klasse_t0"] = round(max(start, min(finde(neu.pop("klasse_ab"))[1], ende - BEWEGUNG_S)), 4)
    if isinstance(band, list):
        gesprochen = {z[0] for z in zeiten}
        neu["reihen"] = sorted(([n, round(max(start, finde(n)[1] - REIHE_VORLAUF), 4)] for n in dict.fromkeys(band) if _wort_kern(n) in gesprochen),
                               key=lambda x: x[1])
    return neu


def job_aus(art, segs, dauer, wav, design, cfg, ordner, engine, folge=None):
    """Job-Dict fuer das Blender-Skript (Segmente mit Story-Feldern set/figuren/woerter, RMS-Kurve, Engine)."""
    fps, (bw, bh) = int(cfg["render_fps"]), cfg["aufloesung"]
    d = {**DESIGN_3D, **{k: v for k, v in (design or {}).items() if k in DESIGN_3D and isinstance(v, str)}}
    fonts = ROOT / "assets" / "fonts"

    def wz(s):
        out = []
        for w in s.get("woerter") or []:
            try:
                out.append([str(w[0]), float(w[1]), float(w[2])])
            except (TypeError, ValueError, IndexError):
                pass
        return out
    job = {"art": art, "fps": fps, "aufloesung": [bw, bh], "samples": int(cfg["samples"]), "dauer": float(dauer),
            "frames": max(1, int(round(dauer * fps))), "ausgabe": str(ordner), "design": d,
            "font": str(fonts / "Inter.ttf"), "font_mono": str(fonts / "JetBrainsMono.ttf"),
            "segs": [{"art": s.get("art"), "bild": str(s.get("bild") or ""), "sprech": str(s.get("sprech") or ""),
                      "code": s.get("code") if isinstance(s.get("code"), str) else None,
                      "set": s.get("set") if isinstance(s.get("set"), str) else None,
                      "figuren": [str(x) for x in s["figuren"]] if isinstance(s.get("figuren"), list) else [],
                      "woerter": wz(s),
                      "start": float(s.get("start", 0.0)), "dauer": float(s.get("dauer", 0.0))} for s in segs],
            "rms": rms_kurve(wav), "rms_hz": RMS_HZ, "engine": engine}
    if art == "stadt":   # jedes seg mit Szenen-Dict (Outro: None, letzte Szene halten), Job mit serie/folge/titel
        for j, s in zip(job["segs"], segs):
            j["szene"] = loese_handlungen(s.get("szene"), j["woerter"], j["start"], j["start"] + j["dauer"])
            if j is job["segs"][0] and j["szene"]:
                j["szene"] = {**j["szene"], **augen_auf(s.get("szene"), folge, j["start"])}
            if s.get("art") == "outro":   # die Schlusszeile spricht der Erzaehler: niemand im stehenden Bild bewegt den Mund
                ab = int(j["start"] * RMS_HZ)
                job["rms"] = job["rms"][:ab] + [0.0] * len(job["rms"][ab:])
        job.update({k: (folge or {}).get(k) for k in ("serie", "folge", "titel")})
        if cfg.get("tempo"):   # Schnitte und Fahrt plant stadt.regie allein aus diesem Auftrag
            job["tempo"] = {k: cfg["tempo"][k] for k in ("max_s", "erster_s", "fahrt", "ruhe")}
            job["tempo"]["max_s"] = grenze((folge or {}).get("id"), "tempo_max_s", job["tempo"]["max_s"])
        if cfg.get("optik"):
            job["optik"] = dict(cfg["optik"])
    return job


def _braucht_xvfb():
    """Linux ohne Display: GL-Engines laufen nur unter xvfb-run (Mesa llvmpipe). DREID_XVFB=1 erzwingt, =0 sperrt."""
    v = os.environ.get("DREID_XVFB")
    if v in ("0", "1"):
        return v == "1" and bool(shutil.which("xvfb-run"))
    return sys.platform.startswith("linux") and not os.environ.get("DISPLAY") and bool(shutil.which("xvfb-run"))


def _lauf(art, job, cfg, arbeit, ordner, frames, bw, bh, t0, engine):
    """Ein Blender-Lauf in `ordner`; Zeitlimit zaehlt ab t0 (Gesamtzeit inkl. Rueckfall). Rueckgabe: PNG-Liste."""
    jobpfad = arbeit / "dreid_job.json"
    jobpfad.write_text(json.dumps(job), encoding="utf-8")
    cmd = [blender_bin(), "-b", "--factory-startup", "--python-exit-code", "1", "--python", str(SKRIPTE / f"{art}.py"), "--", str(jobpfad)]
    if engine != "CYCLES" and _braucht_xvfb():
        cmd = ["xvfb-run", "-a", "-s", "-screen 0 1280x1024x24"] + cmd   # Linux ohne GPU: Mesa llvmpipe ueber virtuelles Display
    logpfad = arbeit / "dreid_blender.log"
    try:
        with open(logpfad, "wb") as lg:
            p = subprocess.Popen(cmd, stdout=lg, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                 start_new_session=True)   # eigene Prozessgruppe: Timeout-Kill trifft auch xvfb-run-Kinder
    except OSError as e:
        raise DreidFehler(f"Blender nicht startbar ({cmd[0]}): {e}") from e
    geprueft = False
    tl = cfg["timeout_s"]
    while True:
        try:
            rc = p.wait(timeout=0.4)
            break
        except subprocess.TimeoutExpired:
            pass
        if time.time() - t0 > tl:
            _stoppen(p)
            raise DreidFehler(f"Blender-Timeout nach {tl} s")
        if not geprueft:
            pngs = sorted(ordner.glob("f_*.png"))
            if len(pngs) >= PROBE_BILDER:
                geprueft = True
                n = PROBE_BILDER - 2   # das letzte Bild kann noch geschrieben werden
                m0, m1 = pngs[0].stat().st_mtime, pngs[n - 1].stat().st_mtime
                je_bild = max(0.0, m1 - m0) / (n - 1)
                hoch = (m0 - t0) + je_bild * frames
                log.info("Hochrechnung 3D: %.0f s fuer %d Bilder (%.2f s je Bild, %s)", hoch, frames, je_bild, engine)
                if hoch > tl:
                    _stoppen(p)
                    raise DreidFehler(f"Hochrechnung {hoch:.0f} s liegt ueber timeout_s {tl}")
    if rc != 0:
        ende = _log_ende(logpfad)
        fehler = EngineFehler if engine != "CYCLES" else DreidFehler
        raise fehler(f"Blender rc {rc}: {ende}")
    pngs = sorted(ordner.glob("f_*.png"))
    if len(pngs) != frames:
        raise DreidFehler(f"{len(pngs)} statt {frames} PNG-Bilder")
    for pn in pngs:
        if png_groesse(pn) != (bw, bh):
            raise DreidFehler(f"PNG {pn.name} hat Groesse {png_groesse(pn)} statt {(bw, bh)}")
    return pngs


def rendere_bilder(art, segs, dauer, wav, design, config, arbeit, folge=None):
    if art not in ARTEN:
        raise DreidFehler(f"unbekannte 3D-Art: {art!r}")
    cfg = stadt_config(config) if art == "stadt" else dreid_config(config)
    (bw, bh) = cfg["aufloesung"]
    frames = max(1, int(round(dauer * int(cfg["render_fps"]))))
    arbeit = Path(arbeit)
    engine = waehle_engine(art, cfg)
    t0 = time.time()
    versuche = [engine] + (["CYCLES"] if engine != "CYCLES" and art == "mg" else [])   # figur/stadt: CYCLES zu langsam, kein Rueckfall
    for i, eng in enumerate(versuche):
        ordner = arbeit / f"dreid_bilder_{int(time.time() * 1000)}"   # frisch je Aufruf: keine Altbilder
        ordner.mkdir(parents=True, exist_ok=True)
        job = job_aus(art, segs, dauer, wav, design, cfg, ordner, eng, folge)
        try:
            pngs = _lauf(art, job, cfg, arbeit, ordner, frames, bw, bh, t0, eng)
            break
        except EngineFehler as e:
            if i + 1 >= len(versuche):
                if art != "mg" and eng != "CYCLES":   # CYCLES-Rueckfall waere ca. 3500 s gegen timeout_s 1200: gar nicht erst versuchen
                    raise DreidFehler(f"3D-Engine {eng} fehlgeschlagen, kein CYCLES-Rueckfall fuer {art} (zu langsam): {e}") from e
                raise
            log.warning("3D-Engine %s nicht verfuegbar (%s): Rueckfall auf CYCLES", eng, str(e).replace("\n", " ")[-160:])
    render_s = time.time() - t0
    try:
        engine = str(json.loads((ordner / "info.json").read_text(encoding="utf-8")).get("engine") or eng)
    except (OSError, ValueError):
        engine = eng
    return ordner, {"render_s": round(render_s, 1), "render_engine": engine, "bilder": len(pngs)}


# ---------- CLI: Probe-Reel ----------
def _attrappe_stimme(reel):
    """Ersatz fuer Kokoro: leises Murmeln im Silbentakt (Wortzahl bestimmt die Laenge), damit Untertitel und Mund laufen."""
    import numpy as np

    class Murmeln:
        def create(self, text, voice=None, speed=1.0, lang=None):
            sr = 24000
            n = max(1, len(text.split()))
            s = n * 0.36 / max(speed, 0.1)
            t = np.arange(int(sr * s)) / sr
            env = np.abs(np.sin(2 * np.pi * 3.2 * t)) ** 0.7
            return (0.12 * env * np.sin(2 * np.pi * 170 * t)).astype(np.float32), sr
    reel.lade_stimme = lambda root, config: reel.Stimme(Murmeln(), "attrappe", "en-us")


def probe(drehbuch, art, aus, kokoro_dir=None, timeout_s=None, speed=None, name=None):
    """speed: nur Probe, Kokoro-Sprechgeschwindigkeit (z. B. 0.92); Standard ist das Reel-Tempo `normal`."""
    from . import reel
    from .konfig import lade_config
    aus = Path(aus)
    aus.mkdir(parents=True, exist_ok=True)
    config = lade_config()
    if timeout_s:   # nur Probe: ausgelasteter Rechner
        config["dreid"] = {**dreid_config(config), "timeout_s": timeout_s}
    dreh = json.loads(Path(drehbuch).read_text(encoding="utf-8"))
    dreh = dreh.get("drehbuch", dreh)
    kd = Path(kokoro_dir) if kokoro_dir else ROOT / config.get("kokoro_dir", "assets/kokoro")
    if (kd / "kokoro-v1.0.onnx").is_file() and (kd / "voices-v1.0.bin").is_file():
        config["kokoro_dir"] = str(kd)
        stimme = "Kokoro"
    else:
        _attrappe_stimme(reel)
        stimme = "Attrappe (Kokoro fehlt)"
        print("Hinweis: Kokoro nicht gefunden, Stimme ist eine leise Attrappe", file=sys.stderr)
    designs = reel.lade_designs(config)
    tempo = None
    if speed:
        reel.TEMPOS["probe"] = round(1.0 / float(speed), 4)   # tempo = 1/speed (nur in diesem Prozess)
        tempo = "probe"
    t0 = time.time()
    video, cover, info = reel.erzeuge_reel(dreh, aus, config, os.environ, name=name or art, design=designs.get("glow"), dreid=art, tempo=tempo)
    fehler = reel.pruefe_ausgabe(video, dreid_config(config)["max_dauer"])
    if fehler:
        raise SystemExit("pruefe_ausgabe: " + "; ".join(fehler))
    for i, anteil in enumerate((0.08, 0.45, 0.8), 1):
        reel.titelbild(video, aus / f"{name or art}_still{i}.png", t=round(info["dauer"] * anteil, 2))
    zeile = (f"{art}: render_s={info['render_s']} bilder={info['bilder']} bilder_je_s={info['bilder'] / max(info['render_s'], 0.1):.2f} "
             f"engine={info['render_engine']} dauer={info['dauer']:.1f}s gesamt_s={time.time() - t0:.0f} stimme={stimme}\n")
    with open(aus / "zeiten.txt", "a", encoding="utf-8") as f:
        f.write(zeile)
    print(zeile, end="")
    return video


def _fehlerzeile(aus, name, art, typ, grund):
    """Probe: gescheiterter Arm bekommt trotzdem eine Zeile in zeiten.txt (Status FEHLER), damit der andere Arm und der Upload vollstaendig bleiben."""
    grund = re.sub(r"(/Users|/home)/[^/\s]+", r"\1/~", grund)
    try:
        Path(aus).mkdir(parents=True, exist_ok=True)
        with open(Path(aus) / "zeiten.txt", "a", encoding="utf-8") as f:
            f.write(f"{name} ({art}): FEHLER {typ}: {grund}\n")
    except OSError:
        pass


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m autopilot.dreid")
    ap.add_argument("--probe", required=True, help="Drehbuch-JSON")
    ap.add_argument("--art", required=True, choices=ARTEN)
    ap.add_argument("--aus", default="probe", help="Ausgabeordner (Standard ./probe)")
    ap.add_argument("--kokoro-dir", default=None)
    ap.add_argument("--timeout-s", type=int, default=None, help="Probe: Render-Timeout statt config.dreid.timeout_s")
    ap.add_argument("--speed", type=float, default=None, help="Probe: Sprechgeschwindigkeit (z. B. 0.92), Standard Reel-Tempo normal")
    ap.add_argument("--name", default=None, help="Probe: Dateiname ohne Endung (Standard: Art)")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(levelname)s %(name)s: %(message)s")   # log.info (Hochrechnung) sichtbar
    try:
        probe(a.probe, a.art, a.aus, a.kokoro_dir, a.timeout_s, a.speed, a.name)
    except (DreidFehler, SystemExit, Exception) as e:   # nie still: Meldung auf stderr, Zeile in zeiten.txt, Traceback fuer Fremdfehler
        if isinstance(e, SystemExit) and e.code in (0, None):
            return 0
        grund = str(e.code if isinstance(e, SystemExit) else e).replace("\n", " ")[:400]
        if not isinstance(e, (DreidFehler, SystemExit)):
            traceback.print_exc()
        print(f"{type(e).__name__}: {grund}", file=sys.stderr)
        _fehlerzeile(a.aus, a.name or a.art, a.art, type(e).__name__, grund)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
