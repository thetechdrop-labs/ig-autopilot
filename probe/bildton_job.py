#!/usr/bin/env python3
"""Baut lokal aus Drehbuch und Wortzeiten den Blender-Auftrag fuer den ganzen Film, ohne einen gesprochenen Satz: probe/job.json, probe/plan.json.

python probe/bildton_job.py --drehbuch d.json --zeiten z.json --stimme s.wav --von-s 31.38 --bis-s 51.84 --schritt 6 --teile 3"""
import argparse
import json
import math
import sys
import wave
from pathlib import Path

HIER = Path(__file__).resolve().parent
sys.path[:0] = [str(HIER.parent), str(HIER.parent / "autopilot" / "dreid_blender")]
from autopilot import dreid, reel  # noqa: E402
from autopilot.konfig import lade_config  # noqa: E402

PLATZHALTER = "Placeholder."
SZENE_FELDER = ("set", "zeit", "figuren", "menge", "requisiten", "starr", "blinzelt", "aufschrift", "kamera", "sprecher", "wetter", "handlungen",
                "reihen", "alle_laternen", "leerer_tisch", "ohne_tuch",
                "viele", "offen", "weit", "lichter_aus", "nummer_dann", "reihe", "zuletzt", "auf", "im_bett", "umriss", "laterne_aus", "einsam", "hinter_sofa", "naeher", "dahinter", "stil", "bewegung", "vorn", "klasse", "klasse_art", "klasse_t0", "augen_auf", "klasse_grau", "turm", "wanduhr", "blatt", "turm_bild",
                "puppe", "puppen", "scheuche", "bus_stop", "an_haltestelle", "glas", "etiketten", "glas_hell", "teller")


def segmente(folge, zeiten):
    """Segmente wie in reel.erzeuge_reel, Zeiten aus der fertigen Stimme."""
    segs = reel.stadt_segmente(folge)
    if len(segs) != len(zeiten):
        raise SystemExit(f"{len(segs)} Szenen, aber Zeiten fuer {len(zeiten)}")
    return [{**s, "start": z["start"], "dauer": z["dauer"], "woerter": z["woerter"]} for s, z in zip(segs, zeiten)]


def wav_dauer(pfad):
    with wave.open(str(pfad)) as w:
        return w.getnframes() / w.getframerate()


def baue_job(folge, zeiten, stimme, config):
    """Auftrag mit den Werten der Produktion (dreid.job_aus)."""
    cfg = dreid.stadt_config(config)
    return dreid.job_aus("stadt", segmente(folge, zeiten), wav_dauer(stimme), stimme, {}, cfg, "bilder", cfg["engine"], folge)


def oeffentlich(job, ohne=()):
    """Nur, was Blender braucht: keine Saetze, keine Woerter, kein Titel, keine Pfade. Szenen in `ohne` (Nummern ab 1) auch ohne Schildtext:
    sie werden nicht gerendert, ihre Bilder kommen aus dem fertigen Film."""
    out = {k: v for k, v in job.items() if k not in ("titel", "font", "font_mono", "segs")}
    out.update(titel="", font="assets/fonts/Inter.ttf", font_mono="")
    out["segs"] = [{"art": s["art"], "bild": "", "sprech": "", "start": s["start"], "dauer": s["dauer"], "woerter": [["w", a, b] for _, a, b in s["woerter"]],
                    "szene": {"satz": PLATZHALTER, **{k: s["szene"][k] for k in SZENE_FELDER if k in s["szene"]}} if s["szene"] else None}
                   for s in job["segs"]]
    for n in ohne:
        szene = out["segs"][n - 1]["szene"]
        szene.pop("aufschrift", None)
        if "board" in szene.get("requisiten", ()):   # ohne Text ist die Tafel kein gueltiger Auftrag
            szene["aufschrift"] = {"board": PLATZHALTER}
    return out


def bildbereich(von_s, bis_s, fps):
    """Erstes und letztes Bild, dessen Zeit in [von_s, bis_s) liegt."""
    return math.ceil(von_s * fps - 1e-6), math.ceil(bis_s * fps - 1e-6) - 1


def szenenbilder(z, fps):
    """Erstes und letztes Bild einer Szene."""
    return bildbereich(z["start"], z["start"] + z["dauer"], fps)


def tabelle(folge, zeiten, job):
    import stadt
    _, einst = stadt.regie(json.loads(json.dumps(job)))
    zeilen = ["| Szene | Handlung | Wort | Wortzeit | t0 | t1 | Einstellungen der Szene |", "|---|---|---|---|---|---|---|"]
    for i, (s, z, seg) in enumerate(zip(folge["szenen"], zeiten, job["segs"])):
        schnitte = " / ".join(f"{e['t0']:.2f}-{e['t1']:.2f}" for e in einst if e["szene"] == i)
        kern = {dreid._wort_kern(w[0]): w for w in reversed(z["woerter"])}
        for h, n in zip(s.get("handlungen") or [], seg["szene"].get("handlungen") or []):
            w = kern[dreid._wort_kern(h["wort"])]
            zeilen.append(f"| {i + 1} | {h['art']} | {h['wort']} | {w[1]:.2f}-{w[2]:.2f} | {n['t0']:.2f} | {n['t1']:.2f} | {schnitte} |")
        for name, t in seg["szene"].get("reihen") or []:
            w = kern[dreid._wort_kern(name)]
            zeilen.append(f"| {i + 1} | Reihe | {name} | {w[1]:.2f}-{w[2]:.2f} | {t:.2f} | | {schnitte} |")
    return "\n".join(zeilen)


def main():
    ap = argparse.ArgumentParser()
    for k in ("drehbuch", "zeiten", "stimme"):
        ap.add_argument("--" + k, required=True)
    ap.add_argument("--von-s", type=float, default=31.38)
    ap.add_argument("--bis-s", type=float, default=51.84)
    ap.add_argument("--schritt", type=int, default=6)
    ap.add_argument("--teile", type=int, default=3)
    ap.add_argument("--ohne", type=int, nargs="*", default=[], help="unveraenderte Szenen (Nummer ab 1), Bilder aus dem fertigen Film")
    ap.add_argument("--optik", action="store_true", help="Schalter stadt.optik im Auftrag einschalten")
    a = ap.parse_args()
    folge, zeiten = (json.loads(Path(p).read_text(encoding="utf-8")) for p in (a.drehbuch, a.zeiten))
    job = baue_job(folge, zeiten, a.stimme, lade_config())
    if a.optik:   # nur im Probeauftrag, config.yaml bleibt aus
        job["optik"] = {"tonwert": True, "licht": True, "nah": True}
    von, bis = bildbereich(a.von_s, a.bis_s, job["fps"])
    text = json.dumps(oeffentlich(job, a.ohne), ensure_ascii=False)
    luecken = [list(szenenbilder(zeiten[n - 1], job["fps"])) for n in a.ohne]
    for s in folge["szenen"]:
        if s["satz"] in text:
            raise SystemExit("Abbruch: ein Satz steht noch im oeffentlichen Auftrag")
    (HIER / "job.json").write_text(text + "\n", encoding="utf-8")
    (HIER / "plan.json").write_text(json.dumps({"von": von, "bis": bis, "schritt": a.schritt, "teile": a.teile, "ohne": luecken}) + "\n", encoding="utf-8")
    print(tabelle(folge, zeiten, job))
    print(f"Bilder {von} bis {bis}, jedes {a.schritt}., {a.teile} Teile")


if __name__ == "__main__":
    main()
