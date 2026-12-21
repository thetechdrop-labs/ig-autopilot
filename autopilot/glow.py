"""Reel-Design `glow` (design.look == "glow"): dunkler Grund, Neon-Linien mit Glow, Maskottchen Clawd, Wort-Untertitel mit Box,
Fortschrittsbalken. Statische Ebenen (Grund + Glow-Grafik + Text) werden je Szene einmal berechnet; je Frame wird nur kopiert
und Clawd, Untertitel und Balken daraufgelegt. Alles Wichtige liegt oberhalb y=1520 (unten ~380 px frei für die IG-Oberfläche)."""
import math
import random

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

from . import beat, reel, zustand
from .reel import H, W, font, rgb, text_ebene

BG, LINIE, GLOW_K = (8, 8, 10), (255, 255, 255), 1.0
CLAWD = (217, 119, 87)
SUB_Y, PROG_Y = 1250, 1460      # Oberkante Untertitel-Box, Linie des Fortschrittsbalkens
CLAWD_RAND = 90                 # Rand um den Sprite für den Glow


def hintergrund():
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    for x in range(0, W, 90):
        d.line([(x, 0), (x, H)], fill=(18, 18, 20), width=1)
    for y in range(0, H, 90):
        d.line([(0, y), (W, y)], fill=(18, 18, 20), width=1)
    r = random.Random(7)
    for _ in range(70):
        x, y, b = r.randrange(W), r.randrange(H), r.randrange(70, 190)
        d.ellipse([x, y, x + 3, y + 3], fill=(b, b, b))
    vig = Image.new("L", (W, H), 0)
    ImageDraw.Draw(vig).ellipse([-300, 100, W + 300, H - 100], fill=255)
    vig = vig.filter(ImageFilter.GaussianBlur(260))
    return Image.composite(img, Image.new("RGB", (W, H), (0, 0, 0)), vig.point(lambda p: 90 + p * 165 // 255))


def mit_glow(img, zeichne):
    """zeichne(ImageDraw) malt Linien auf schwarze Ebene; diese wird weich verbreitert und additiv addiert (nur im Ausschnitt)."""
    lay = Image.new("RGB", (W, H), (0, 0, 0))
    zeichne(ImageDraw.Draw(lay))
    bb = lay.getbbox()
    if not bb:
        return img
    m = 130
    box = (max(0, bb[0] - m), max(0, bb[1] - m), min(W, bb[2] + m), min(H, bb[3] + m))
    teil = lay.crop(box)
    out = img.crop(box)
    for rad, k in ((40, 0.8), (14, 0.9), (5, 0.9)):
        out = ImageChops.add(out, teil.filter(ImageFilter.GaussianBlur(rad)).point(lambda p, k=k: min(255, int(p * k * GLOW_K))))
    img.paste(ImageChops.add(out, teil), box[:2])
    return img


# ---- Linien-Grafiken (Mockup) ----
def laptop(dr, cx, cy, w, h, lw=9):
    x0, y0 = cx - w // 2, cy - h // 2
    dr.rounded_rectangle([x0, y0, x0 + w, y0 + h], 24, outline=LINIE, width=lw)
    dr.polygon([(x0 - 60, y0 + h + 30), (x0 + w + 60, y0 + h + 30), (x0 + w + 30, y0 + h + 4), (x0 - 30, y0 + h + 4)], outline=LINIE, width=lw)


def chip(dr, cx, cy, s, lw=8):
    dr.rounded_rectangle([cx - s, cy - s, cx + s, cy + s], 12, outline=LINIE, width=lw)
    dr.rectangle([cx - s // 2, cy - s // 2, cx + s // 2, cy + s // 2], outline=LINIE, width=lw - 2)
    for i in (-s // 2, 0, s // 2):
        dr.line([(cx + i, cy - s - 26), (cx + i, cy - s)], fill=LINIE, width=lw - 2)
        dr.line([(cx + i, cy + s), (cx + i, cy + s + 26)], fill=LINIE, width=lw - 2)
        dr.line([(cx - s - 26, cy + i), (cx - s, cy + i)], fill=LINIE, width=lw - 2)
        dr.line([(cx + s, cy + i), (cx + s + 26, cy + i)], fill=LINIE, width=lw - 2)


def funken(dr, cx, cy):
    for a in range(0, 360, 45):
        c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
        dr.line([(cx + 150 * c, cy + 150 * s), (cx + 190 * c, cy + 190 * s)], fill=LINIE, width=5)


def ringe(dr, cx, cy):
    for i, x in enumerate((cx - 300, cx, cx + 300)):
        dr.ellipse([x - 55, cy - 55, x + 55, cy + 55], outline=LINIE, width=8)
        if i < 2:
            dr.line([(x + 75, cy), (x + 225, cy)], fill=LINIE, width=6)


def lesezeichen(dr):
    dr.polygon([(420, 560), (660, 560), (660, 1000), (540, 910), (420, 1000)], outline=LINIE, width=10)
    dr.line([(480, 650), (600, 650)], fill=LINIE, width=6)
    dr.line([(480, 710), (580, 710)], fill=LINIE, width=6)


# ---- Clawd ----
def clawd_raster(pose):
    g = [list(r) for r in ["..bbbbbbbbb..", "..bbbbbbbbb..", "..bebbbbbeb..", "bbbebbbbbebbb", "bbbbbbbbbbbbb", "..bbbbbbbbb..", "..bbbbbbbbb.."]]
    if pose in ("point", "lupe", "jubel"):   # Arm hoch (jubel: beide, lupe: rechts)
        arme = {"point": (12,), "lupe": (12,), "jubel": (0, 12)}[pose]
        for c in arme:
            side = 1 if c == 0 else 11
            g[3][c] = g[3][side] = g[4][c] = g[4][side] = "."
            for r in (1, 2, 3, 4):
                g[r][c] = "b"
            g[4][side] = "b"
    beine = {"walk1": [(2, 2), (4, 2), (8, 1), (10, 1)], "walk2": [(2, 1), (4, 1), (8, 2), (10, 2)],
             "point": [(2, 2), (4, 2), (8, 2), (10, 2)], "sit": [(2, 1), (4, 1), (8, 1), (10, 1)]}
    beine["lupe"] = beine["jubel"] = beine["ratlos"] = beine["point"]
    out = g + [["."] * 13 for _ in range(2)]
    for c, h in beine[pose]:
        for k in range(h):
            out[7 + k][c] = "b"
    if pose == "lupe":      # Lupe über dem erhobenen Arm: Ring 4x4 (l), Glas (g), Griff (h)
        oben = [["."] * 13 for _ in range(4)]
        for r, row in enumerate(["..ll.", ".lggl", ".lggl", "..llh"]):
            for c, ch in enumerate(row):
                oben[r][8 + c] = ch
        out = oben + out
    elif pose == "jubel":   # Arme über den Kopf, Funken
        oben = [["."] * 13 for _ in range(2)]
        oben[0][3] = oben[0][9] = oben[1][4] = oben[1][8] = "y"
        out = oben + out
    elif pose == "ratlos":  # Fragezeichen über dem Kopf (q)
        frage = [".qqq.", "q...q", "...q.", "..q..", ".....", "..q.."]
        oben = [["."] * 13 for _ in range(7)]
        for r, row in enumerate(frage):
            for c, ch in enumerate(row):
                oben[r][4 + c] = ch
        out = oben + out
    return out


_FARBEN = {"b": CLAWD + (255,), "e": (10, 10, 12, 255), "l": (200, 230, 255, 255), "g": (120, 170, 210, 140),
           "h": (150, 96, 64, 255), "q": (240, 240, 244, 255), "y": (255, 214, 10, 255)}


_CLAWD = {}


def clawd_teile(pose, px, spiegeln):
    """(Sprite RGBA, Glow-Fleck RGB mit Rand CLAWD_RAND); je Pose einmal berechnet."""
    key = (pose, px, spiegeln)
    if key not in _CLAWD:
        ras = clawd_raster(pose)
        sp = Image.new("RGBA", (len(ras[0]), len(ras)), (0, 0, 0, 0))
        for r, row in enumerate(ras):
            for c, ch in enumerate(row):
                if ch != ".":
                    sp.putpixel((c, r), _FARBEN[ch])
        sp = sp.resize((sp.width * px, sp.height * px), Image.NEAREST)
        if spiegeln:
            sp = ImageOps.mirror(sp)
        lay = Image.new("RGB", (sp.width + 2 * CLAWD_RAND, sp.height + 2 * CLAWD_RAND), (0, 0, 0))
        lay.paste(sp.convert("RGB"), (CLAWD_RAND, CLAWD_RAND), sp)
        _CLAWD[key] = (sp, lay.filter(ImageFilter.GaussianBlur(28)).point(lambda p: int(p * 0.55)))
    return _CLAWD[key]


def zeichne_clawd(img, x, y, pose, px, spiegeln=False):
    sp, gl = clawd_teile(pose, px, spiegeln)
    box = (int(x) - CLAWD_RAND, int(y) - CLAWD_RAND, int(x) - CLAWD_RAND + gl.width, int(y) - CLAWD_RAND + gl.height)
    reg = ImageChops.add(img.crop(box).convert("RGB"), gl)
    reg.paste(sp.convert("RGB"), (CLAWD_RAND, CLAWD_RAND), sp)
    img.paste(reg, box[:2])


# ---- Untertitel ----
def untertitel_ebene(gruppe, aktiv, f, design=None):
    """Wörter in einer Zeile; aktives Wort weiße Box mit dunkler Schrift, übrige grau. Gleiche Signatur wie reel.untertitel_ebene."""
    acc = rgb(reel.design_voll(design)["akzent"])
    while True:
        gap, pad = 26, 22
        ws = [f.getlength(t) + 2 * pad for t in gruppe]
        gesamt = sum(ws) + gap * (len(ws) - 1)
        if gesamt <= W - 180 or f.size <= 40:
            break
        f = font("Inter", f.size - 6, 850)
    hoehe = int(f.size * 1.5)
    e = Image.new("RGBA", (W, hoehe + 120), (0, 0, 0, 0))
    gl = Image.new("RGBA", e.size, (0, 0, 0, 0))
    x, y = (W - gesamt) / 2, 60
    for i, (t, w) in enumerate(zip(gruppe, ws)):
        if i == aktiv:
            ImageDraw.Draw(gl).rounded_rectangle([x, y, x + w, y + hoehe], 26, fill=acc + (150,))
    e.alpha_composite(gl.filter(ImageFilter.GaussianBlur(22)))
    d = ImageDraw.Draw(e)
    for i, (t, w) in enumerate(zip(gruppe, ws)):
        if i == aktiv:
            d.rounded_rectangle([x, y, x + w, y + hoehe], 26, fill=(255, 255, 255))
        d.text((x + pad, y + hoehe / 2), t, font=f, fill=(0, 0, 0) if i == aktiv else (160, 160, 160), anchor="lm")
        x += w + gap
    return e


class GlowRenderer:
    """Wird vom reel.Renderer erzeugt (design.look == glow); frame(t) liefert RGBA wie reel.Renderer.frame."""

    def __init__(self, r):
        self.r = r
        self.acc = rgb(r.design["akzent"])
        self.bg = hintergrund().convert("RGBA")
        self.f_prog = font("Inter", 22, 800)
        self.f_prog2 = font("Inter", 22, 700)
        self.sub_f = font("Inter", 66, 850)
        self.basis = (None, None)    # (Szenen-Nr, Bild): nur die laufende Szene bleibt im Speicher
        self._bg_akt = None          # nur beim Bau der Loop-Ebenen: einfarbiger Ersatz für self.bg (sonst None = self.bg)
        for s in r.segs:             # Intro-Element: Zahlen aus dem Hook (Bild-Titel, sonst gesprochener Hook), nie erfunden
            if s["art"] == "intro":
                s["intro_z"] = zustand.intro_zahlen(s.get("bild")) or zustand.intro_zahlen(s.get("sprech"))
        self._wechsel_planen()
        self.prog = self._prog_statisch()

    # -- Bildwechsel --
    @staticmethod
    def _ui_ableiten(s):
        """Mockup-Fenster (Szenenfeld `ui`) für eine Szene ohne Bild-Beat, nur aus ihrem eigenen Text: code -> terminal, liste -> liste,
        sonst prompt mit den markierten Schlüsselwörtern (oder den ersten Wörtern) des Bildtextes."""
        if s.get("code"):
            return {"typ": "terminal", "titel": "Agent Console", "zeilen": [z[:30] for z in reel.umbrechen_text(s["code"], 30)[:3]] or ["ready"]}
        if s.get("liste"):
            return {"typ": "liste", "titel": "Agent Console", "zeilen": [reel.sauber(str(x))[:30] for x in s["liste"][:4]]}
        marks = [w for w, m in reel.tokens(s.get("bild", "")) if m]
        wort = (marks or reel.sauber(s.get("bild", "")).split()[:3] or ["go"])
        return {"typ": "prompt", "titel": "Agent Console", "zeilen": [" ".join(wort)[:28]]}

    def _wechsel_planen(self):
        """Jede zweite Inhaltsszene großflächig (Mockup-Fenster statt Titel-Layout), damit spätestens alle ~4 s ein sichtbarer Bildwechsel
        kommt: Szenen mit eigenem Beat (`zustand`/`ui`) zählen als groß; folgt auf eine große Szene wieder eine ohne Beat, bleibt sie Titel-Layout.
        Das Intro (Titel + Zähler) zählt als Titel-Layout."""
        gross = False
        for s in self.r.segs:
            if s["art"] != "inhalt":
                continue
            if beat.hat_beat(s):
                gross = True
            elif not gross:
                s["ui"], gross = self._ui_ableiten(s), True
            else:
                gross = False

    # -- statische Ebenen --
    def _titel(self, text, groessen):
        for g in groessen:
            e = text_ebene(text.upper(), font("Inter", g, 900), 900, (255, 255, 255), None, self.acc, zeilenhoehe=1.12)
            if e.height <= 2 * int(g * 1.12) + 40:
                break
        return e

    def _szene(self, s):
        img = (self.bg if self._bg_akt is None else self._bg_akt).copy().convert("RGB")
        art = s["art"]
        if art == "intro":
            e = self._titel(s["bild"], (84, 74, 66, 58))   # höchstens 2 Zeilen, ab Frame 0 lesbar
            self._text(img, e, 300)
            zustand.intro_panel(img, s.get("intro_z") or [], self.acc)   # bewegter Teil kommt je Frame (frame)
        elif art == "outro":
            mit_glow(img, lesezeichen)
            e = self._titel(s["bild"], (112, 92))
            self._text(img, e, 250)
            if s.get("handle"):
                ImageDraw.Draw(img).text((W / 2, 1130), s["handle"], font=font("Inter", 48, 700), fill=self.acc, anchor="mm")
        else:
            e = self._titel(s["bild"], (76, 66, 58))   # weniger Text je Szene (Ziel Textfläche <= 6 %)
            self._text(img, e, 170)
            kind = s["nr"] % 3
            mit_glow(img, lambda dr: (chip(dr, 540, 640, 50, lw=7) if kind == 1 else
                                      laptop(dr, 540, 630, 200, 120, lw=7) if kind == 2 else ringe(dr, 540, 640)))
            d = ImageDraw.Draw(img)
            if s.get("liste"):
                y = 790
                fn, ft = font("Inter", 54, 900), font("Inter", 44, 700)
                for i, t in enumerate(s["liste"][:6]):
                    zl = reel.umbrechen([(w, False) for w in reel.sauber(t).split()], ft, 640)
                    d.text((90, y), str(i + 1), font=fn, fill=self.acc)
                    for k, z in enumerate(zl[:2]):
                        d.text((160, y + 6 + k * 52), " ".join(w[0] for w in z), font=ft, fill=(235, 235, 235))
                    y += 70 + 52 * (min(len(zl), 2) - 1)
            elif s.get("code"):
                f = font("JetBrainsMono", 36, 600)
                zl = reel.umbrechen_text(s["code"], int(640 // f.getlength("M")))[:6]
                h = 40 + 52 * len(zl)
                d.rounded_rectangle([90, 790, 790, 790 + h], 22, outline=self.acc, width=4, fill=(14, 14, 16))
                for k, t in enumerate(zl):
                    d.text((120, 812 + 52 * k), t, font=f, fill=(235, 235, 235))
            else:
                n = str(s["nr"])
                d.text((W / 2, 930), n, font=font("Inter", 150, 900), fill=self.acc, anchor="mm")
        return img.convert("RGBA")

    def _szene_beat(self, s):
        """Basis einer Bild-Beat-Szene: nur Hintergrund + kleine Etiketten-Pille mit dem Bildtext oben."""
        img = (self.bg if self._bg_akt is None else self._bg_akt).copy()
        e = beat.chip_ebene(s.get("bild", ""), self.r.design, 40)
        img.alpha_composite(e, (int((W - e.width) / 2), 220))
        return img

    @staticmethod
    def _text(img, e, y):
        img.paste(e, (int((W - e.width) / 2), y), e)

    def _prog_statisch(self):
        """Linie, Flaggen (Hook + Szenen) und Beschriftung; Füllung und Punkt kommen je Frame."""
        e = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(e)
        x0, x1, y = 90, W - 90, PROG_Y
        d.line([(x0, y), (x1, y)], fill=(70, 70, 74), width=4)
        ende = [-999.0, -999.0]   # rechte Kante der letzten Flagge je Zeile: Flaggen (bis 14 Szenen) wechseln bei Berührung in die obere Zeile
        for s in self.r.segs:
            if s["art"] == "outro":
                continue
            t = "HOOK" if s["art"] == "intro" else str(s["nr"])
            fx = x0 + (x1 - x0) * min(0.97, s["start"] / self.r.gesamt)
            tw = d.textlength(t, font=self.f_prog)
            zeile = 0 if fx >= ende[0] + 6 else 1
            ende[zeile] = fx + tw + 16
            dy = 44 * zeile
            d.line([(fx, y - 44 - dy), (fx, y)], fill=(255, 255, 255), width=3)
            d.rectangle([fx, y - 44 - dy, fx + tw + 16, y - 16 - dy], fill=(8, 8, 10), outline=(255, 255, 255), width=2)
            d.text((fx + 8, y - 42 - dy), t, font=self.f_prog, fill=(255, 255, 255))
        h = self.r.segs[0].get("handle")
        if h:
            d.text((x1, y + 26), h, font=self.f_prog2, fill=(200, 200, 200), anchor="ra")
        return e

    # -- bewegter 3D-Hintergrund (Loop) --
    def _loop(self):
        return getattr(self.r, "hg3d", None)

    def _basis_bauen(self, s, mit_beat):
        """Statische Szenenebene. Ohne Loop wie bisher (Bild mit festem Grund). Mit Loop: die Szene zweimal auf Schwarz und auf Weiß
        gezeichnet; daraus je Pixel und Kanal Deckkraft (a = 1 - (Weiß - Schwarz) / 255) und vormultiplizierte Farbe. Je Frame gilt dann
        Ergebnis = Schwarz-Fassung + Loop * (Weiß - Schwarz) / 255: Text und Figuren decken, Glow-Lichter legen sich additiv auf den Loop."""
        bauer = self._szene_beat if mit_beat else self._szene
        if self._loop() is None:
            return bauer(s)
        bilder = []
        try:
            for farbe in ((0, 0, 0, 255), (255, 255, 255, 255)):
                self._bg_akt = Image.new("RGBA", (W, H), farbe)
                bilder.append(bauer(s).convert("RGB"))
        finally:
            self._bg_akt = None
        sb, sw = bilder
        return (sb, ImageChops.subtract(sw, sb), [None, None])   # Schwarz-Fassung, Deckung (Weiß - Schwarz), Zwischenspeicher (Loop-Nr., Ergebnis)

    def _basis_bild(self, basis, t):
        """Neues RGBA-Bild der Basis; mit Loop-Ebenen (Tupel) wird das Loop-Bild zur Zeit t darunter gerechnet."""
        if not isinstance(basis, tuple):
            return basis.copy()
        sb, d, speicher = basis
        loop = self._loop()
        i = loop.index(t)
        if speicher[0] != i:   # der Loop läuft mit weniger Bildern/s als das Reel: Ergebnis je Loop-Bild und Szene nur einmal rechnen
            roh = loop.frame_rgb(t)
            speicher[:] = [i, ImageChops.add(sb, ImageChops.multiply(roh, d)).convert("RGBA")]
        return speicher[1].copy()

    # -- je Frame --
    def frame(self, t):
        r = self.r
        s = r.seg_bei(t)
        i = r.segs.index(s)
        lt = max(0.0, t - s["start"])
        schluessel = (i, bool(s.get("beat_fehler")), self._loop() is not None)
        if self.basis[0] != schluessel:
            self.basis = (schluessel, self._basis_bauen(s, beat.hat_beat(s)))
        try:
            img = self._basis_bild(self.basis[1], t)
        except Exception as e:   # Loop ausgefallen: ab jetzt normaler Hintergrund, Reel läuft weiter
            r.hg3d_aus(e)
            schluessel = (i, bool(s.get("beat_fehler")), False)
            self.basis = (schluessel, self._basis_bauen(s, beat.hat_beat(s)))
            img = self._basis_bild(self.basis[1], t)
        if beat.hat_beat(s) and not beat.zeichne(img, s, lt, t, self):   # Fehler: Basis neu mit der heutigen Szene
            schluessel = (i, True, self._loop() is not None)
            self.basis = (schluessel, self._basis_bauen(s, False))
            img = self._basis_bild(self.basis[1], t)
        if s["art"] == "intro":     # Bewegung ab Frame 0 (Zähler / Kontrast-Balken)
            zustand.intro_zeichne(img, s.get("intro_z") or [], lt, self.acc)
        img.alpha_composite(self.prog)
        d = ImageDraw.Draw(img)
        frac = max(0.0, min(1.0, t / r.gesamt))
        x0, x1 = 90, W - 90
        cx = x0 + (x1 - x0) * frac
        d.line([(x0, PROG_Y), (cx, PROG_Y)], fill=(255, 255, 255), width=5)
        d.ellipse([cx - 11, PROG_Y - 11, cx + 11, PROG_Y + 11], fill=(8, 8, 10), outline=(255, 255, 255), width=4)
        self._clawd(img, s, t)
        wahl = r._sub_wahl(t) if s["art"] in ("intro", "inhalt") else None
        if wahl:
            g, aktiv = wahl
            zeile = getattr(r, "untertitel", "gruppe") == "zeile"
            key = ("glow-sub", zeile, tuple(w[0] for w in g), aktiv) + (tuple(w[3] for w in g) if zeile else ())
            if key not in r._cache:
                r._cache[key] = (reel.untertitel_zeile([(w[0], w[3]) for w in g], aktiv, self.sub_f, r.design) if zeile
                                 else untertitel_ebene([w[0] for w in g], aktiv, self.sub_f, r.design))
            img.alpha_composite(r._cache[key], (0, SUB_Y - 60))
        return img

    def _clawd(self, img, s, t):
        lt = max(0.0, t - s["start"])
        if s["art"] == "intro":     # läuft hin und her, Beinwechsel alle 0.18 s, wippt im Schritt
            px, br = 16, 13 * 16
            weg = W - 2 * 90 - br
            p = (lt * 150) % (2 * weg)
            rechts = p < weg
            x = 90 + (p if rechts else 2 * weg - p)
            schritt = int(lt / 0.18)
            zeichne_clawd(img, x, 1040 - 4 * (schritt % 2), "walk1" if schritt % 2 == 0 else "walk2", px, spiegeln=not rechts)
        elif s["art"] == "inhalt" and self._clawd_ui(img, s, lt):
            pass
        elif s["art"] == "inhalt":  # zeigt auf den Text (Arm links, zum Text hin), wippt langsam
            zeichne_clawd(img, W - 90 - 13 * 12, 1060 + 6 * math.sin(lt * 4), "point", 12, spiegeln=True)
        else:                       # sitzt am Lesezeichen
            zeichne_clawd(img, 700, 860 + 3 * math.sin(lt * 3), "sit", 16)

    def _clawd_ui(self, img, s, lt):
        """Szene mit `ui`: Pose nach Typ und Zustand, unten rechts neben dem Fenster, über der Untertitel-Zone. True wenn gezeichnet."""
        if not s.get("ui") or s.get("zustand") or s.get("beat_fehler"):
            return False
        try:
            from . import mockup
            pose = mockup.pose(s, lt)
        except Exception:
            return False
        if not pose:
            return False
        px = 11
        ras = clawd_raster(pose)
        x = 990 - len(ras[0]) * px
        y = 1186 - len(ras) * px + 5 * math.sin(lt * 4)
        zeichne_clawd(img, x, y, pose, px, spiegeln=pose in ("point", "lupe"))
        return True
