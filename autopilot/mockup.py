"""UI-Mockup-Beats (Szenenfeld `ui`): gezeichnete, generische App-Fenster (prompt, liste, dialog, tacho, terminal, karte, split,
handy) mit Status-Chip oben links. Keine Marken, Logos oder Screenshots. Statische Teile je (Szene, Phase vor/nach Trigger)
in renderer._cache; je Frame nur bewegte Teile. Andockpunkt: beat.zeichne -> zeichne(img, s, lt, t, renderer) -> bool."""
import logging
import math
import re

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from . import reel
from .beat import ease_out, tween

log = logging.getLogger(__name__)

TYPEN = ["prompt", "liste", "dialog", "tacho", "terminal", "karte", "split", "handy"]
BADGES = ["high", "med", "ok"]
SPERRLISTE = ("claude", "anthropic", "openai", "chatgpt", "google", "apple", "microsoft", "github")
TITEL_GENERISCH = "Agent Console"
SCHEMA = {"ui": {
    "type": "object",
    "description": "optional generic UI mockup shown instead of plain text (no brand names, no logos)",
    "properties": {
        "typ": {"type": "string", "enum": TYPEN},
        "status": {"type": "string", "description": "status chip text, max 2 words, e.g. SLOW, FOUND 3, FIXED"},
        "titel": {"type": "string", "description": "generic window title, max 3 words, no brand name"},
        "zeilen": {"type": "array", "maxItems": 4, "items": {"type": "string", "maxLength": 32},
                   "description": "prompt: typed text; liste: findings; dialog: [question, subline]; terminal: command/output; "
                                  "tacho: [label, value]; karte: [rank, name, metric]; split: [before label, after label, "
                                  "optional before number, after number]; handy: [notification title, text, optional time]"},
        "badges": {"type": "array", "maxItems": 4, "items": {"type": "string", "enum": BADGES}, "description": "only for liste"},
        "trigger": {"type": "string", "description": "one word from the narration where the state switches"},
        "kapitel": {"type": "string", "description": "optional chapter sign, max 3 words, one *accent* word"},
    },
    "required": ["typ", "zeilen"]}}

# ---- Layout ----
WX0, WY0, WX1, WY1 = 90, 470, 990, 1060
KOPF = 84
REG = (0, 205, reel.W, 1200)      # Ausschnitt, den der Beat verändert
CHIP_X, CHIP_Y = 90, 330
FADE = 0.3
PROBLEM = {"slow", "slower", "broken", "error", "errors", "fail", "failed", "bug", "bugs", "stuck", "down", "risk", "unsafe", "leak",
           "waste", "wasted", "costly", "lag", "laggy", "crash", "stale", "bloated", "full", "expensive", "bad", "wrong"}
GUT = {"fixed", "done", "ok", "fast", "faster", "secured", "secure", "safe", "ready", "saved", "solved", "clean", "passed", "works"}
_ZW = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve".split())}
_ZW.update({"twenty": 20, "thirty": 30, "fifty": 50, "hundred": 100})
_ZAHL = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?")


# ---------- Validierung ----------
def _norm(w):
    return re.sub(r"[^a-z0-9]", "", str(w).lower())


def _zahlen(text):
    text = str(text).lower()
    out = {m.group().replace(",", "") for m in _ZAHL.finditer(text)}
    out |= {str(_ZW[w]) for w in re.findall(r"[a-z]+", text) if w in _ZW}
    return out


def _txt(x, maxlen, maxwoerter=None):
    if not isinstance(x, str):
        return None
    x = " ".join(x.split())
    if not x or len(x) > maxlen or (maxwoerter and len(x.split()) > maxwoerter):
        return None
    return x


def _nein(grund):
    log.info("ui verworfen: %s", grund)
    return None


def _ui_pruefen(ui, erlaubt, trigger_woerter):
    """Gibt das bereinigte ui-Dict zurück oder None (Grund per log.info)."""
    if not isinstance(ui, dict) or ui.get("typ") not in TYPEN:
        return _nein('typ ungueltig')
    typ = ui["typ"]
    z = ui.get("zeilen")
    if not isinstance(z, list) or not 1 <= len(z) <= 4:
        return _nein('zeilen ungueltig')
    zeilen = [_txt(x, 32) for x in z]
    if any(x is None for x in zeilen):
        return _nein('zeile ungueltig')
    mind = {"tacho": 2, "karte": 3, "split": 2, "handy": 2}.get(typ, 1)
    if len(zeilen) < mind:
        return _nein('zu wenig zeilen')
    out = {"typ": typ, "zeilen": zeilen}
    if ui.get("status") is not None:
        st = _txt(ui["status"], 14, 2)
        if st is None:
            return _nein('status ungueltig')
        out["status"] = st
    titel = _txt(ui.get("titel"), 28, 3) if ui.get("titel") is not None else TITEL_GENERISCH
    if titel is None:
        return _nein('titel ungueltig')
    if any(b in titel.lower() for b in SPERRLISTE):
        titel = TITEL_GENERISCH
    out["titel"] = titel
    if ui.get("kapitel") is not None:
        k = _txt(ui["kapitel"], 30, 3)
        if k is not None and k.count("*") in (0, 2):
            if any(b in k.lower() for b in SPERRLISTE):
                return _nein('kapitel markenname')
            out["kapitel"] = k
    if typ == "liste" and isinstance(ui.get("badges"), list) and len(ui["badges"]) <= 4 and all(b in BADGES for b in ui["badges"]):
        out["badges"] = list(ui["badges"])
    tr = _norm(ui.get("trigger")) if isinstance(ui.get("trigger"), str) else ""
    if tr and tr in trigger_woerter:
        out["trigger"] = tr
    sichtbar = [out.get("status", ""), out["titel"] if titel != TITEL_GENERISCH else "", out.get("kapitel", "")]
    sichtbar += zeilen[1:] if typ == "karte" else zeilen
    for t in sichtbar:   # H8: keine erfundenen Zahlen
        if not _zahlen(t) <= erlaubt:
            return _nein('zahl nicht im Text')
    return out


def pruefe(dreh, thema=None):
    """Validiert je Szene `ui`; Ungültiges wird entfernt (nie eine Exception). Gibt `dreh` zurück."""
    try:
        szenen = [s for s in (dreh.get("szenen") or []) if isinstance(s, dict)]
        quellen = [dreh.get("hook"), dreh.get("titel_hook")] + [s.get(k) for s in szenen for k in ("sprechertext", "bildtext")]
        if isinstance(thema, dict):
            quellen += [thema.get("fakten"), thema.get("thema")]
        erlaubt = set()
        for q in quellen:
            erlaubt |= _zahlen(q or "") if isinstance(q, str) else set()
        for s in szenen:
            if "ui" not in s:
                continue
            woerter = {_norm(w) for w in str(s.get("sprechertext") or "").split()} - {""}
            try:
                ui = _ui_pruefen(s["ui"], erlaubt, woerter)
            except Exception:
                log.info("ui verworfen: Fehler bei Pruefung")
                ui = None
            if ui is None:
                s.pop("ui", None)
            else:
                s["ui"] = ui
    except Exception:
        pass
    return dreh


# ---------- Zustand ----------
def farbklasse(text):
    w = {_norm(x) for x in str(text or "").split()}
    return "gruen" if w & GUT else "rot" if w & PROBLEM else "akzent"


def _trigger_t(s):
    ui = s.get("ui") or {}
    tr = _norm(ui.get("trigger") or "")
    if not tr:
        return None
    for w in s.get("woerter") or []:
        if _norm(w[0]) == tr:
            return max(0.45, w[1] - s["start"])
    return None


def _vorige(r, s):
    segs = getattr(r, "segs", [])
    for i, x in enumerate(segs):
        if x is s and i > 0:
            v = segs[i - 1]
            return v if v.get("art") == "inhalt" and isinstance(v.get("ui"), dict) else None
    return None


def _chip_text(r, s, nach):
    ui = s["ui"]
    own = ui.get("status")
    if nach or _trigger_t(s) is None:
        return own
    v = _vorige(r, s)
    return (v["ui"].get("status") if v else None) or own


def pose(s, lt):
    """Clawd-Pose für eine Szene mit ui (None ohne ui): ratlos/lupe vor, jubel nach dem Trigger bei dialog oder gutem Status."""
    ui = s.get("ui")
    if not isinstance(ui, dict):
        return None
    ts = _trigger_t(s)
    nach = ts is not None and lt >= ts
    if nach and (ui.get("typ") == "dialog" or farbklasse(ui.get("status")) == "gruen"):
        return "jubel"
    if not nach:
        if ui.get("typ") in ("prompt", "terminal"):
            return "ratlos"
        if ui.get("typ") in ("liste", "tacho"):
            return "lupe"
    return "point"


# ---------- Zeichenhelfer ----------
def _f(size, w=700):
    return reel.font("Inter", int(size), w)


def _mono(size):
    return reel.font("JetBrainsMono", int(size), 500)


def _fit(text, maxw, size, w=700, mono=False, minimum=20):
    f = _mono(size) if mono else _f(size, w)
    while f.getlength(text) > maxw and size > minimum:
        size -= 2
        f = _mono(size) if mono else _f(size, w)
    return f


def _wrap(text, f, maxw):
    zl, akt = [], ""
    for w in text.split():
        probe = (akt + " " + w).strip()
        if f.getlength(probe) <= maxw or not akt:
            akt = probe
        else:
            zl.append(akt)
            akt = w
    return zl + ([akt] if akt else [])


def _halo(size, fn, col, rad, k):
    m = Image.new("L", size, 0)
    fn(ImageDraw.Draw(m))
    out = Image.new("RGBA", size, tuple(col[:3]) + (0,))
    out.putalpha(m.filter(ImageFilter.GaussianBlur(rad)).point(lambda p: min(255, int(p * k))))
    return out


def _marker(text):
    """'Text mit *Akzent*' -> [(teil, akzent?)]"""
    return [(t, i % 2 == 1) for i, t in enumerate(text.split("*")) if t]


def _zahl_teile(text):
    m = _ZAHL.search(text)
    if not m:
        return None
    roh = m.group()
    dez = len(roh.split(".")[1]) if "." in roh else 0
    return float(roh.replace(",", "")), dez, "," in roh, text[:m.start()], text[m.end():]


def _zahl_fmt(teile, v):
    _, dez, komma, pre, suf = teile
    return f"{pre}{v:,.{dez}f}" .replace(",", "," if komma else "") + suf if komma else f"{pre}{v:.{dez}f}{suf}"


class _Pal:
    def __init__(self, r):
        d = r.design
        self.glow = d["look"] == "glow" and getattr(r, "glow", None) is not None
        self.acc = reel.rgb(d["akzent"])
        lum = 0.299 * self.acc[0] + 0.587 * self.acc[1] + 0.114 * self.acc[2]
        self.auf_acc = (20, 12, 6) if lum > 150 else (255, 255, 255)
        if self.glow:
            self.ink, self.dim = (240, 240, 244), (150, 150, 158)
            self.win, self.feld, self.zeile, self.nein, self.kopflinie = (20, 20, 24), (11, 11, 14), (28, 28, 34), (50, 50, 58), (40, 40, 46)
            self.rot, self.gruen, self.dialog, self.dialograhmen = (255, 82, 82), (74, 222, 128), (32, 32, 38), (70, 70, 80)
            self.chipfill = (14, 14, 18)
        else:
            self.ink, self.dim = reel.rgb(d["ink"]), reel.rgb(d["grau"])
            self.win, self.feld, self.zeile, self.nein = (255, 255, 255, 240), (240, 243, 250), (240, 243, 250), (226, 229, 237)
            self.kopflinie = (0, 0, 0, 24)
            self.rot, self.gruen, self.dialog, self.dialograhmen = (224, 52, 52), (30, 158, 80), (255, 255, 255), (214, 218, 228)
            self.chipfill = (255, 255, 255, 236)

    def farbe(self, klasse):
        return {"rot": self.rot, "gruen": self.gruen}.get(klasse, self.acc)


def _chip_geom(text):
    f = _f(46, 850)
    return CHIP_X, CHIP_Y, int(f.getlength(text.upper())) + 100, 76, f


def _chip_zeichnen(cv, d, P, text, col):
    x, y, w, h, f = _chip_geom(text)
    box = [x, y, x + w, y + h]
    if P.glow:
        from .glow import mit_glow
        mit_glow(cv, lambda dr: dr.rounded_rectangle(box, h // 2, outline=col, width=4))
        d = ImageDraw.Draw(cv)
    d.rounded_rectangle(box, h // 2, fill=P.chipfill, outline=col, width=3)
    d.ellipse([x + 28, y + h // 2 - 12, x + 52, y + h // 2 + 12], fill=col)
    d.text((x + 72, y + h // 2 + 1), text.upper(), font=f, fill=col, anchor="lm")
    return d


def _text_marker(d, xy, text, f, normal, akzent, anchor="l"):
    teile = _marker(text)
    gesamt = sum(f.getlength(t) for t, _ in teile)
    x, y = xy
    if anchor == "r":
        x -= gesamt
    elif anchor == "m":
        x -= gesamt / 2
    for t, a in teile:
        d.text((x, y), t, font=f, fill=akzent if a else normal, anchor="lm")
        x += f.getlength(t)


# ---------- Statische Ebene ----------
def _fenster(cv, d, P, titel, kapitel):
    box = [WX0, WY0, WX1, WY1]
    if P.glow:
        from .glow import mit_glow
        mit_glow(cv, lambda dr: dr.rounded_rectangle(box, 36, outline=P.acc, width=4))
        d = ImageDraw.Draw(cv)
        d.rounded_rectangle(box, 36, fill=P.win, outline=P.acc, width=3)
    else:
        sb = (WX0 - 80, WY0 - 60, WX1 + 80, WY1 + 110)
        sh = Image.new("RGBA", (sb[2] - sb[0], sb[3] - sb[1]), (0, 0, 0, 0))
        ImageDraw.Draw(sh).rounded_rectangle([80, 60 + 24, 80 + WX1 - WX0, 60 + 24 + WY1 - WY0], 36, fill=(40, 60, 120, 80))
        cv.alpha_composite(sh.filter(ImageFilter.GaussianBlur(28)), sb[:2])
        d = ImageDraw.Draw(cv)
        d.rounded_rectangle(box, 36, fill=P.win, outline=(255, 255, 255, 255), width=2)
    for i, c in enumerate(((255, 95, 86), (255, 189, 46), (39, 201, 63))):
        d.ellipse([WX0 + 36 + i * 40, WY0 + 32, WX0 + 56 + i * 40, WY0 + 52], fill=c)
    d.line([(WX0 + 3, WY0 + KOPF), (WX1 - 3, WY0 + KOPF)], fill=P.kopflinie, width=2)
    f = _f(26, 600)
    if kapitel:
        d.text((WX0 + 170, WY0 + 42), titel, font=f, fill=P.dim, anchor="lm")
        _text_marker(d, (WX1 - 60, WY0 + 42), kapitel.upper(), _f(24, 800), P.dim, P.acc, "r")
    else:
        d.text(((WX0 + WX1) // 2, WY0 + 42), titel, font=f, fill=P.dim, anchor="mm")
    return d


def _pille(P, r, s):
    """Hell: Etiketten-Pille mit s['bild'] bei y=220 (glow zeichnet sie schon in der Basis)."""
    from .beat import chip_ebene
    return chip_ebene(s.get("bild", ""), r.design, 40)


def _statisch(r, s, img, nach):
    """Region REG als RGBA: Fenster, Chip und feste Inhalte (je Szene und Phase gecacht)."""
    P, ui = _Pal(r), s["ui"]
    typ = ui["typ"]
    cv = img.convert("RGB") if P.glow else Image.new("RGBA", (reel.W, reel.H), (0, 0, 0, 0))
    d = ImageDraw.Draw(cv)
    if typ != "handy":
        d = _fenster(cv, d, P, ui["titel"], ui.get("kapitel"))
    else:
        d = _handy_statisch(cv, d, P, ui)
    chip = _chip_text(r, s, nach)
    if chip:
        d = _chip_zeichnen(cv, d, P, chip, P.farbe(farbklasse(chip)))
    if typ != "handy":   # Status-Punkt im Fensterkopf
        col = P.farbe(farbklasse(ui.get("status"))) if nach else P.dim
        if not ui.get("kapitel"):
            d.ellipse([WX1 - 50, WY0 + 33, WX1 - 32, WY0 + 51], fill=col)
    stat = _STATISCH.get(typ)
    if stat:
        if P.glow:
            cv = stat(cv, d, P, ui, nach) or cv
        else:
            stat(cv, d, P, ui, nach)
    if not P.glow:
        pl = _pille(P, r, s)
        cv.alpha_composite(pl, (int((reel.W - pl.width) / 2), 220))
    return cv.crop(REG).convert("RGBA")


def _s_prompt(cv, d, P, ui, nach):
    box = [WX0 + 40, WY0 + 110, WX1 - 40, WY0 + 320]
    if P.glow:
        from .glow import mit_glow
        mit_glow(cv, lambda dr: dr.rounded_rectangle(box, 24, outline=P.acc, width=3))
        mit_glow(cv, lambda dr: dr.rounded_rectangle(_BTN, 28, fill=P.acc))
        d = ImageDraw.Draw(cv)
    d.rounded_rectangle(box, 24, fill=P.feld, outline=P.acc, width=3)
    for i, t in enumerate(ui["zeilen"][1:3]):
        d.text((box[0] + 36, box[3] + 40 + i * 44), t, font=_mono(28), fill=P.dim, anchor="lm")
    return cv


_BTN = [WX1 - 270, WY0 + 400, WX1 - 40, WY0 + 490]


def _s_terminal(cv, d, P, ui, nach):
    d.rounded_rectangle([WX0 + 40, WY0 + 110, WX1 - 40, WY1 - 50], 24, fill=P.feld, outline=P.kopflinie[:3] if P.glow else (214, 218, 228), width=2)


def _s_dialog(cv, d, P, ui, nach):
    for i in range(3):
        d.rounded_rectangle([WX0 + 40, WY0 + 120 + i * 62, WX1 - 40, WY0 + 164 + i * 62], 14, fill=P.zeile)
    if P.glow:
        ov = Image.new("RGB", cv.size, (0, 0, 0))
        m = Image.new("L", cv.size, 0)
        ImageDraw.Draw(m).rounded_rectangle([WX0, WY0, WX1, WY1], 36, fill=140)
        cv.paste(ov, (0, 0), m)
    else:
        m = Image.new("L", cv.size, 0)
        ImageDraw.Draw(m).rounded_rectangle([WX0, WY0, WX1, WY1], 36, fill=110)
        cv.paste(Image.new("RGBA", cv.size, (200, 208, 224, 255)), (0, 0), m)


_DIAL = (540, WY0 + 410)   # Mittelpunkt des Zeigers
_DIAL_R = 240


def _s_tacho(cv, d, P, ui, nach):
    cx, cy, R = _DIAL[0], _DIAL[1], _DIAL_R
    box = [cx - R, cy - R, cx + R, cy + R]
    if P.glow:
        from .glow import mit_glow
        mit_glow(cv, lambda dr: dr.arc(box, 180, 360, fill=P.acc, width=18))
        d = ImageDraw.Draw(cv)
    d.arc(box, 180, 360, fill=P.acc, width=18)
    for i in range(11):
        a = math.radians(180 + 18 * i)
        d.line([(cx + (R - 36) * math.cos(a), cy + (R - 36) * math.sin(a)), (cx + (R - 62) * math.cos(a), cy + (R - 62) * math.sin(a))],
               fill=P.dim, width=4)
    d.text((cx, WY0 + 118), ui["zeilen"][0], font=_fit(ui["zeilen"][0], 700, 40, 700), fill=P.dim, anchor="mm")
    return cv


def _s_karte(cv, d, P, ui, nach):
    return None


def _handy_statisch(cv, d, P, ui):
    x0, y0, x1, y1 = 395, 560, 685, 1050
    if P.glow:
        from .glow import mit_glow
        mit_glow(cv, lambda dr: dr.rounded_rectangle([x0, y0, x1, y1], 44, outline=P.acc, width=4))
        d = ImageDraw.Draw(cv)
        d.rounded_rectangle([x0, y0, x1, y1], 44, fill=(26, 26, 32), outline=P.acc, width=3)
        scr = (14, 14, 20)
    else:
        sh = Image.new("RGBA", (460, 640), (0, 0, 0, 0))
        ImageDraw.Draw(sh).rounded_rectangle([85, 70, 375, 560], 44, fill=(40, 60, 120, 90))
        cv.alpha_composite(sh.filter(ImageFilter.GaussianBlur(24)), (x0 - 85, y0 - 70 + 20))
        d = ImageDraw.Draw(cv)
        d.rounded_rectangle([x0, y0, x1, y1], 44, fill=(40, 42, 50), outline=(255, 255, 255), width=2)
        scr = (232, 238, 250)
    d.rounded_rectangle(_SCREEN, 34, fill=scr)
    d.rounded_rectangle([510, y0 + 22, 570, y0 + 38], 8, fill=(8, 8, 10))
    rk = (34, 34, 42) if P.glow else (214, 222, 240)
    for i in range(6):
        cx, cy = 450 + (i % 2) * 110, 750 + (i // 2) * 95
        d.rounded_rectangle([cx, cy, cx + 70, cy + 70], 18, fill=rk)
    kap = ui.get("kapitel")
    if kap:
        _text_marker(d, (540, 505), kap.upper(), _f(30, 800), P.dim, P.acc, "m")
    return d


_SCREEN = [407, 572, 673, 1038]


_STATISCH = {"prompt": _s_prompt, "terminal": _s_terminal, "dialog": _s_dialog, "tacho": _s_tacho, "karte": _s_karte}


# ---------- Sprites (gecacht) ----------
def _sprite(r, key, fn):
    c = r._cache
    if key not in c:
        c[key] = fn()
    return c[key]


def _badge_sprite(P, text, col):
    f = _f(24, 800)
    w, h = int(f.getlength(text)) + 36, 44
    e = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(e)
    fill = tuple(c // 5 for c in col) + (255,) if P.glow else tuple(int(c * 0.14 + 255 * 0.86) for c in col) + (255,)
    d.rounded_rectangle([0, 0, w - 1, h - 1], h // 2, fill=fill, outline=col + (255,), width=2)
    d.text((w / 2, h / 2 + 1), text, font=f, fill=col, anchor="mm")
    return e


def _dialog_sprite(P, ui, gedrueckt):
    m = 70
    bw, bh = 700, 380
    e = Image.new("RGBA", (bw + 2 * m, bh + 2 * m), (0, 0, 0, 0))
    box = [m, m, m + bw, m + bh]
    if P.glow:
        e.alpha_composite(_halo(e.size, lambda dr: dr.rounded_rectangle(box, 32, outline=255, width=4), P.acc, 18, 1.0))
    else:
        e.alpha_composite(_halo(e.size, lambda dr: dr.rounded_rectangle([m, m + 20, m + bw, m + bh + 20], 32, fill=255), (40, 60, 120), 22, 0.45))
    d = ImageDraw.Draw(e)
    d.rounded_rectangle(box, 32, fill=P.dialog + (255,), outline=(P.acc if gedrueckt else P.dialograhmen) + (255,), width=4 if gedrueckt else 2)
    z = ui["zeilen"]
    mx = m + bw // 2
    d.text((mx, m + 90), z[0], font=_fit(z[0], bw - 80, 54, 850), fill=P.ink, anchor="mm")
    if len(z) > 1:
        d.text((mx, m + 158), z[1], font=_fit(z[1], bw - 80, 28, 500), fill=P.dim, anchor="mm")
    by = m + 220
    d.rounded_rectangle([m + 40, by, mx - 12, by + 90], 28, fill=P.nein)
    d.text(((m + 40 + mx - 12) // 2, by + 46), "No", font=_f(40, 700), fill=P.dim, anchor="mm")
    yb = [mx + 12, by, m + bw - 40, by + 90]
    if gedrueckt:
        e.alpha_composite(_halo(e.size, lambda dr: dr.rounded_rectangle(yb, 28, fill=255), P.acc, 14, 1.0))
        d = ImageDraw.Draw(e)
    d.rounded_rectangle(yb, 28, fill=P.acc, outline=(255, 255, 255) if gedrueckt else P.acc, width=4)
    d.text(((yb[0] + yb[2]) // 2, by + 46), "Yes", font=_f(40, 850), fill=P.auf_acc, anchor="mm")
    return e


def _karte_sprite(P, ui):
    m = 70
    bw, bh = 780, 330
    e = Image.new("RGBA", (bw + 2 * m, bh + 2 * m), (0, 0, 0, 0))
    box = [m, m, m + bw, m + bh]
    if P.glow:
        e.alpha_composite(_halo(e.size, lambda dr: dr.rounded_rectangle(box, 32, outline=255, width=4), P.acc, 18, 1.0))
    else:
        e.alpha_composite(_halo(e.size, lambda dr: dr.rounded_rectangle([m, m + 20, m + bw, m + bh + 20], 32, fill=255), (40, 60, 120), 22, 0.45))
    d = ImageDraw.Draw(e)
    d.rounded_rectangle(box, 32, fill=P.dialog + (255,), outline=P.acc + (255,), width=3)
    nr, name = ui["zeilen"][0], ui["zeilen"][1]
    lab = "NR. " + nr.lstrip("#").strip() if re.fullmatch(r"#?\d+", nr) else nr.upper()
    f = _f(30, 850)
    pw = int(f.getlength(lab)) + 48
    d.rounded_rectangle([m + 40, m + 36, m + 40 + pw, m + 90], 27, fill=P.acc)
    d.text((m + 40 + pw / 2, m + 64), lab, font=f, fill=P.auf_acc, anchor="mm")
    d.text((m + 40, m + 150), name, font=_fit(name, bw - 80, 64, 850), fill=P.ink, anchor="lm")
    return e


def _panel_sprite(P, tag, label, zahl, vorher, w, h):
    """Eine Hälfte des Splits; Inhalt zentriert in einer halben Breite (links: x in [0, w/2], rechts: [w/2, w])."""
    e = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    fill = ((38, 38, 44) if P.glow else (214, 218, 228)) if vorher else (P.acc if not P.glow else (28, 22, 18))
    m = Image.new("L", (w, h), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, w - 1, h - 1], 26, fill=255)
    e.paste(Image.new("RGBA", (w, h), fill + (255,)), (0, 0), m)
    d = ImageDraw.Draw(e)
    if not vorher and P.glow:
        d.rounded_rectangle([0, 0, w - 1, h - 1], 26, outline=P.acc, width=4)
    cx = w // 4 if vorher else 3 * w // 4
    txt = P.dim if vorher else (P.auf_acc if not P.glow else P.ink)
    d.text((cx, 52), tag, font=_f(30, 850), fill=txt, anchor="mm")
    f = _fit(label, w // 2 - 50, 38, 800)
    zl = _wrap(label, f, w // 2 - 50)[:3]
    for i, t in enumerate(zl):
        d.text((cx, 130 + i * 50), t, font=f, fill=txt, anchor="mm")
    if zahl:
        d.text((cx, h - 95), zahl, font=_fit(zahl, w // 2 - 50, 84, 900), fill=txt, anchor="mm")
    return e


def _notif_sprite(P, ui):
    w, h = 250, 112
    e = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(e)
    d.rounded_rectangle([0, 0, w - 1, h - 1], 24, fill=(255, 255, 255, 255) if not P.glow else (44, 44, 52, 255), outline=P.acc + (255,), width=2)
    d.rounded_rectangle([14, 16, 56, 58], 12, fill=P.acc)
    z = ui["zeilen"]
    ink = P.ink if P.glow else (29, 29, 31)
    d.text((70, 30), z[0], font=_fit(z[0], 120, 22, 800, minimum=14), fill=ink, anchor="lm")
    if len(z) > 2:
        d.text((w - 14, 30), z[2], font=_f(16, 600), fill=P.dim, anchor="rm")
    f = _f(19, 500)
    for i, t in enumerate(_wrap(z[1], f, w - 84)[:2]):
        d.text((70, 58 + i * 24), t, font=f, fill=P.dim if P.glow else (90, 90, 96), anchor="lm")
    return e


# ---------- Dynamik ----------
def _fade_alpha(lt):
    return 1.0 if lt >= FADE else 0.25 + 0.75 * ease_out(lt / FADE)


def _tippen(d, P, ui, lt, ts, dauer, texte, x, y, schritt, font, farben, cursor_col):
    """Zeichenweises Tippen über mehrere Zeilen (Logik wie reel._frame_terminal); gibt (Cursor-x, Cursor-y) zurück."""
    n_ges = sum(len(t) for t in texte)
    ziel = (ts - 0.55) if ts else (dauer - 0.3) * 0.7
    cps = max(14, min(60, n_ges / max(0.4, ziel)))
    n = int(max(0.0, lt - 0.3) * cps)
    gez, cur = 0, (x, y)
    for i, t in enumerate(texte):
        k = max(0, min(len(t), n - gez))
        gez += len(t)
        if k:
            d.text((x, y + i * schritt), t[:k], font=font, fill=farben[i], anchor="lm")
        cur = (x + font.getlength(t[:k]), y + i * schritt)
        if k < len(t):
            break
    return cur


def _dynamisch(img, r, s, P, ui, lt, ts, nach):
    d = ImageDraw.Draw(img)
    typ, z = ui["typ"], ui["zeilen"]
    dauer = s.get("dauer", 3.0)
    if typ == "prompt":
        f = _fit("> " + z[0], WX1 - WX0 - 150, 36, mono=True, minimum=24)
        cx, cy = _tippen(d, P, ui, lt, ts, dauer, ["> " + z[0]], WX0 + 76, WY0 + 215, 0, f, [P.ink], P.acc)
        if int(lt * 2) % 2 == 0 and not nach:
            d.rectangle([cx + 4, cy - 22, cx + 22, cy + 22], fill=P.acc)
        b = list(_BTN)
        rel = lt - ts if nach else -1
        if 0 <= rel < 0.15:
            b = [b[0] + 8, b[1] + 6, b[2] - 8, b[3] - 6]
        if nach:
            d.rounded_rectangle(b, 28, fill=tuple(int(c * 0.7 + 255 * 0.3) for c in P.acc), outline=(255, 255, 255) if P.glow else P.ink, width=3)
        else:
            d.rounded_rectangle(b, 28, fill=P.acc)
        d.text(((b[0] + b[2]) // 2, (b[1] + b[3]) // 2 + 1), "Run", font=_f(38, 800), fill=P.auf_acc, anchor="mm")
    elif typ == "terminal":
        f = _fit(max(["$ " + z[0]] + z[1:], key=len), WX1 - WX0 - 130, 34, mono=True, minimum=22)
        texte = ["$ " + z[0]] + z[1:]
        farben = [P.ink] + [P.acc if nach else P.dim] * (len(texte) - 1)
        cx, cy = _tippen(d, P, ui, lt, ts, dauer, texte, WX0 + 76, WY0 + 170, 72, f, farben, P.acc)
        if int(lt * 2) % 2 == 0:
            d.rectangle([cx + 4, cy - 20, cx + 22, cy + 20], fill=P.acc)
    elif typ == "liste":
        n = len(z)
        bad = ui.get("badges") or []
        takt = min(0.5, max(0.2, (dauer - 0.9) / max(n, 1)))
        for i, t in enumerate(z):
            t0 = 0.3 + i * takt
            if lt < t0:
                break
            e = ease_out((lt - t0) / 0.3)
            y = WY0 + 110 + i * 108
            x = WX0 + 40 + int(60 * (1 - e))
            col = P.farbe({"high": "rot", "med": "akzent", "ok": "gruen"}.get(bad[i] if i < len(bad) else "", "akzent"))
            d.rounded_rectangle([x, y, WX1 - 40, y + 92], 22, fill=P.zeile)
            d.rounded_rectangle([x, y, x + 10, y + 92], 5, fill=col)
            f = _fit(t, WX1 - WX0 - (330 if i < len(bad) else 150), 33, 600)
            d.text((x + 40, y + 46), t, font=f, fill=P.ink, anchor="lm")
            if i < len(bad):
                sp = _sprite(r, ("mkb", bad[i], P.glow, P.acc), lambda b=bad[i]: _badge_sprite(P, b.upper(), P.farbe({"high": "rot", "med": "akzent", "ok": "gruen"}[b])))
                sc = max(0.01, reel.ease_back((lt - t0 - 0.15) / 0.3)) if lt > t0 + 0.15 else 0.0
                if sc > 0.02:
                    bs = sp.resize((max(2, int(sp.width * sc)), max(2, int(sp.height * sc))), Image.BILINEAR)
                    img.alpha_composite(bs, (WX1 - 70 - sp.width // 2 - bs.width // 2, y + 46 - bs.height // 2))
    elif typ == "dialog":
        sp = _sprite(r, ("mks", id(s), nach), lambda: _dialog_sprite(P, ui, nach))
        sc = 0.6 + 0.4 * reel.ease_back(lt / 0.45)
        if nach:
            sc *= 1 + 0.06 * math.sin(math.pi * min(1.0, (lt - ts) / 0.3))
        _sprite_mitte(img, sp, 540, WY0 + 330, sc, min(1.0, lt / 0.2))
    elif typ == "tacho":
        _tacho_dyn(img, d, r, s, P, ui, lt, ts, nach)
    elif typ == "karte":
        sp = _sprite(r, ("mks", id(s), "k"), lambda: _karte_sprite(P, ui))
        e = ease_out(lt / 0.55)
        cx = int(540 + 520 * (1 - e))
        _sprite_mitte(img, sp, cx, WY0 + 260, 1.0, 1.0)
        tz = _zahl_teile(z[2])
        if tz:
            start = ts if ts is not None else 0.7
            v = tween(0.0, tz[0], ease_out((lt - start) / 0.9))
            txt = _zahl_fmt(tz, v)
        else:
            txt = z[2]
        d.text((cx - 390 + 70 + 40 - 70, WY0 + 340), txt, font=_fit(txt, 640, 96, 900), fill=P.farbe(farbklasse(ui.get("status")) if nach else "akzent"), anchor="lm")
    elif typ == "split":
        _split_dyn(img, d, r, s, P, ui, lt, ts, nach)
    elif typ == "handy":
        sp = _sprite(r, ("mks", id(s), "n"), lambda: _notif_sprite(P, ui))
        start = ts if ts is not None else 0.6
        if lt >= start:
            e = reel.ease_back((lt - start) / 0.5)
            y = int(_SCREEN[1] + 60 - (1 - e) * 170)
            x = (_SCREEN[0] + _SCREEN[2]) // 2 - sp.width // 2
            top = _SCREEN[1] + 8
            teil = sp
            if y < top:
                if top - y >= sp.height:
                    return
                teil, y = sp.crop((0, top - y, sp.width, sp.height)), top
            img.alpha_composite(teil, (x, y))
    # Ping am Status-Chip beim Trigger
    if nach and ts is not None and lt - ts < 0.45:
        p = (lt - ts) / 0.45
        x, y, w, h, _ = _chip_geom(_chip_text(r, s, True) or "")
        g = int(30 * ease_out(p))
        col = tuple(int(c * (1 - p) + b * p) for c, b in zip(P.farbe(farbklasse(ui.get("status"))), (8, 8, 10) if P.glow else (247, 248, 252)))
        d.rounded_rectangle([x - g, y - g, x + w + g, y + h + g], h // 2 + g, outline=col, width=3)


def _sprite_mitte(img, sp, cx, cy, sc, alpha):
    if abs(sc - 1) > 0.005:
        sp = sp.resize((max(2, int(sp.width * sc)), max(2, int(sp.height * sc))), Image.BILINEAR)
    if alpha < 1:
        sp = sp.copy()
        sp.putalpha(sp.getchannel("A").point(lambda p: int(p * alpha)))
    img.alpha_composite(sp, (int(cx - sp.width / 2), int(cy - sp.height / 2)))


def _tacho_dyn(img, d, r, s, P, ui, lt, ts, nach):
    z = ui["zeilen"]
    ziel = _zahl_teile(z[1])
    vor = None
    v = _vorige(r, s)
    if v and v["ui"].get("typ") == "tacho":
        vor = _zahl_teile(v["ui"]["zeilen"][1])
    if ziel:
        mx = max(ziel[0], vor[0] if vor else 0) * 1.25 or 1.0
        f0 = (vor[0] / mx) if vor else 0.04
        f1 = ziel[0] / mx
    else:
        f0, f1 = (0.15 if vor else 0.04), 0.7
    start = ts if ts is not None else 0.5
    k = ease_out((lt - start) / 0.9)
    frac = tween(f0, f1, k)
    cx, cy, R = _DIAL[0], _DIAL[1], _DIAL_R
    a = math.radians(180 + 180 * frac)
    col = P.farbe(farbklasse(ui.get("status"))) if nach else P.farbe(farbklasse(_chip_text(r, s, False)))
    d.line([(cx, cy), (cx + (R - 40) * math.cos(a), cy + (R - 40) * math.sin(a))], fill=col, width=10)
    d.ellipse([cx - 22, cy - 22, cx + 22, cy + 22], fill=col)
    d.ellipse([cx - 9, cy - 9, cx + 9, cy + 9], fill=P.win[:3])
    if ziel:
        wert = tween(vor[0] if vor else 0.0, ziel[0], k)
        txt = _zahl_fmt(ziel, wert)
    else:
        txt = z[1]
    d.text((cx, cy + 92), txt, font=_fit(txt, 640, 90, 900), fill=P.ink, anchor="mm")


def _split_dyn(img, d, r, s, P, ui, lt, ts, nach):
    z = ui["zeilen"]
    w, h = WX1 - WX0 - 60, 440
    x0, y0 = WX0 + 30, WY0 + KOPF + 28
    vorn = _sprite(r, ("mks", id(s), "sv"), lambda: _panel_sprite(P, "BEFORE", z[0], z[2] if len(z) > 2 else "", True, w, h))
    hint = _sprite(r, ("mks", id(s), "sn"), lambda: _panel_sprite(P, "AFTER", z[1], z[3] if len(z) > 3 else "", False, w, h))
    start = ts if ts is not None else 0.5
    dx = int(tween(float(w), w / 2, ease_out((lt - start) / 0.55)))
    img.alpha_composite(vorn.crop((0, 0, dx, h)), (x0, y0))
    if dx < w:
        img.alpha_composite(hint.crop((dx, 0, w, h)), (x0 + dx, y0))
    lx = x0 + dx
    d.line([(lx, y0 - 10), (lx, y0 + h + 10)], fill=(255, 255, 255) if P.glow else P.ink, width=6)
    d.ellipse([lx - 18, y0 + h // 2 - 18, lx + 18, y0 + h // 2 + 18], fill=P.acc, outline=(255, 255, 255), width=3)


# ---------- Andockpunkt ----------
def zeichne(img, s, lt, t, renderer):
    """Zeichnet den UI-Mockup auf `img` (RGBA, in place). Wirft bei Fehlern (beat.zeichne fängt ab)."""
    ui = s.get("ui")
    if not isinstance(ui, dict) or ui.get("typ") not in TYPEN:
        return False
    r = getattr(renderer, "r", renderer)
    P = _Pal(r)
    ts = _trigger_t(s)
    nach = ts is not None and lt >= ts
    kenn = id(s)
    if getattr(r, "_mk_aktiv", None) != kenn:   # nur die laufende Szene bleibt im Cache
        for k in [k for k in r._cache if isinstance(k, tuple) and k and k[0] in ("mk", "mks") and k[1] != kenn]:
            del r._cache[k]
        r._mk_aktiv = kenn
    key = ("mk", kenn, nach)
    if key not in r._cache:
        r._cache[key] = _statisch(r, s, img, nach)
    orig = img.crop(REG) if lt < FADE else None
    if P.glow:
        img.paste(r._cache[key], REG[:2])
    else:
        img.alpha_composite(r._cache[key], REG[:2])
    _dynamisch(img, r, s, P, ui, lt, ts, nach)
    if orig is not None:
        img.paste(Image.blend(orig, img.crop(REG), _fade_alpha(lt)), REG[:2])
    return True
