"""Gesamtfilm aus den Teilen eines Bogens, nur fuer YouTube: python -m autopilot.stadt_gesamt <id> <id> ...

Eingabe je Teil ist arbeit-pruef-<id>.tar (Film ohne Schrift, Stimme, Segmente), der YouTube-Titel steht in
gesamt-<erste>-<letzte>.titel.json {"yt_titel": ...} im Entwurf (von Hand hochgeladen). Ergebnis: gesamt-<erste>-<letzte>.{json,mp4,jpg,sum}
im Entwurf. Die Namen sind keine Folgen-IDs und kein Zwischenstand: Vorrat, Slot und Aufraeumen sehen sie nie.
Log-Ausgaben sind oeffentlich: nie Titel oder Geschichtentext."""
import argparse
import json
import logging
import math
import os
import re
import subprocess
import sys
import tarfile
import tempfile
import wave
from pathlib import Path

from PIL import Image

from . import reel, stadt_story, stadt_ton, stadt_vorrat, youtube
from .dreid import stadt_config
from .konfig import ROOT, lade_config
from .stadt_story import StadtFehler

MAX_S = 175.0                                   # darueber Abbruch, nie kuerzen
TEILDATEIEN = ("film.mp4", "voice.wav", "segs.json")
_TEIL_WORT = re.compile(r"#part\w*|\bparts?\s*(?:\d+|one|two|three|four|five)\b", re.I)


def name_fuer(ids):
    return f"gesamt-{ids[0]}-{ids[-1]}"


def lade_titel(gh, namen, name, ordner):
    """yt_titel aus <name>.titel.json im Entwurf; sonst StadtFehler, ohne den Titel zu nennen."""
    datei = f"{name}.titel.json"
    if datei not in namen:
        raise StadtFehler(f"{datei} fehlt im Entwurf")
    gh.lade([datei], ordner)
    try:
        roh = json.loads((Path(ordner) / datei).read_text(encoding="utf-8"))["yt_titel"]
    except (OSError, ValueError, KeyError, TypeError):
        raise StadtFehler(f"{datei} ist unlesbar oder ohne yt_titel") from None
    titel = youtube.eigener_titel({"yt_titel": roh})
    if not titel or _TEIL_WORT.search(titel):
        raise StadtFehler(f"{datei}: Titel leer, laenger als 100 Zeichen oder mit Teil-Hinweis")
    return titel


def lade_teil(gh, namen, fid, ordner):
    """{"folge", "segs", "dauer", "film", "voice"} aus dem Pruefpaket, mit gepruefter Pruefsumme; sonst StadtFehler."""
    paket = f"{stadt_vorrat.PRUEF}{fid}.tar"
    if paket not in namen:
        raise StadtFehler(f"{fid}: Pruefpaket fehlt")
    ordner = Path(ordner)
    ordner.mkdir(parents=True, exist_ok=True)
    gh.lade([paket], ordner)
    digest = getattr(gh, "digest", {}).get(paket)
    if digest and digest != "sha256:" + stadt_vorrat._sha(ordner / paket):
        raise StadtFehler(f"{fid}: Pruefsumme des Pakets falsch")
    erlaubt = {f"{fid}.{e}" for e in (*TEILDATEIEN, "film.sum", "json")}
    try:
        with tarfile.open(ordner / paket) as t:
            for m in t.getmembers():   # nur bekannte Namen: kein Pfad aus dem Archiv
                if m.isfile() and m.name in erlaubt:
                    (ordner / m.name).write_bytes(t.extractfile(m).read())
        (ordner / paket).unlink()
        summen = json.loads((ordner / f"{fid}.film.sum").read_text(encoding="utf-8"))
        for e in TEILDATEIEN:
            if stadt_vorrat._sha(ordner / f"{fid}.{e}") != summen[e]:
                raise StadtFehler(f"{fid}: Pruefsumme falsch ({e})")
        d = json.loads((ordner / f"{fid}.segs.json").read_text(encoding="utf-8"))
        folge = stadt_story.lade_folge(ordner / f"{fid}.json")
        if folge["id"] != fid:
            raise StadtFehler(f"{fid}: Folge passt nicht zur ID")
        return {"folge": folge, "segs": d["segs"], "dauer": float(d["dauer"]),
                "film": ordner / f"{fid}.film.mp4", "voice": ordner / f"{fid}.voice.wav"}
    except StadtFehler:
        raise
    except Exception as e:   # Meldungstext kann Geschichtentext enthalten
        raise StadtFehler(f"{fid}: Pruefpaket unvollstaendig oder unlesbar ({type(e).__name__})") from None


def pruefe_reihe(teile):
    """Nur die vollstaendige Reihe eines Bogens, Teil 1 bis n in dieser Reihenfolge."""
    folgen = [t["folge"] for t in teile]
    erste = folgen[0]
    if len(folgen) < 2 or any(
            (f.get("serie"), f.get("bogen"), f.get("teil"), f.get("teile")) != (erste.get("serie"), erste.get("bogen"), n, len(folgen))
            for n, f in enumerate(folgen, 1)):
        raise StadtFehler("Teile sind nicht Teil 1 bis n desselben Bogens")


def kuerze(teil, ohne, fps=reel.FPS):
    """Teil ohne die genannten Szenen (Nummern ab 1): Stuecke, die fuege() wie eigene Teile aneinanderlegt.
    "ab" = erstes Bild im Film, "ton_ab" = Anfang in der Stimme; geschnitten wird nur auf Szenengrenzen."""
    inhalt = [s for s in teil["segs"] if s["art"] != "outro"]
    outro = [s for s in teil["segs"] if s["art"] == "outro"]
    ohne = set(ohne)
    bleibt = [n for n in range(1, len(inhalt) + 1) if n not in ohne]
    if not ohne <= set(range(1, len(inhalt) + 1)) or not bleibt:
        raise StadtFehler(f"{teil['folge']['id']}: auszulassende Szenen gibt es nicht")
    gruppen = []
    for n in bleibt:
        if gruppen and gruppen[-1][-1] == n - 1:
            gruppen[-1].append(n)
        else:
            gruppen.append([n])
    stuecke = []
    for g in gruppen:
        t0, letzte = inhalt[g[0] - 1]["start"], g[-1] == len(inhalt)
        ab = math.ceil(t0 * fps - 1e-6)   # das erste Bild der Szene, nie das letzte der ausgelassenen
        t1 = teil["dauer"] if letzte else inhalt[g[-1]]["start"]
        dauer = t1 - t0 if letzte else (math.ceil(t1 * fps - 1e-6) - ab) / fps
        segs = [{**s, "start": s["start"] - t0, "woerter": [[w, a - t0, b - t0] for w, a, b in s.get("woerter") or []]}
                for s in [inhalt[n - 1] for n in g] + (outro if letzte else [])]
        klaenge = [{**k, "szene": g.index(k["szene"]) + 1} for k in teil["folge"].get("klaenge") or []
                   if isinstance(k, dict) and k.get("szene") in g]
        stuecke.append({**teil, "folge": {**teil["folge"], "klaenge": klaenge}, "segs": segs, "dauer": dauer,
                        "ab": ab, "ton_ab": t0, "ton_bis": None if letzte else t1})
    return stuecke


def fuege(teile, fps=reel.FPS):
    """(Segmente, Klaenge, Bilder je Teil). Ohne Schlusssatz-Segment und was danach kommt; jede Naht liegt auf einem ganzen Bild."""
    segs, klaenge, bilder, vor = [], [], [], 0
    for t in teile:
        outro = next((s for s in t["segs"] if s["art"] == "outro"), None)
        n = int(round((outro["start"] if outro else t["dauer"]) * fps))
        ab, ende, nr = vor / fps, n / fps, len(segs)
        inhalt = [s for s in t["segs"] if s["art"] != "outro"]
        for s in inhalt:
            segs.append({**s, "art": "inhalt" if segs else "intro", "start": s["start"] + ab,
                         "dauer": max(0.0, min(s["dauer"], ende - s["start"])),
                         "woerter": [[w, a + ab, min(b, ende) + ab] for w, a, b in s.get("woerter") or [] if a < ende]})
        for k in t["folge"].get("klaenge") or []:
            if isinstance(k, dict) and type(k.get("szene")) is int and 1 <= k["szene"] <= len(inhalt):
                klaenge.append({**k, "szene": k["szene"] + nr})
        bilder.append(n)
        vor += n
    return segs, klaenge, bilder


def stimme(teile, bilder, ziel, fps=reel.FPS):
    """Stimmen hintereinander, je Teil genau so lang wie seine Bilder (kein Versatz, der sich aufaddiert)."""
    stuecke, sr, vor, pos = [], None, 0, 0
    for t, n in zip(teile, bilder):
        with wave.open(str(t["voice"]), "rb") as w:
            rate, roh = w.getframerate(), w.readframes(w.getnframes())
            if w.getnchannels() != 1 or w.getsampwidth() != 2 or sr not in (None, rate):
                raise StadtFehler("Stimmen haben verschiedene Formate")
        sr, vor = rate, vor + n
        laenge = int(round(vor * sr / fps)) - pos
        pos += laenge
        von, bis = int(round((t.get("ton_ab") or 0) * sr)), t.get("ton_bis")
        roh = roh[von * 2:None if bis is None else int(round(bis * sr)) * 2]   # nichts von den ausgelassenen Saetzen
        stuecke.append(roh[:laenge * 2].ljust(laenge * 2, b"\0"))
    with wave.open(str(ziel), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(b"".join(stuecke))


def _bilder(filme):
    """Alle Bilder aller Teile der Reihe nach, je Teil genau n Stueck."""
    groesse = reel.W * reel.H * 4
    for pfad, n, ab in filme:
        p = subprocess.Popen([reel.ffmpeg_exe(), "-nostdin", "-v", "error", "-i", str(pfad), "-vf",
                              f"fps={reel.FPS},trim=start_frame={ab},setpts=PTS-STARTPTS,scale={reel.W}:{reel.H}", "-frames:v", str(n), "-f", "rawvideo", "-pix_fmt", "rgba", "-"],
                             stdout=subprocess.PIPE)
        try:
            bild = None
            for i in range(n):
                roh = p.stdout.read(groesse)
                if len(roh) == groesse:
                    bild = Image.frombytes("RGBA", (reel.W, reel.H), roh)
                elif bild is None or n - i > 1:   # hoechstens das letzte Bild darf fehlen
                    raise StadtFehler(f"{Path(pfad).name}: Film kuerzer als seine Segmente")
                yield bild
        finally:
            p.stdout.close()
            p.kill()
            p.wait()


def renderer_fuer(folge, segs, dauer, bogen, config, arbeit):
    """reel.StadtRenderer ohne eigene Bildspur (die kommt aus den Filmen) und mit Kopfzeile ohne "PART n OF m"."""
    leer = Path(arbeit) / "leer"
    leer.mkdir(exist_ok=True)
    Image.new("RGB", (8, 8)).save(leer / "f_0000.png")   # DreidRenderer verlangt ein Bild; es wird nie gezeigt
    design = {**(reel.lade_designs(config).get("glow") or {}), "look": "glow"}
    r = reel.StadtRenderer(segs, dauer, leer, reel.FPS, folge, design, tempo=stadt_config(config).get("tempo"))
    r.kopf = reel.stadt_kopfzeile({**folge, "bogen": bogen, "teil": 1, "teile": 2}).split(" \u00b7 PART ")[0]
    return r


def baue(teile, name, arbeit, config):
    """(mp4, cover, Dauer). Bricht ueber MAX_S ab, bevor etwas gerendert wird."""
    arbeit = Path(arbeit)
    segs, klaenge, bilder = fuege(teile)
    dauer = sum(bilder) / reel.FPS
    if dauer > MAX_S:
        raise StadtFehler(f"Gesamtfilm {dauer:.1f} s laenger als {MAX_S:.0f} s: Abbruch")
    erste = teile[0]["folge"]
    folge = {**{k: v for k, v in erste.items() if k not in ("teil", "teile", "schluss", "bogen")}, "id": name, "klaenge": klaenge}
    stimme(teile, bilder, arbeit / "voice.wav")
    bett = stadt_ton.klangbett(folge, segs, dauer, arbeit / "voice.wav", arbeit / "klangbett.wav")
    r = renderer_fuer(folge, segs, dauer, erste.get("bogen"), config, arbeit)
    mp4, cover = arbeit / f"{name}.mp4", arbeit / f"{name}.jpg"
    titelbild = arbeit / "titelbild.png"
    reel.titelbild(teile[0]["film"], titelbild, (teile[0].get("ab") or 0) / reel.FPS + segs[0]["dauer"] / 2)
    with Image.open(titelbild) as im:
        grund = im.convert("RGBA").resize((reel.W, reel.H))
    r._grundbild = lambda t: grund.copy()
    r.cover(cover)
    quelle, akt = _bilder([(t["film"], n, t.get("ab") or 0) for t, n in zip(teile, bilder)]), [-1, None]

    def grundbild(t):
        while akt[0] < int(round(t * reel.FPS)):
            akt[0], akt[1] = akt[0] + 1, next(quelle)
        return akt[1].copy()
    r._grundbild = grundbild
    try:
        laut = stadt_ton.leise_anheben(segs, arbeit / "voice.wav", arbeit / "voice_laut.wav")   # wie bei jeder Folge
        reel.rendere(r, dauer, laut, bett, mp4, bett_fertig=True)
    finally:
        quelle.close()
    fehler = reel.pruefe_ausgabe(mp4, MAX_S)
    if fehler:
        raise StadtFehler("; ".join(fehler))
    return mp4, cover, dauer


def beschreibung(folge):
    """Caption und Hashtags des ersten Teils, ohne Aufforderungen und ohne jeden Hinweis auf Teile."""
    tags = " ".join("#" + str(t).lstrip("#") for t in folge.get("hashtags") or [])
    zeilen = []
    for z in youtube.beschreibung(f"{folge.get('caption') or ''}\n\n{tags}").splitlines():
        if z.startswith("#"):
            zeilen.append(" ".join(_TEIL_WORT.sub("", z).split()))
        else:
            zeilen.append(" ".join(s for s in re.split(r"(?<=[.!?\u2026])\s+", z) if not _TEIL_WORT.search(s)))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(zeilen)).strip()


def lies_ohne(texte, ids):
    """["a02:2,3"] -> {"a02": [2, 3]}"""
    out = {}
    for x in texte or []:
        fid, _, nummern = x.partition(":")
        if fid not in ids or fid in out or not re.fullmatch(r"\d+(,\d+)*", nummern):
            raise StadtFehler("--ohne erwartet <Folgen-ID>:<Szenennummern>")
        out[fid] = [int(n) for n in nummern.split(",")]
    return out


def gesamt(root, env, ids, *, gh=None, ohne=None):
    """Baut den Film und legt ihn im Entwurf ab. ohne = {"a02": [2, 3]} laesst Szenen aus. Rueckgabe (Name, Dauer)."""
    root = Path(root)
    if len(set(ids)) != len(ids) or len(ids) < 2 or not all(stadt_vorrat.ID.fullmatch(i) for i in ids):
        raise StadtFehler("mindestens zwei verschiedene Folgen-IDs noetig")
    gh = gh or stadt_vorrat.Gh(root, env)
    config = lade_config(root / "config.yaml")
    namen, name = gh.liste(), name_fuer(ids)
    with tempfile.TemporaryDirectory() as tmp:
        titel = lade_titel(gh, namen, name, tmp)   # zuerst: ohne Titel wird nichts gebaut
        teile = [lade_teil(gh, namen, fid, Path(tmp) / fid) for fid in ids]
        pruefe_reihe(teile)
        teile = [s for t in teile for s in (kuerze(t, ohne[t["folge"]["id"]]) if (ohne or {}).get(t["folge"]["id"]) else [t])]
        mp4, cover, dauer = baue(teile, name, tmp, config)
        erste = teile[0]["folge"]
        meta, summe = Path(tmp) / f"{name}.json", Path(tmp) / f"{name}.sum"
        meta.write_text(json.dumps({"id": name, "folge": erste["folge"], "teile": list(ids), "yt_titel": titel,
                                    "beschreibung": beschreibung(erste), "dauer": round(dauer, 2)}, ensure_ascii=False), encoding="utf-8")
        summe.write_text(json.dumps({"sha256": stadt_vorrat._sha(mp4), "dauer": round(dauer, 2), "bytes": mp4.stat().st_size}),
                         encoding="utf-8")
        for p in (meta, mp4, cover, summe):   # sum zuletzt
            gh.hoch(p)
    return name, dauer


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m autopilot.stadt_gesamt")
    ap.add_argument("ids", nargs="+", help="Folgen-IDs in Teil-Reihenfolge")
    ap.add_argument("--ohne", action="append", metavar="ID:N,N", help="Szenen eines Teils auslassen, z. B. a02:2,3")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr, format="%(levelname)s %(name)s: %(message)s")
    for leise in ("autopilot.stadt_story", "autopilot.texte"):    # ihre Meldungen koennen Drehbuchtext enthalten
        logging.getLogger(leise).disabled = True
    try:
        name, dauer = gesamt(ROOT, os.environ, a.ids, ohne=lies_ohne(a.ohne, a.ids))
    except StadtFehler as e:
        print(f"::error::StadtFehler: {e}", flush=True)
        return 1
    except Exception as e:
        print(f"::error::Gesamtfilm: {type(e).__name__}", flush=True)
        return 1
    print(f"abgelegt: {name} ({dauer:.2f} s)", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
