"""Bewegter 3D-Hintergrund (vorgerenderte Blender-Loops) hinter den Reels, Schalter HG3D_AN=ja (sonst alles wie bisher).

Loop-Dateien: assets/hg3d/<motiv>_<variante>.mp4 (Motiv code|licht|desk, Variante dunkel für glow, hell für den Look hell).
Gelesen wird per ffmpeg-Pipe (rawvideo rgb24) Bild für Bild, nie komplett im RAM. `frame(t)` liefert ein PIL-Bild (RGBA, 1080x1920,
weich hochskaliert, Lesbarkeitsschicht eingerechnet); der Loop wiederholt sich modulo seiner Länge. Der Renderer fragt aufsteigend
ab; ein Rücksprung (Loop-Ende) öffnet die Pipe neu. Jeder Fehler wird zu HG3DFehler: der Aufrufer nimmt dann den normalen Hintergrund."""
import hashlib
import re
import subprocess
import threading
from pathlib import Path

from PIL import Image, ImageFilter

from .konfig import ROOT

ENV_SCHALTER = "HG3D_AN"
MOTIVE = ("code", "licht", "desk")
VARIANTEN = ("dunkel", "hell")
STANDARD_MOTIV = "desk"
ZIEL_W, ZIEL_H = 1080, 1920
# Lesbarkeitsschicht (Stärke 0..1): dunkel = auf dieses Maß abdunkeln, hell = so weit zu Weiß aufhellen, plus Weichzeichnen der kleinen Quelle
STAERKE_DUNKEL = 0.45
STAERKE_HELL = 0.45
BLUR_HELL = 2.5            # Radius in Pixeln der Quelle (vor dem Hochskalieren)
PROBE_TIMEOUT_S = 20       # ffmpeg -i (Länge, Größe)
BILD_TIMEOUT_S = 20        # ein Bild lesen (Start der Pipe eingeschlossen); darüber wird ffmpeg beendet
ENDE_TIMEOUT_S = 2         # nach dem Ende der Pipe auf den Exit-Code von ffmpeg warten
MAX_QUELLE = 2000          # Kantenlänge der Quelle höchstens (Schutz vor absurden Dateien)
MAX_BILDER = 20000


class HG3DFehler(Exception):
    """Loop nicht nutzbar (Datei fehlt, kaputt, ffmpeg-Fehler, Zeitüberschreitung). Text kurz und ohne Pfade."""


def aktiv(env):
    """Nur HG3D_AN == "ja" schaltet ein; fehlt, leer oder alles andere: aus."""
    try:
        return (env or {}).get(ENV_SCHALTER) == "ja"
    except AttributeError:
        return False


def config_block(config):
    roh = config.get("hintergrund3d") if isinstance(config, dict) else None
    return roh if isinstance(roh, dict) else {}


def motiv_fuer(saeule, config=None):
    """Motiv zur Säule (config hintergrund3d.motive); Säule ohne Zuordnung oder unbekanntes Motiv: desk."""
    zuordnung = config_block(config).get("motive")
    if not isinstance(zuordnung, dict):
        return STANDARD_MOTIV
    schluessel = str(saeule or "").strip().lower().split(" ")[0]
    m = zuordnung.get(schluessel)
    return m if m in MOTIVE else STANDARD_MOTIV


def paritaet_hash(datum, thema, hook):
    """0 oder 1 aus sha1(datum|thema|hook): Wahl ohne bekannten Slot (Vorproduktion)."""
    h = hashlib.sha1(f"{datum}|{thema}|{hook}".encode("utf-8")).hexdigest()
    return int(h, 16) % 2


def ist_3d_hash(datum, thema, hook):
    return paritaet_hash(datum, thema, hook) == 0


def ist_3d_slot(slot, tag, slots):
    """Hälfte nach Slotnummer: Index des Slots in der sortierten Tagesliste plus Plantag, gerade = 3D. Bei 14 Slots genau 7; der
    Folgetag (tag + 1) kippt die Parität, also die andere Hälfte. Slot nicht in der Liste oder tag keine Zahl: None (Aufrufer nimmt Hash)."""
    try:
        i = sorted(slots).index(slot)
        return (i + int(tag)) % 2 == 0
    except (ValueError, TypeError):
        return None


def loop_pfad(motiv, variante, root=ROOT):
    return Path(root) / "assets" / "hg3d" / f"{motiv}_{variante}.mp4"


def _ffmpeg():
    from .reel import ffmpeg_exe
    return ffmpeg_exe()


class HG3D:
    """Ein Loop. `pfad` überschreibt die Standardablage (Tests). Der Konstruktor prüft die Datei und liest das erste Bild: ein
    kaputter Loop scheitert hier, nicht mitten im Rendern."""

    def __init__(self, motiv, variante, root=ROOT, pfad=None, ziel=(ZIEL_W, ZIEL_H)):
        if variante not in VARIANTEN:
            raise HG3DFehler("Variante unbekannt")
        self.motiv, self.variante, self.ziel = motiv, variante, ziel
        self.pfad = Path(pfad) if pfad else loop_pfad(motiv, variante, root)
        if not self.pfad.is_file():
            raise HG3DFehler("Loop-Datei fehlt")
        self._p = None
        self._pos = 0            # Index des nächsten Bildes, das die Pipe liefert
        self._letzt = (None, None)   # (Index, fertiges Bild)
        self._probe()
        lut = None
        if variante == "dunkel":
            lut = [int(i * (1 - STAERKE_DUNKEL)) for i in range(256)]
        else:
            lut = [int(i + (255 - i) * STAERKE_HELL) for i in range(256)]
        self._lut = lut
        self._bild(0)            # Fehler früh melden
        self._letzt = (None, None)

    # -- Datei prüfen --
    def _probe(self):
        try:
            r = subprocess.run([_ffmpeg(), "-nostdin", "-hide_banner", "-i", str(self.pfad)], capture_output=True, text=True,
                               timeout=PROBE_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            raise HG3DFehler("ffmpeg Zeitüberschreitung (Prüfung)") from None
        except OSError:
            raise HG3DFehler("ffmpeg nicht startbar") from None
        text = r.stderr or ""
        v = re.search(r"Video:[^\n]*?[ ,](\d{2,5})x(\d{2,5})[ ,\[]", text)
        d = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", text)
        fps = re.search(r"([\d.]+)\s*fps", text)
        if not v or not d or not fps:
            raise HG3DFehler("Loop nicht lesbar")
        self.w, self.h = int(v.group(1)), int(v.group(2))
        self.fps = float(fps.group(1))
        dauer = int(d.group(1)) * 3600 + int(d.group(2)) * 60 + float(d.group(3))
        self.n = int(round(dauer * self.fps))
        if not (16 <= self.w <= MAX_QUELLE and 16 <= self.h <= MAX_QUELLE and 1 <= self.fps <= 120 and 1 <= self.n <= MAX_BILDER):
            raise HG3DFehler("Loop-Maße unplausibel")
        self.bytes_je_bild = self.w * self.h * 3

    # -- Pipe --
    def _oeffnen(self):
        self.schliessen()
        cmd = [_ffmpeg(), "-nostdin", "-v", "error", "-i", str(self.pfad), "-an", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
        try:
            self._p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        except OSError:
            self._p = None
            raise HG3DFehler("ffmpeg nicht startbar") from None
        self._pos = 0

    def _lies_bild(self):
        """Das nächste Bild der Pipe als Bytes; None nur bei sauberem Ende (ffmpeg beendet mit Code 0). Abbruch von ffmpeg
        (Code ungleich 0) oder Zeitüberschreitung (Zeitgeber beendet den Prozess) wird zu HG3DFehler, nie zu einem Loop-Ende."""
        p = self._p
        abgelaufen = threading.Event()

        def abbrechen():
            abgelaufen.set()
            p.kill()
        zeitgeber = threading.Timer(BILD_TIMEOUT_S, abbrechen)
        zeitgeber.start()
        try:
            teile, rest = [], self.bytes_je_bild
            while rest > 0:
                stueck = p.stdout.read(rest)
                if not stueck:
                    break
                teile.append(stueck)
                rest -= len(stueck)
        finally:
            zeitgeber.cancel()
        if rest > 0:
            if abgelaufen.is_set():
                raise HG3DFehler("ffmpeg Zeitüberschreitung")
            try:
                rc = p.wait(timeout=ENDE_TIMEOUT_S)
            except subprocess.TimeoutExpired:
                p.kill()
                raise HG3DFehler("ffmpeg Zeitüberschreitung") from None
            if rc != 0:
                raise HG3DFehler("ffmpeg Abbruch")
            return None
        self._pos += 1
        return b"".join(teile)

    def _roh(self, i, neu_versucht=False):
        """Rohbytes des Bildes i (0..n-1). Aufsteigende Abfrage liest weiter; bei Rücksprung oder Pipe-Ende wird neu geöffnet."""
        if self._p is None or i < self._pos:
            self._oeffnen()
        roh = None
        while self._pos <= i:
            roh = self._lies_bild()
            if roh is None:
                break
        if roh is not None:
            return roh
        if self._pos == 0 or neu_versucht:   # nichts decodierbar (oder auch nach Neustart nicht)
            raise HG3DFehler("Loop nicht decodierbar")
        self.n = max(1, self._pos)           # nur nach sauberem Ende (Code 0): Kopf meldete mehr Bilder als da sind, tatsächliche Länge gilt
        self._oeffnen()
        return self._roh(i % self.n, True)

    def _bild(self, i):
        roh = self._roh(i)
        img = Image.frombytes("RGB", (self.w, self.h), roh)
        if self.variante == "hell":
            img = img.filter(ImageFilter.GaussianBlur(BLUR_HELL))
        if (self.w, self.h) != tuple(self.ziel):
            img = img.resize(self.ziel, Image.BICUBIC)
        return img.point(self._lut * 3)

    def index(self, t):
        """Nummer des Loop-Bildes zur Zeit t."""
        return int(max(0.0, t) * self.fps) % self.n

    def frame(self, t):
        """Bild zur Zeit t (Sekunden) als neues RGBA-Bild (der Aufrufer darf es verändern)."""
        return self.frame_rgb(t).convert("RGBA")

    def frame_rgb(self, t):
        """Wie frame, aber RGB und der interne Zwischenspeicher selbst: nur lesen, nie verändern (schnell, für glow)."""
        try:
            i = self.index(t)
            if self._letzt[0] != i:
                self._letzt = (i, self._bild(i))
            return self._letzt[1]
        except HG3DFehler:
            self.schliessen()
            raise
        except Exception as e:   # Speicher, PIL, Pipe: nie ein Ausfall des Reels
            self.schliessen()
            raise HG3DFehler(f"Loop-Fehler {type(e).__name__}") from None

    def schliessen(self):
        p, self._p = self._p, None
        if p is not None:
            try:
                p.kill()
            except OSError:
                pass
            try:
                p.stdout.close()
                p.wait(timeout=5)
            except Exception:
                pass

    def __del__(self):
        try:
            self.schliessen()
        except Exception:
            pass


def kurzfehler(e):
    """Kurzer Fehlertext fürs Logfeld `hintergrund_fehler`: nur eigene HG3DFehler-Texte, sonst der Typname (keine Pfade, keine Namen)."""
    return str(e)[:80] if isinstance(e, HG3DFehler) else type(e).__name__[:40]
