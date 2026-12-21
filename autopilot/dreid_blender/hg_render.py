"""Rendert die 6 Hintergrund-Loops (code/licht/desk x dunkel/hell) mit Blender, kodiert per ffmpeg und prueft sie.
Aufruf: python3 hg_render.py [--nur code_dunkel,desk_hell]
Ausgabe: assets/hg3d/<motiv>_<variante>.mp4 (720x1280, 15 fps, 150 Bilder, H.264 yuv420p, ohne Ton, <= 4 MB).
Ablauf je Loop: Blender -> PNG-Folge (Arbeitsordner) -> ffmpeg nach tmp-MP4 (crf steigt, bis <= 4 MB) -> Pruefung (Format, Bildzahl 150,
Naht) -> erst dann os.replace nach assets/hg3d. Jeder Fehler beendet das Skript mit rc 1 und nennt Motiv/Variante; nie eine halbe MP4 im Ziel.
Nur Standardbibliothek + ffmpeg/ffprobe (Nahtwert ueber ffmpeg-Filter blend=difference + signalstats, kein numpy noetig)."""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HIER = Path(__file__).resolve().parent
ROOT = HIER.parents[1]
ZIEL = ROOT / "assets" / "hg3d"
BLENDER = Path(os.environ.get("HG_BLENDER", str(Path.home() / "Arbeit/ig-autopilot/welle3/dreid-runde/blender/Blender.app/Contents/MacOS/Blender")))
ARBEIT = Path(os.environ.get("HG_ARBEIT", str(Path.home() / "Arbeit/ig-autopilot/welle3/hg3d-runde/p1")))
MOTIVE, VARIANTEN = ("code", "licht", "desk"), ("dunkel", "hell")
W, H, FPS, N = 720, 1280, 15, 150
MAX_BYTES = 4 * 1000 * 1000   # "4 MB" dezimal (strenger als MiB)
CRF_START, CRF_MAX, CRF_SCHRITT = 22, 40, 3
NAHT_FAKTOR = 2.0
NAHT_EPS = 0.02   # absolute Toleranz (Pixelwerte 0-255) gegen Kodierrauschen bei fast statischen Loops
BLENDER_TIMEOUT = 600


class HgFehler(Exception):
    pass


def lauf(cmd, was, timeout=None):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as e:
        raise HgFehler(f"{was}: Zeitlimit {timeout} s") from e
    except OSError as e:
        raise HgFehler(f"{was}: nicht startbar ({e})") from e


def rendere_png(motiv, variante, png_dir):
    """Blender-Lauf: 150 PNGs nach png_dir. rc != 0 -> HgFehler."""
    png_dir.mkdir(parents=True, exist_ok=True)
    skript = HIER / f"hg_{motiv}.py"
    cmd = [str(BLENDER), "-b", "--factory-startup", "--python-exit-code", "1", "--python", str(skript), "--",
           "--variante", variante, "--ausgabe", str(png_dir)]
    r = lauf(cmd, f"{motiv}_{variante}: Blender", BLENDER_TIMEOUT)
    if r.returncode != 0:
        ende = " | ".join((r.stdout + r.stderr).strip().splitlines()[-4:])[-400:]
        raise HgFehler(f"{motiv}_{variante}: Blender rc {r.returncode}: {ende}")
    fehlt = [i for i in range(1, N + 1) if not (png_dir / f"f_{i:04d}.png").exists()]
    if fehlt:
        raise HgFehler(f"{motiv}_{variante}: {len(fehlt)} PNG fehlen (erstes: {fehlt[0]})")


def kodiere(png_dir, ziel, crf):
    cmd = ["ffmpeg", "-loglevel", "error", "-y", "-framerate", str(FPS), "-start_number", "1", "-i", str(png_dir / "f_%04d.png"),
           "-an", "-c:v", "libx264", "-preset", "slow", "-crf", str(crf), "-pix_fmt", "yuv420p", "-r", str(FPS),
           "-movflags", "+faststart", str(ziel)]
    r = lauf(cmd, "ffmpeg", 300)
    if r.returncode != 0 or not Path(ziel).exists():
        raise HgFehler(f"ffmpeg rc {r.returncode}: {r.stderr.strip()[-300:]}")


def kodiere_bis_klein(png_dir, ziel, max_bytes=MAX_BYTES):
    """Kodiert mit steigendem crf, bis die Datei <= max_bytes ist; Rueckgabe crf. Sonst HgFehler."""
    crf = CRF_START
    while crf <= CRF_MAX:
        kodiere(png_dir, ziel, crf)
        if Path(ziel).stat().st_size <= max_bytes:
            return crf
        crf += CRF_SCHRITT
    raise HgFehler(f"{Path(ziel).name}: auch mit crf {crf - CRF_SCHRITT} groesser als {max_bytes} Byte ({Path(ziel).stat().st_size})")


def probe(mp4):
    r = lauf(["ffprobe", "-v", "error", "-count_frames", "-show_entries",
              "stream=codec_type,codec_name,width,height,r_frame_rate,pix_fmt,nb_read_frames", "-of", "json", str(mp4)], "ffprobe", 60)
    if r.returncode != 0:
        raise HgFehler(f"ffprobe rc {r.returncode}: {r.stderr.strip()[-200:]}")
    return json.loads(r.stdout).get("streams", [])


def pruefe_bildzahl(mp4, soll=N):
    v = [s for s in probe(mp4) if s.get("codec_type") == "video"]
    if not v:
        raise HgFehler(f"{Path(mp4).name}: kein Videostrom")
    n = int(v[0].get("nb_read_frames", 0))
    if n != soll:
        raise HgFehler(f"{Path(mp4).name}: Bildzahl {n} statt {soll}")
    return n


def pruefe_format(mp4, w=W, h=H):
    s = probe(mp4)
    v = [x for x in s if x.get("codec_type") == "video"]
    if any(x.get("codec_type") == "audio" for x in s):
        raise HgFehler(f"{Path(mp4).name}: enthaelt Ton")
    if not v or (v[0]["width"], v[0]["height"]) != (w, h) or v[0]["r_frame_rate"] != f"{FPS}/1" \
            or v[0]["pix_fmt"] != "yuv420p" or v[0]["codec_name"] != "h264":
        raise HgFehler(f"{Path(mp4).name}: Format falsch: {v[0] if v else None}")


def _yavg(mp4, graph):
    """Mittelwerte der Luma-Differenz (0-255) je Bild des Differenzbilds aus `graph` (Filtergraph mit Eingang [0:v])."""
    vf = graph + "blend=all_mode=difference,signalstats,metadata=print:key=lavfi.signalstats.YAVG:file=-"
    r = lauf(["ffmpeg", "-loglevel", "error", "-i", str(mp4), "-filter_complex", vf, "-an", "-f", "null", "-"], "ffmpeg-Naht", 120)
    if r.returncode != 0:
        raise HgFehler(f"ffmpeg-Naht rc {r.returncode}: {r.stderr.strip()[-200:]}")
    return [float(x) for x in re.findall(r"lavfi\.signalstats\.YAVG=([0-9.]+)", r.stdout)]


def naht_werte(mp4):
    """(Naht, Mittel benachbart): mittlere absolute Pixeldifferenz (Luma 0-255) letztes -> erstes Bild und Mittel ueber alle Nachbarpaare."""
    n = pruefe_bildzahl(mp4, soll=_anzahl(mp4))
    nb = _yavg(mp4, f"[0:v]format=gray,split[a][b];[a]trim=start_frame=1,setpts=PTS-STARTPTS[x];[b]trim=end_frame={n - 1},setpts=PTS-STARTPTS[y];[x][y]")
    naht = _yavg(mp4, f"[0:v]format=gray,split[a][b];[a]select=eq(n\\,{n - 1}),setpts=PTS-STARTPTS[x];[b]select=eq(n\\,0),setpts=PTS-STARTPTS[y];[x][y]")
    if len(nb) != n - 1 or len(naht) != 1:
        raise HgFehler(f"{Path(mp4).name}: Nahtmessung unvollstaendig ({len(nb)} Paare, {len(naht)} Naht)")
    return naht[0], sum(nb) / len(nb)


def _anzahl(mp4):
    v = [s for s in probe(mp4) if s.get("codec_type") == "video"]
    if not v:
        raise HgFehler(f"{Path(mp4).name}: kein Videostrom")
    return int(v[0]["nb_read_frames"])


def pruefe_naht(mp4):
    naht, mittel = naht_werte(mp4)
    if naht > NAHT_FAKTOR * mittel + NAHT_EPS:
        raise HgFehler(f"{Path(mp4).name}: Naht {naht:.3f} > {NAHT_FAKTOR} x Nachbarmittel {mittel:.3f}")
    return naht, mittel


def veroeffentliche(tmp_mp4, name, ziel_dir=None):
    """Atomar nach assets/hg3d/<name>.mp4 (ueberschreibt, keine Duplikate)."""
    ziel_dir = Path(ziel_dir or ZIEL)
    ziel_dir.mkdir(parents=True, exist_ok=True)
    tmp = ziel_dir / f".{name}.part"
    shutil.copyfile(tmp_mp4, tmp)
    os.replace(tmp, ziel_dir / f"{name}.mp4")


def loop(motiv, variante, messwerte):
    name = f"{motiv}_{variante}"
    png_dir = ARBEIT / "tmp" / name
    t0 = time.time()
    rendere_png(motiv, variante, png_dir)
    render_s = time.time() - t0
    tmp_mp4 = ARBEIT / "tmp" / f"{name}.mp4"
    try:
        crf = kodiere_bis_klein(png_dir, tmp_mp4)
        pruefe_format(tmp_mp4)
        n = pruefe_bildzahl(tmp_mp4)
        naht, mittel = pruefe_naht(tmp_mp4)
    except HgFehler as e:
        raise HgFehler(f"{name}: {e}") from e
    veroeffentliche(tmp_mp4, name)
    for i in (1, 75, 150):
        shutil.copyfile(png_dir / f"f_{i:04d}.png", ARBEIT / f"{name}_bild{i:03d}.png")
    messwerte[name] = {"bytes": (ZIEL / f"{name}.mp4").stat().st_size, "crf": crf, "bilder": n, "renderzeit_s": round(render_s, 1),
                       "naht": round(naht, 3), "nachbarmittel": round(mittel, 3)}
    print(f"OK {name}: {messwerte[name]}", flush=True)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--nur", help="Komma-Liste, z. B. code_dunkel,desk_hell")
    a = ap.parse_args(argv)
    alle = [f"{m}_{v}" for m in MOTIVE for v in VARIANTEN]
    wahl = a.nur.split(",") if a.nur else alle
    if any(w not in alle for w in wahl):
        print(f"FEHLER: unbekannt in --nur (erlaubt: {', '.join(alle)})", file=sys.stderr)
        return 2
    (ARBEIT / "tmp").mkdir(parents=True, exist_ok=True)
    mw_pfad = ARBEIT / "messwerte.json"
    messwerte = json.loads(mw_pfad.read_text()) if mw_pfad.exists() else {}
    try:
        for w in wahl:
            m, v = w.split("_")
            loop(m, v, messwerte)
            mw_pfad.write_text(json.dumps(messwerte, indent=1))
    except HgFehler as e:
        print(f"FEHLER: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
