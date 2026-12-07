"""Karussell-Renderer (PIL): 1080x1350 JPEG je Folie, Design-Parameter wie bei den Reels (reel.DESIGN_STANDARD).

Folie: {titel, text, punkte?}. Folie 1 = Cover (Hook), letzte Folie = Speichern/Teilen-Auslöser, dazwischen das
Layout der Variante (liste, schritte, vergleich, karte). *Sternchen* markieren Schlüsselwörter in Akzentfarbe."""
import re
from pathlib import Path

from PIL import Image, ImageDraw

from . import reel
from .reel import GM, font, karte, liste_karte, rgb, text_ebene

BREIT, HOCH = 1080, 1350
RAND = 90
INNEN = BREIT - 2 * RAND   # 900


def _verlauf(d):
    import numpy as np
    a, b = np.array(rgb(d["verlauf_oben"]), dtype=np.float32), np.array(rgb(d["verlauf_unten"]), dtype=np.float32)
    t = np.linspace(0, 1, HOCH, dtype=np.float32)[:, None, None]
    zeile = a * (1 - t) + b * t
    return Image.fromarray(np.repeat(zeile, BREIT, axis=1).astype(np.uint8), "RGB").convert("RGBA")


def _satz_liste(text):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text or "") if s.strip()][:4]


def _fit(text, farbe, marker, start, maxw, maxh, gewicht=700, zh=1.12):
    """Text-Ebene; Schrift schrumpft in 6er-Schritten, bis sie in maxh passt (mindestens 30)."""
    for gr in range(int(start), 29, -6):
        e = text_ebene(text, font("Inter", gr, gewicht), maxw, farbe, None, marker, zeilenhoehe=zh)
        if e.height <= maxh:
            break
    return e


def _mitte(img, ebene, cy):
    img.alpha_composite(ebene, (int((BREIT - ebene.width) / 2), int(cy - ebene.height / 2)))


def _stapel(img, ebenen, gap, oben=140, unten=1180):
    """Ebenen untereinander, als Block vertikal zwischen oben und unten zentriert."""
    h = sum(e.height for e in ebenen) + gap * (len(ebenen) - 1)
    y = oben + max(0, (unten - oben - h) / 2)
    for e in ebenen:
        _mitte(img, e, y + e.height / 2)
        y += e.height + gap


def _fuss(img, d, nr, n):
    """Folienzähler unten links, Pfeil unten rechts (außer auf der letzten Folie)."""
    dr = ImageDraw.Draw(img)
    dr.text((RAND, 1255), f"{nr}/{n}", font=font("Inter", 40, 600), fill=rgb(d["grau"]), anchor="lm")
    if nr < n:
        a = rgb(d["akzent"])
        x, y = BREIT - RAND, 1255
        dr.line([(x - 70, y), (x, y)], fill=a, width=8)
        dr.line([(x - 26, y - 26), (x, y), (x - 26, y + 26)], fill=a, width=8, joint="curve")


def _cover(img, f, d, kategorie, serie):
    acc, ink, grau = (rgb(d[k]) for k in ("akzent", "ink", "grau"))
    dr = ImageDraw.Draw(img)
    dr.text((BREIT / 2, 230), kategorie, font=font("Inter", 46, 600), fill=acc, anchor="mm")
    teile = [_fit(f["titel"], ink, acc, d["schrift_titel"] + 20, INNEN, 560, zh=1.05)]
    if f.get("text"):
        teile.append(_fit(f["text"], grau, grau, d["schrift_text"], INNEN, 260, 600))
    _stapel(img, teile, 50, 300, 1100)
    dr.text((BREIT / 2, 1170), serie, font=font("Inter", 36, 500), fill=grau, anchor="mm")


def _karte_mit(img, ebenen, d, gap=34, cy=640, breite=INNEN):
    h = sum(e.height for e in ebenen) + gap * (len(ebenen) - 1) + 100
    top = int(cy - h / 2)
    img.alpha_composite(karte(breite, h, design=d), (RAND - GM, top - GM))
    y = top + 50
    for e in ebenen:
        _mitte(img, e, y + e.height / 2)
        y += e.height + gap


def _layout(img, f, nr, d, layout):
    acc, ink, grau = (rgb(d[k]) for k in ("akzent", "ink", "grau"))
    st, sx = d["schrift_titel"], d["schrift_text"]
    punkte = f.get("punkte") or _satz_liste(f.get("text"))
    titel = _fit(f["titel"], ink, acc, st * 0.8, INNEN - 60, 300)
    text = _fit(f.get("text") or "", ink, acc, sx, INNEN - 60, 560, 500, 1.25) if f.get("text") else None
    if layout == "liste" and len(punkte) >= 2:
        k = liste_karte(punkte, round(sx * 90 / 64), sx, 99, hmax=1180 - 140 - titel.height - 40, design=d)
        _stapel(img, [titel, k], 20)
        return
    if layout == "vergleich" and len(punkte) >= 2:
        farben = (acc, grau)
        _mitte(img, titel, 140 + titel.height / 2)
        y = 140 + titel.height + 50
        for i in range(2):
            e = _fit(punkte[i], ink, acc, sx, INNEN - 160, 330, 500, 1.25)
            h = e.height + 70
            img.alpha_composite(karte(INNEN, h, radius=36, design=d), (RAND - GM, y - GM))
            ImageDraw.Draw(img).rounded_rectangle([RAND + 22, y + 24, RAND + 34, y + h - 24], 6, fill=farben[i])
            img.alpha_composite(e, (int(RAND + 40 + (INNEN - 40 - e.width) / 2), int(y + 35)))
            y += h + 40
        return
    if layout == "schritte":
        n = max(1, nr - 1)
        b = Image.new("RGBA", (200, 200), (0, 0, 0, 0))
        bd = ImageDraw.Draw(b)
        bd.ellipse([0, 0, 199, 199], fill=acc)
        bd.text((100, 100), str(n), font=font("Inter", 120, 700), fill=rgb(d["weiss"]), anchor="mm")
        _stapel(img, [b, titel] + ([text] if text else []), 50)
        return
    _karte_mit(img, [titel] + ([text] if text else []), d)


def rendere_folie(f, nr, n, design=None, kategorie="AI workflows", serie="AI workflows, one tip at a time"):
    """Eine Folie als RGB-Bild 1080x1350."""
    d = reel.design_voll(design)
    img = _verlauf(d)
    if nr == 1:
        _cover(img, f, d, kategorie, serie)
    elif nr == n:
        _karte_mit(img, [_fit(f["titel"], rgb(d["ink"]), rgb(d["akzent"]), d["schrift_titel"], INNEN - 60, 360)]
                   + ([_fit(f["text"], rgb(d["grau"]), rgb(d["grau"]), d["schrift_text"], INNEN - 60, 380, 600)]
                      if f.get("text") else []), d)
    else:
        _layout(img, f, nr, d, d["layout_karussell"])
    _fuss(img, d, nr, n)
    return img.convert("RGB")


def alt_text(f, nr, n):
    t = re.sub(r"\s+", " ", reel.sauber(" ".join(x for x in (f.get("titel"), f.get("text"), *(f.get("punkte") or [])) if x)))
    return f"Slide {nr} of {n}: {t}"[:400]


def erzeuge_karussell(dreh, outdir, name="karussell", design=None, kategorie="AI workflows", serie=None):
    """Drehbuch -> (JPEG-Pfade, Alt-Texte)."""
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    folien = dreh["folien"]
    n = len(folien)
    pfade, alts = [], []
    for i, f in enumerate(folien, 1):
        p = out / f"{name}_{i:02d}.jpg"
        rendere_folie(f, i, n, design, kategorie, serie or dreh.get("serie") or "AI workflows, one tip at a time").save(
            p, "JPEG", quality=90, optimize=True)
        pfade.append(p)
        alts.append(alt_text(f, i, n))
    return pfade, alts
