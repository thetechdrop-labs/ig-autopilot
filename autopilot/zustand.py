"""R4 Zustands-Animator: Szenenfeld `zustand` (Zähler, Raster, Balken, Zeile, Fluss, Score) mit HUD-Kacheln.

`SCHEMA` geht in den Drehbuch-Prompt, `pruefe` verwirft ungültige oder nicht belegte Zustände (nie Exception), `zeichne` wird von
`beat.zeichne` aufgerufen (img RGBA in place, True nur wenn gezeichnet). Statische Teile je (Szene, Zustand) liegen im
`renderer._cache["zst"]` (nur die laufende Szene), je Frame werden nur Tween-Teile gezeichnet; Glow nur in gecachten Ebenen."""
import logging
import math
import random
import re

from PIL import Image, ImageDraw

from .beat import ease_out, tween
from .reel import H, W, font, rgb, sauber

log = logging.getLogger(__name__)

TYPEN = ("zaehler", "raster", "balken", "zeile", "fluss", "score")
Y0, Y1 = 280, 1180            # Zeichenbereich (Ebenen werden darauf zugeschnitten)
MAIN_Y, MAIN_H = 470, 580     # Hauptprimitiv: y 470-1050 (rechts unten steht bei glow Clawd ab y 1060)

SCHEMA = {"zustand": {
    "type": "object",
    "description": "animated state visual; value changes when the trigger word is spoken. Numbers only from the facts/script.",
    "properties": {
        "typ": {"type": "string", "enum": list(TYPEN)},
        "trigger": {"type": "string", "description": "one word from this scene's sprechertext where the state switches"},
        "hud": {"type": "array", "maxItems": 2, "items": {"type": "object", "properties": {
            "label": {"type": "string", "maxLength": 12}, "wert": {"type": "number"}}, "required": ["label", "wert"]}},
        "label": {"type": "string", "description": "zaehler/score: caption"},
        "von": {"type": "number", "description": "zaehler start value"}, "bis": {"type": "number", "description": "zaehler end value"},
        "anzahl": {"type": "number", "description": "raster: displayed total, e.g. 1000"},
        "markiert": {"type": "integer", "minimum": 1, "maximum": 50, "description": "raster: highlighted cells"},
        "verworfen_anteil": {"type": "number", "minimum": 0, "maximum": 1, "description": "raster: share crossed out"},
        "items": {"type": "array", "minItems": 2, "maxItems": 4, "items": {"type": "object", "properties": {
            "label": {"type": "string"}, "wert": {"type": "number"}}, "required": ["label", "wert"]}},
        "vorher": {"type": ["string", "number"], "description": "zeile: text before (max 60 chars); score: value before"},
        "streichen": {"type": "array", "maxItems": 4, "items": {"type": "string"}, "description": "zeile: words of vorher to strike"},
        "nachher": {"type": ["string", "number"], "description": "zeile: text after; score: value after"},
        "einheit": {"type": "string", "maxLength": 4, "description": "score: optional unit like /10, %, s"},
        "knoten": {"type": "array", "minItems": 2, "maxItems": 5, "items": {"type": "string"}, "description": "fluss: node labels"}},
    "required": ["typ", "trigger"]}}


# ---------------------------------------------------------------- Prüfung
_ZW = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
       "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17,
       "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70,
       "eighty": 80, "ninety": 90, "hundred": 100, "thousand": 1000, "million": 1e6}
_MULT = {"hundred": 100, "thousand": 1000, "million": 1e6}
_NUM = re.compile(r"\d[\d.,]*\d|\d")


def _kandidaten(tok):
    out = set()
    if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", tok):
        out.add(float(tok.replace(",", "")))
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d+)?", tok):
        out.add(float(tok.replace(".", "").replace(",", ".")))
    if re.fullmatch(r"\d+([.,]\d+)?", tok):
        out.add(float(tok.replace(",", ".")))
    return out


def zahlen_in(text):
    """Menge aller Zahlen im Text (Ziffern mit 1,000 / 1.5 / 10k und englische Zahlwörter); gerundet auf 6 Stellen."""
    text = str(text or "")
    out = set()
    for m in _NUM.finditer(text):
        ks = _kandidaten(m.group(0))
        rest = text[m.end():m.end() + 12].lower()
        mult = 1000 if re.match(r"\s?(k\b|thousand)", rest) else 1e6 if re.match(r"\s?(m\b|million)", rest) else 1
        out |= {k * mult for k in ks} | ks
    vor = None
    for w in re.findall(r"[a-z]+", text.lower()):
        v = _ZW.get(w)
        if v is not None:
            out.add(float(v))
            if w in _MULT and vor:
                out.add(float(vor * v))
        vor = v if v is not None and w not in _MULT else (vor if w in _MULT else None)
    return {round(x, 6) for x in out}


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and abs(v) < 1e9


def _txt(v, n):
    return isinstance(v, str) and 0 < len(v.strip()) <= n


def _wort(w):
    return re.sub(r"[^\w]", "", str(w).lower())


def _bereinigt(z):
    """Gültigen Zustand (bereinigte Kopie) oder None. Zahlen-Belege prüft `pruefe`, hier nur Form."""
    if not isinstance(z, dict) or z.get("typ") not in TYPEN:
        return None
    typ, o = z["typ"], {"typ": z["typ"]}
    if _txt(z.get("trigger"), 40):
        o["trigger"] = z["trigger"].strip()
    hud = [{"label": h["label"].strip(), "wert": h["wert"]} for h in (z.get("hud") if isinstance(z.get("hud"), list) else [])[:2]
           if isinstance(h, dict) and _txt(h.get("label"), 12) and _num(h.get("wert"))]
    if hud:
        o["hud"] = hud
    if typ == "zaehler":
        if not (_txt(z.get("label"), 24) and _num(z.get("von")) and _num(z.get("bis"))):
            return None
        o.update(label=z["label"].strip(), von=z["von"], bis=z["bis"])
    elif typ == "raster":
        a, m, v = z.get("anzahl"), z.get("markiert"), z.get("verworfen_anteil", 0)
        if not (_num(a) and a >= 1 and _num(m) and 1 <= m <= min(50, a) and _num(v) and 0 <= v <= 1):
            return None
        o.update(anzahl=a, markiert=int(m), verworfen_anteil=v)
    elif typ == "balken":
        it = z.get("items")
        if not (isinstance(it, list) and 2 <= len(it) <= 4 and all(isinstance(i, dict) and _txt(i.get("label"), 24)
                                                                    and _num(i.get("wert")) for i in it)):
            return None
        o["items"] = [{"label": i["label"].strip(), "wert": i["wert"]} for i in it]
    elif typ == "zeile":
        v, n, st = z.get("vorher"), z.get("nachher"), z.get("streichen")
        if not (_txt(v, 60) and _txt(n, 60) and isinstance(st, list) and 1 <= len(st) <= 4):
            return None
        ws = {_wort(w) for w in v.split()}
        if not all(isinstance(w, str) and _wort(w) and _wort(w) in ws for w in st):
            return None
        o.update(vorher=v.strip(), nachher=n.strip(), streichen=[str(w) for w in st])
    elif typ == "fluss":
        k = z.get("knoten")
        if not (isinstance(k, list) and 2 <= len(k) <= 5 and all(_txt(x, 18) for x in k)):
            return None
        o["knoten"] = [x.strip() for x in k]
    elif typ == "score":
        e = z.get("einheit", "")
        if not (_txt(z.get("label"), 12) and _num(z.get("vorher")) and _num(z.get("nachher")) and isinstance(e, str) and len(e) <= 4):
            return None
        o.update(label=z["label"].strip(), vorher=z["vorher"], nachher=z["nachher"], einheit=e.strip())
    return o


def _zahlenfelder(z):
    out = [h["wert"] for h in z.get("hud", [])]
    t = z["typ"]
    if t == "zaehler":
        out += [z["von"], z["bis"]]
    elif t == "raster":
        out.append(z["anzahl"])
    elif t == "balken":
        out += [i["wert"] for i in z["items"]]
    elif t == "score":
        out += [z["vorher"], z["nachher"]]
    return out


def pruefe(dreh, thema=None):
    """Je Szene `zustand` validieren; ungültig oder Zahl nicht in Sprechertext/Bildtext/Hook/Fakten: Feld entfernen. Nie Exception."""
    try:
        szenen = [s for s in dreh.get("szenen", []) if isinstance(s, dict)]
        pool = zahlen_in(" ".join([str(dreh.get("hook", "")), str(dreh.get("titel_hook", ""))] +
                                  [f"{s.get('bildtext', '')} {s.get('sprechertext', '')}" for s in szenen] +
                                  [str((thema or {}).get("fakten", ""))]))
    except Exception:
        return dreh
    for s in szenen:
        if "zustand" not in s:
            continue
        grund = "ungueltig"
        try:
            z = _bereinigt(s["zustand"])
            if z and any(round(float(v), 6) != 0 and round(float(v), 6) not in pool for v in _zahlenfelder(z)):
                z = None
                grund = "zahl nicht im Text"
            if z and "trigger" in z and _wort(z["trigger"]) not in {_wort(w) for w in str(s.get("sprechertext", "")).split()}:
                del z["trigger"]   # Rückfall Szenenmitte
        except Exception:
            z = None
            grund = "Fehler bei Pruefung"
        if z:
            s["zustand"] = z
        else:
            log.info("zustand verworfen: %s", grund)
            del s["zustand"]
    return dreh


# ---------------------------------------------------------------- Zeichnen
class _K:
    """Kontext je Frame: Farben, Cache, Zeiten."""

    def __init__(self, img, s, lt, r, cache, idx):
        d = r.design
        self.img, self.s, self.z, self.lt, self.r, self.c, self.idx = img, s, s["zustand"], lt, r, cache, idx
        self.glow = d["look"] == "glow"
        self.acc, self.grau = rgb(d["akzent"]), rgb(d["grau"])
        if self.glow:
            self.txt, self.grau, self.pan, self.zelle, self.verw, self.rot = (255, 255, 255), (150, 150, 150), (28, 28, 32), (52, 52, 60), (30, 30, 34), (255, 70, 70)
        else:
            self.txt, self.pan, self.zelle, self.verw, self.rot = rgb(d["ink"]), (255, 255, 255), (196, 202, 214), (226, 229, 236), (220, 50, 50)
        tt = None
        w = _wort(self.z.get("trigger", ""))
        if w:
            tt = next((a - s["start"] for x, a, _ in s.get("woerter", []) if _wort(x) == w), None)
        self.tt = max(0.3, tt if tt is not None else s["dauer"] / 2)
        self.u = lt - self.tt          # Sekunden seit Trigger (negativ davor)

    def ebene(self, key, bau):
        """Gecachte Ebene (RGBA, auf y Y0..Y1 zugeschnitten); `bau(dr, lay)` zeichnet auf Vollbild-Ebene."""
        if key not in self.c:
            lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            bau(ImageDraw.Draw(lay), lay)
            self.c[key] = lay.crop((0, Y0, W, Y1))
        return self.c[key]

    def blit(self, e, x=0, y=Y0):
        self.img.alpha_composite(e, (x, y))

    def halo(self, lay, fn):
        """Glow-Halo (nur glow-Look, nur beim Bauen der gecachten Ebene)."""
        if not self.glow:
            return
        try:
            from . import glow
            g = Image.new("RGB", (W, H), (0, 0, 0))
            glow.mit_glow(g, fn)
            h = g.convert("RGBA")
            h.putalpha(g.convert("L").point(lambda p: min(255, p * 2)))
            lay.alpha_composite(h)
        except Exception:
            pass

    def panel(self, dr, lay, box=(60, MAIN_Y, 1020, MAIN_Y + MAIN_H)):
        if self.glow:
            self.halo(lay, lambda d: d.rounded_rectangle(box, 36, outline=self.acc, width=5))
            dr = ImageDraw.Draw(lay)
            dr.rounded_rectangle(box, 36, fill=self.pan + (255,), outline=self.acc, width=4)
        else:
            dr.rounded_rectangle(box, 36, fill=(255, 255, 255, 215), outline=self.acc + (150,), width=3)
        return dr


def _fmt(v, dez=False):
    return f"{v:,.1f}" if dez else f"{round(v):,}"


def _dez(*vs):
    return any(abs(v - round(v)) > 1e-9 for v in vs)


def _mix(a, b, x):
    return tuple(int(round(p + (q - p) * x)) for p, q in zip(a, b))


def _fit(text, maxw, groessen, gewicht=800, name="Inter"):
    for g in groessen:
        f = font(name, g, gewicht)
        if f.getlength(text) <= maxw:
            return f
    return f


def _hud(k):
    hud = k.z.get("hud") or []
    if not hud:
        return
    n = len(hud)
    xs = [(60, 460), (560, 460)] if n == 2 else [(310, 460)]
    prev = {}
    for sg in k.r.segs[:k.idx][::-1]:
        zz = sg.get("zustand")
        if isinstance(zz, dict) and zz.get("hud"):
            prev = {h.get("label"): h.get("wert") for h in zz["hud"]}
            prev.update({i: h.get("wert") for i, h in enumerate(zz["hud"])})
            break
    p = ease_out((k.lt - 0.1) / 0.6)
    f_lab, f_val = font("JetBrainsMono", 26, 700), font("Inter", 76, 900)
    for i, (h, (x, w)) in enumerate(zip(hud, xs)):
        def bau(dr, lay, x=x, w=w, h=h):
            box = (x, 295, x + w, 425)
            if k.glow:
                k.halo(lay, lambda d: d.rounded_rectangle(box, 24, outline=k.acc, width=3))
                dr = ImageDraw.Draw(lay)
            dr.rounded_rectangle(box, 24, fill=k.pan + (255,), outline=k.acc + (255,), width=3)
            dr.text((x + 28, 313), h["label"].upper(), font=f_lab, fill=k.grau)
        k.blit(k.ebene(("hud", i), bau))
        start = prev.get(h["label"], prev.get(i, 0 if not prev else h["wert"]))
        v = tween(start, h["wert"], p)
        ImageDraw.Draw(k.img).text((x + 28, 345), _fmt(v, _dez(start, h["wert"])), font=f_val, fill=k.txt)


def _zaehler(k):
    z, d = k.z, ImageDraw.Draw(k.img)
    k.blit(k.ebene(("zaehler", "s"), lambda dr, lay: (k.panel(dr, lay), ImageDraw.Draw(lay).text(
        (540, 905), z["label"].upper(), font=_fit(z["label"].upper(), 800, (42, 34, 28), 700, "JetBrainsMono"), fill=k.grau, anchor="mm"),
        ImageDraw.Draw(lay).rounded_rectangle((120, 965, 960, 995), 15, fill=k.zelle + (255,)))))
    p = ease_out(k.u / 0.6)
    v = tween(z["von"], z["bis"], p)
    dez = _dez(z["von"], z["bis"])
    txt = _fmt(v, dez)
    d.text((540, 700), txt, font=_fit(txt, 860, (280, 230, 180, 140), 900), fill=_mix(k.txt, k.acc, p), anchor="mm")
    m = max(abs(z["von"]), abs(z["bis"]), 1e-9)
    bw = int(840 * max(0.0, min(1.0, abs(v) / m)))
    if bw > 30:
        d.rounded_rectangle((120, 965, 120 + bw, 995), 15, fill=k.acc)


def _raster(k):
    z = k.z
    n = int(min(z["anzahl"], 1000))
    cols = max(1, min(40, round(math.sqrt(n * 1.6))))
    rows = math.ceil(n / cols)
    cell = max(4, min(960 // cols, (MAIN_H - 20) // rows))
    gw, gh = cols * cell, rows * cell
    gx, gy = (W - gw) // 2, MAIN_Y + (MAIN_H - gh) // 2
    keep = cols if z["verworfen_anteil"] <= 0 else max(1, min(cols - 1, round(cols * (1 - z["verworfen_anteil"]))))
    g = max(1, cell // 8)

    def zellen(dr, farbe):
        for i in range(n):
            r_, c_ = divmod(i, cols)
            f = farbe(i, c_)
            dr.rectangle((gx + c_ * cell, gy + r_ * cell, gx + (c_ + 1) * cell - g - 1, gy + (r_ + 1) * cell - g - 1), fill=f + (255,))
    rng = random.Random(f"{z['anzahl']}-{z['markiert']}")
    kept = [i for i in range(n) if i % cols < keep]
    marks = set(rng.sample(kept, min(z["markiert"], len(kept))))

    def vorher(dr, lay):
        zellen(dr, lambda i, c: k.zelle)

    def nachher(dr, lay):
        def bild(dr_):
            for i in marks:
                r_, c_ = divmod(i, cols)
                dr_.rectangle((gx + c_ * cell - 5, gy + r_ * cell - 5, gx + (c_ + 1) * cell + 3, gy + (r_ + 1) * cell + 3), outline=k.acc, width=4)
        zellen(dr, lambda i, c: k.acc if i in marks else k.verw if c >= keep else k.zelle)
        if keep < cols:
            x0 = gx + keep * cell
            for a, b in (((x0, gy), (gx + gw - g, gy + gh - g)), ((x0, gy + gh - g), (gx + gw - g, gy))):
                dr.line([a, b], fill=k.rot + (255,), width=6)
        k.halo(lay, bild)
        d2 = ImageDraw.Draw(lay)
        bild(d2)
    ev = k.ebene(("raster", "v"), vorher)
    en = k.ebene(("raster", "n"), nachher)
    k.blit(ev)
    p = ease_out(k.u / 0.6)
    if p > 0:
        x1 = min(W, int(gx - 20 + (gw + 40) * p) + 20)
        x0 = max(0, gx - 20)
        k.img.alpha_composite(en.crop((x0, 0, x1, en.height)), (x0, Y0))


def _balken(k):
    z, d = k.z, ImageDraw.Draw(k.img)
    it = z["items"]
    n = len(it)
    pitch = min(190, (MAIN_H - 60) // n)
    top = MAIN_Y + (MAIN_H - pitch * n) // 2
    f_l = font("JetBrainsMono", 32, 700)

    def stat(dr, lay):
        k.panel(dr, lay)
        dr2 = ImageDraw.Draw(lay)
        for i, e in enumerate(it):
            y = top + i * pitch + 8
            dr2.text((100, y), e["label"].upper()[:24], font=f_l, fill=k.grau)
            dr2.rounded_rectangle((100, y + 50, 980, y + 102), 26, fill=k.zelle + (255,))
    k.blit(k.ebene(("balken", "s"), stat))
    mx = max(max(abs(e["wert"]) for e in it), 1e-9)
    best = max(range(n), key=lambda i: it[i]["wert"])
    f_v = font("Inter", 44, 900)
    for i, e in enumerate(it):
        y = top + i * pitch + 8
        p = ease_out((k.u - 0.25 * i) / 0.5)
        stub = 0.16 * 880
        w = int(tween(stub, max(52, 880 * max(0, e["wert"]) / mx), p))
        col = _mix(k.grau, k.acc if i == best else k.txt if not k.glow else (230, 230, 230), p)
        d.rounded_rectangle((100, y + 50, 100 + w, y + 102), 26, fill=col)
        if p > 0:
            txt = _fmt(tween(0, e["wert"], p), _dez(e["wert"]))
            if w - 22 >= f_v.getlength(txt) + 22:   # passt in den Balken
                d.text((100 + w - 22, y + 76), txt, font=f_v, fill=(8, 8, 10) if i == best or k.glow else (255, 255, 255), anchor="rm")
            else:                                   # kurzer Balken: Wert rechts daneben
                d.text((100 + w + 16, y + 76), txt, font=f_v, fill=k.txt, anchor="lm")


def _wrap(text, f, maxw):
    zeilen, cur = [], []
    for w in text.split():
        if cur and f.getlength(" ".join(cur + [w])) > maxw:
            zeilen.append(cur)
            cur = []
        cur.append(w)
    return zeilen + ([cur] if cur else [])


def _zeile(k):
    z, d = k.z, ImageDraw.Draw(k.img)
    streich = {_wort(w) for w in z["streichen"]}
    f = next((font("Inter", g, 800) for g in (84, 72, 62, 54) if len(_wrap(z["vorher"], font("Inter", g, 800), 880)) <= 3), font("Inter", 54, 800))
    zl = _wrap(z["vorher"], f, 880)
    lh = int(f.size * 1.25)
    y0 = MAIN_Y + 40
    pos = []   # (wort, x, y, breite, gestrichen)
    sp = f.getlength(" ")
    for r_, ws in enumerate(zl):
        x = (W - (sum(f.getlength(w) for w in ws) + sp * (len(ws) - 1))) / 2
        for w in ws:
            pos.append((w, x, y0 + r_ * lh, f.getlength(w), _wort(w) in streich))
            x += f.getlength(w) + sp
    fn = _fit(z["nachher"], 880, (96, 84, 72, 62), 900)
    nz = _wrap(z["nachher"], fn, 880)[:2]
    ny = y0 + len(zl) * lh + 90

    def stat(dr, lay):
        k.panel(dr, lay)
        d2 = ImageDraw.Draw(lay)
        for w, x, y, bw, st in pos:
            if not st:
                d2.text((x, y), w, font=f, fill=k.txt)
    k.blit(k.ebene(("zeile", "s"), stat))
    gestr = [q for q in pos if q[4]]
    m = max(1, len(gestr))
    dt = 0.5 / m
    for j, (w, x, y, bw, _) in enumerate(gestr):
        p = max(0.0, min(1.0, (k.u - j * dt) / dt))
        d.text((x, y), w, font=f, fill=_mix(k.txt, k.grau, p))
        if p > 0:
            yy = y + f.size * 0.62
            d.line([(x - 6, yy), (x - 6 + (bw + 12) * p, yy)], fill=k.rot, width=8)
    q = ease_out((k.u - 0.55) / 0.4)
    if q > 0:
        ay = ny - 55 + int(10 * (1 - q))
        d.polygon([(540 - 22, ay), (540 + 22, ay), (540, ay + 26)], fill=_mix(k.grau, k.acc, q))
        lay = Image.new("RGBA", (W, 260), (0, 0, 0, 0))
        dl = ImageDraw.Draw(lay)
        for r_, ws in enumerate(nz):
            dl.text((540, 10 + r_ * int(fn.size * 1.15)), " ".join(ws), font=fn, fill=k.acc + (int(255 * q),), anchor="mt")
        k.img.alpha_composite(lay, (0, ny + int(14 * (1 - q))))


def _fluss(k):
    z, d = k.z, ImageDraw.Draw(k.img)
    kn = z["knoten"]
    n = len(kn)
    h = 96 if n <= 4 else 84
    pitch = min(190, (MAIN_H - 50 - h) // (n - 1))
    top = MAIN_Y + (MAIN_H - h - pitch * (n - 1)) // 2
    bx0, bx1 = 160, 920
    ys = [top + i * pitch for i in range(n)]
    f = [_fit(t.upper(), 680, (40, 34, 28), 800) for t in kn]

    def stat(dr, lay):
        k.panel(dr, lay)
        d2 = ImageDraw.Draw(lay)
        for i, t in enumerate(kn):
            d2.rounded_rectangle((bx0, ys[i], bx1, ys[i] + h), h // 2, outline=k.grau + (255,), width=3)
            d2.text((540, ys[i] + h / 2), t.upper(), font=f[i], fill=k.grau + (255,), anchor="mm")
    k.blit(k.ebene(("fluss", "s"), stat))
    for i, t in enumerate(kn):
        def an(dr, lay, i=i, t=t):
            def kern(d_):
                d_.rounded_rectangle((bx0, ys[i], bx1, ys[i] + h), h // 2, outline=k.acc, width=5)
            k.halo(lay, kern)
            d2 = ImageDraw.Draw(lay)
            d2.rounded_rectangle((bx0, ys[i], bx1, ys[i] + h), h // 2, fill=k.pan + (255,), outline=k.acc + (255,), width=5)
            d2.text((540, ys[i] + h / 2), t.upper(), font=f[i], fill=k.txt + (255,), anchor="mm")
        e = k.ebene(("fluss", "k", i), an)
        a = max(0.0, min(1.0, (k.u - 0.5 * i) / 0.25))
        if a > 0:
            if a < 1:
                e = e.copy()
                e.putalpha(e.getchannel("A").point(lambda v: int(v * a)))
            k.blit(e)
        if i < n - 1:
            p = ease_out((k.u - 0.5 * i - 0.25) / 0.25)
            ya, yb = ys[i] + h + 4, ys[i + 1] - 4
            d.line([(540, ya), (540, ya + (yb - ya) * (p if p > 0 else 0))], fill=k.grau, width=4)
            if p > 0:
                d.line([(540, ya), (540, ya + (yb - ya) * p)], fill=k.acc, width=6)
            if p >= 1:
                d.polygon([(540 - 14, yb - 14), (540 + 14, yb - 14), (540, yb)], fill=k.acc)


def _score(k):
    z, d = k.z, ImageDraw.Draw(k.img)
    ein = z.get("einheit", "")
    dez = _dez(z["vorher"], z["nachher"])
    k.blit(k.ebene(("score", "s"), lambda dr, lay: (k.panel(dr, lay), ImageDraw.Draw(lay).text(
        (540, 530), z["label"].upper(), font=font("JetBrainsMono", 40, 700), fill=k.grau, anchor="mm"))))
    p = ease_out(k.u / 0.6)
    vt = _fmt(z["vorher"], dez) + ein
    fv = _fit(vt, 800, (230, 190, 150, 110), 900)
    cy = 700 if p <= 0 else 700 - int(8 * p)
    col = _mix(k.txt, k.grau, p)
    d.text((540, cy), vt, font=fv, fill=col, anchor="mm")
    if p > 0:
        bb = d.textbbox((540, cy), vt, font=fv, anchor="mm")
        d.line([(bb[0] - 10, cy), (bb[0] - 10 + (bb[2] - bb[0] + 20) * p, cy)], fill=k.rot, width=12)
        v = tween(z["vorher"], z["nachher"], p)
        nt = _fmt(v, dez) + ein
        fn = _fit(nt, 800, (200, 170, 130, 100), 900)
        d.text((540, 905), nt, font=fn, fill=k.acc, anchor="mm")
        delta = z["nachher"] - z["vorher"]
        if delta:
            dt = ("+" if delta > 0 else "−") + _fmt(abs(delta * p), dez) + ein
            fp = font("Inter", 40, 800)
            w = int(fp.getlength(dt)) + 56
            x = 1000
            d.rounded_rectangle((x - w, 490, x, 560), 35, fill=k.acc if not k.glow else k.pan, outline=k.acc, width=3)
            d.text((x - w / 2, 525), dt, font=fp, fill=(255, 255, 255), anchor="mm")


_ZEICHNER = {"zaehler": _zaehler, "raster": _raster, "balken": _balken, "zeile": _zeile, "fluss": _fluss, "score": _score}


def _pille(k):
    """Etiketten-Pille mit s["bild"] unter dem Primitiv, nur hell (glow zeichnet sie schon oben in die Basis)."""
    if k.glow or not k.s.get("bild"):
        return
    from .beat import chip_ebene
    key = ("pille", k.s["bild"])
    if key not in k.c:
        k.c[key] = chip_ebene(k.s["bild"], k.r.design, 40)
    e = k.c[key]
    k.img.alpha_composite(e, ((W - e.width) // 2, 1090))


def zeichne(img, s, lt, t, renderer):
    """Zeichnet den Zustand der Szene animiert auf `img` (RGBA, in place). True nur wenn gezeichnet."""
    z = s.get("zustand")
    if not isinstance(z, dict) or z.get("typ") not in _ZEICHNER:
        return False
    r = getattr(renderer, "r", renderer)
    idx = next((i for i, x in enumerate(r.segs) if x is s), 0)
    ca = r._cache.get("zst")
    if not ca or ca[0] != idx:   # nur die laufende Szene bleibt im Speicher
        ca = r._cache["zst"] = (idx, {})
    k = _K(img, s, lt, r, ca[1], idx)
    a = min(1.0, lt / 0.3)
    vor = img.crop((0, Y0, W, Y1)) if a < 1 else None
    _hud(k)
    _ZEICHNER[z["typ"]](k)
    _pille(k)
    if vor is not None:
        nach = img.crop((0, Y0, W, Y1))
        img.paste(Image.blend(vor, nach, ease_out(a)), (0, Y0))
    return True


# ---------------------------------------------------------------- Intro (glow-Reels, Bewegung ab t = 0)
INTRO_Y0, INTRO_Y1 = 600, 1010    # Panel des Intro-Elements (Titel darüber bis y ~546, Clawd darunter ab y 1040)
_INTRO_RE = re.compile(r"(?P<d>[$€]?\d[\d.,]*\d|[$€]?\d)(?P<s>%|k\b)?|(?P<w>[A-Za-z]+)")


def intro_zahlen(text, max_n=2):
    """[(wert, einheit)]: die ersten Zahlen des Hook-Textes in Textreihenfolge (Ziffern, 10k, 50 %, Zahlwörter bis neunzig; "one" und
    "zero" nie, weil sie meist keine Menge sind). Einheit = Prozentzeichen oder nächstes Wort (Großbuchstaben). Nur Zahlen aus dem Text,
    nichts Erfundenes."""
    text = str(text or "").replace("*", "")
    ms = list(_INTRO_RE.finditer(text))
    out = []
    for i, m in enumerate(ms):
        einheit = ""
        if m.group("d"):
            ks = _kandidaten(m.group("d").lstrip("$€"))
            if not ks:
                continue
            v = max(ks) * (1000 if m.group("s") == "k" else 1)
            einheit = "%" if m.group("s") == "%" else ""
        else:
            w = m.group("w").lower()
            if w not in _ZW or w in _MULT or w in ("one", "zero"):
                continue
            v = float(_ZW[w])
        nxt = ms[i + 1].group("w") if i + 1 < len(ms) else None
        if not einheit and nxt and nxt.lower() not in _ZW:
            einheit = nxt
        if 0 < v < 1e7 and all(abs(v - o[0]) > 1e-9 for o in out):
            out.append((v, einheit.upper()[:12]))
        if len(out) >= max_n:
            break
    return out


def _intro_bars(n):
    """(Anzahl Zeilen, Geometrie der Balken-Spuren [(y0, y1)]) je nach Zahlen im Hook."""
    if n == 1:
        return [(900, 936)]
    if n >= 2:
        return [(690, 742), (880, 932)]
    return [(680, 720), (780, 820), (880, 920)]


def intro_panel(img, zahlen, acc):
    """Statischer Teil (in die Szenenbasis, RGB oder RGBA): Panel mit Spuren der Balken; glow-Halo um den Rahmen."""
    from . import glow
    box = (90, INTRO_Y0, 990, INTRO_Y1)
    glow.mit_glow(img, lambda dr: dr.rounded_rectangle(box, 36, outline=acc, width=5))
    dr = ImageDraw.Draw(img)
    dr.rounded_rectangle(box, 36, fill=(24, 24, 28), outline=acc, width=4)
    for y0, y1 in _intro_bars(len(zahlen)):
        dr.rounded_rectangle((120, y0, 960, y1), (y1 - y0) // 2, fill=(52, 52, 60))


def intro_zeichne(img, zahlen, lt, acc):
    """Bewegter Teil ab lt = 0 (RGBA, in place): 1 Zahl = Zähler 0 bis Zahl mit füllender Spur; 2 Zahlen = Kontrast-Balken (größerer
    Wert voll, kleinerer im Verhältnis); ohne Zahl = drei laufende Spuren. Nichts wird erfunden: Werte stammen aus dem Hook."""
    d = ImageDraw.Draw(img)
    n = len(zahlen)
    bars = _intro_bars(n)
    f_l = font("JetBrainsMono", 32, 700)
    if n == 1:
        v, einheit = zahlen[0]
        p = ease_out(lt / 1.3)
        txt = _fmt(v * p, _dez(v))
        d.text((540, 735), txt, font=_fit(txt, 820, (200, 170, 140, 110), 900), fill=_mix((255, 255, 255), acc, p), anchor="mm")
        if einheit:
            d.text((540, 840), einheit, font=f_l, fill=(150, 150, 150), anchor="mm")
        y0, y1 = bars[0]
        w = max(36, int(840 * p))
        d.rounded_rectangle((120, y0, 120 + w, y1), (y1 - y0) // 2, fill=acc)
    elif n >= 2:
        mx = max(v for v, _ in zahlen)
        f_v = font("Inter", 44, 900)
        for i, ((v, einheit), (y0, y1)) in enumerate(zip(zahlen, bars)):
            p = ease_out((lt - 0.15 * i) / 1.2)
            d.text((120, y0 - 38), einheit or f"#{i + 1}", font=f_l, fill=(150, 150, 150), anchor="lm")
            w = max(60, int(840 * (v / mx) * p))
            col = acc if v >= mx else (235, 235, 235)
            d.rounded_rectangle((120, y0, 120 + w, y1), (y1 - y0) // 2, fill=col)
            txt = _fmt(v * p, _dez(v))
            if w - 26 >= f_v.getlength(txt) + 26:
                d.text((120 + w - 26, (y0 + y1) // 2), txt, font=f_v, fill=(8, 8, 10), anchor="rm")
            else:
                d.text((120 + w + 18, (y0 + y1) // 2), txt, font=f_v, fill=(255, 255, 255), anchor="lm")
    else:
        for i, (y0, y1) in enumerate(bars):
            p = 0.12 + 0.88 * (0.5 + 0.5 * math.sin(2 * math.pi * (lt * 0.7 + i * 0.27) - math.pi / 2))
            col = acc if i == 1 else (235, 235, 235)
            d.rounded_rectangle((120, y0, 120 + max(40, int(840 * p)), y1), (y1 - y0) // 2, fill=col)
