"""Schnittstelle zu Teil 2 (Texte, Karussell, Reel). Hier nur Platzhalter und Beispiel."""
import logging
import os
import struct
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from datetime import datetime, timezone

from . import optimierung, pruefen, reel, texte
from .konfig import ROOT

log = logging.getLogger(__name__)


@dataclass
class Post:
    art: str                 # "karussell" | "reel"
    hook: str
    caption: str             # fertige Caption inkl. Hashtags
    medien: list             # Karussell: JPEG-Pfade; Reel: [MP4-Pfad]
    alt_texte: list = field(default_factory=list)
    cover: object = None     # optional JPEG für Reel
    ai_generated: bool = False
    stil: object = None      # Reel: "A" | "B"
    thema_id: object = None
    stimme: object = None
    hook_art: object = None
    saeule: object = None
    dauer: object = None


def _reels(log_pfade):
    out = []
    for p in log_pfade:
        out += [e for e in pruefen.lese_log(p) if e.get("art") == "reel" and not e.get("fehler")]
    return out


def waehle_stil(config, eintraege):
    """Stil des nächsten Reels: stile[Anzahl bisheriger Reels % Anzahl Stile]."""
    stile = config.get("stile") or list(texte.STILE)
    return stile[len(eintraege) % len(stile)]


def waehle_varianten(config, n):
    """(stil, stimme, hook_art) für das n-te Reel. Zyklen 3/4/4 mit Hook-Wechsel alle 2 Reels: nicht gekoppelt."""
    stile = config.get("stile") or list(texte.STILE)
    stimmen = config.get("stimmen") or [config.get("stimme", "am_adam")]
    arten = list(texte.HOOK_ARTEN)
    return stile[n % len(stile)], stimmen[n % len(stimmen)], arten[(n // 2) % len(arten)]


def waehle_varianten_leistung(config, n, insights, datum=None):
    """Wie waehle_varianten, aber leistungsabhängig (optimierung.waehle), sobald genug Insights vorliegen."""
    datum = datum or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    stile = config.get("stile") or list(texte.STILE)
    stimmen = config.get("stimmen") or [config.get("stimme", "am_adam")]
    arten = list(texte.HOOK_ARTEN)
    # Hook-Art wechselt im Zyklus alle 2 Reels: Zyklusposition als n übergeben
    return (optimierung.waehle("stil", stile, n, insights, config, datum, n),
            optimierung.waehle("stimme", stimmen, n, insights, config, datum, n),
            optimierung.waehle("hook_art", arten, n // 2, insights, config, datum, n))


def waehle_thema(themen, eintraege):
    """Am seltensten benutztes Thema (Reihenfolge der Datei bei Gleichstand)."""
    n = Counter(e.get("thema") for e in eintraege)
    return min(themen, key=lambda t: n[t["id"]])


def erzeuge_post(art, config, root=ROOT, env=None, log_pfade=(), stil=None, outdir=None, client=None):
    """Reel: Thema + Stil wählen, Drehbuch (Claude oder Beispiel), Video + Titelbild rendern."""
    if art != "reel":
        raise NotImplementedError("Nur Reels (Plan-Änderung 2026-12-07); Karussell nur per --beispiel")
    env = os.environ if env is None else env
    eintraege = _reels(log_pfade)
    n = len(eintraege)
    try:  # nie ein Post-Ausfall wegen insights.jsonl: sonst bisherige Rotation
        insights = optimierung.lade_insights(Path(root) / "log" / "insights.jsonl")
        v_stil, stimme, hook_art = waehle_varianten_leistung(config, n, insights)
    except Exception as e:
        log.warning("Leistungs-Rotation nicht möglich (%s): bisherige Rotation", type(e).__name__)
        v_stil, stimme, hook_art = waehle_varianten(config, n)
    stil = stil or v_stil
    config = dict(config, stimme=stimme)
    nische, themen = texte.lade_themen(Path(root) / "themen.json")
    thema = waehle_thema(themen, eintraege)
    dreh = texte.erzeuge_drehbuch(stil, thema, config, env, client=client, nische=nische, root=root, hook_art=hook_art)
    dreh.setdefault("handle", config.get("handle"))
    dreh.setdefault("kategorie", texte.KATEGORIE.get(thema.get("saeule"), "AI workflows"))
    out = Path(outdir or Path(root) / "out" / "reel")
    video, cover, info = reel.erzeuge_reel(dreh, out, config, env, name=f"reel_{stil}_{thema['id']}",
                                           datum_index=len(eintraege), root=root)
    log.info("Reel %s (%s): %.1fs, Hintergrund %s", stil, thema["id"], info["dauer"], info["hintergrund"])
    return Post("reel", dreh["hook"], texte.caption_text(dreh), [video], cover=cover,
                ai_generated=bool(config.get("ai_kennzeichnung", True)), stil=stil, thema_id=thema["id"],
                stimme=stimme, hook_art=hook_art, saeule=thema.get("saeule"), dauer=round(info["dauer"], 1))


def _dummy_jpeg(pfad, w, h):
    sof = b"\xff\xc0" + struct.pack(">HBHHB", 11, 8, h, w, 1) + b"\x01\x11\x00"
    Path(pfad).write_bytes(b"\xff\xd8\xff\xe0" + struct.pack(">H", 2) + sof + b"\xff\xd9")


def beispiel_post(art, outdir):
    """Dummy-Dateien mit gültigen Kopfbytes (kein echtes Bild/Video)."""
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    caption = "Beispiel-Caption ohne Werbung.\n\n#beispiel #test #dryrun #autopilot #demo"
    if art == "reel":
        v = out / "beispiel.mp4"
        v.write_bytes(b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom")
        return Post("reel", "Beispiel-Hook Reel", caption, [v])
    pfade = []
    for i in range(3):
        p = out / f"folie{i + 1}.jpg"
        _dummy_jpeg(p, 1080, 1350)
        pfade.append(p)
    return Post("karussell", "Beispiel-Hook Karussell", caption, pfade, ["Folie"] * 3)
