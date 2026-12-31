"""Speak a short test episode: kurz.py <id>. Reads kurzprobe-<id>.json from the draft and stores kurzprobe-<id>.zip there.

Voice, takes and whisper check are those of sprechen.py. The names start with "kurzprobe-" so the stock ignores them.
Prints scene numbers and figures only, never text; what whisper heard goes into werte.json inside the draft ZIP."""
import json, re, sys, tempfile, time, zipfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import sprechen as s
from autopilot import stadt_stimme, stadt_story
# a short episode breaks these three rules on purpose; any other finding stops the run
ERLAUBT = (r"szenen: \d+ Szenen, erwartet ", r"Sprechtext \d+ Woerter, erwartet ", r"szene 1: satz muss mit ")


def lauf(fid, ordner, gh, lade_modelle):
    start = time.time()
    try:
        if not re.fullmatch(r"c\d\d", fid):
            raise SystemExit("ungueltige Folgen-ID")
        name = f"kurzprobe-{fid}.json"
        gh.liste()
        gh.lade([name], ordner)
        folge = json.loads((ordner / name).read_text(encoding="utf-8"))
        offen = [f for f in stadt_story.pruefe_folge(folge) if not any(re.match(m, f) for m in ERLAUBT)]
        if offen or folge["id"] != fid:
            raise SystemExit(f"{fid}: Folge ungueltig, {len(offen)} Befunde; lokal pruefen")
        sprich, hoer = lade_modelle()
        werte, dateien, fehlt = [], [], []
        for nr, sz in enumerate(folge["szenen"], 1):
            t = time.time()
            k = s.szene(nr, folge["serie"], sz, sprich, hoer)
            if k is None:
                fehlt.append(nr)
                continue
            datei = ordner / f"{fid}_{nr:02d}.wav"
            s.schreibe_wav(datei, k["ton"])
            dateien.append(datei)
            werte.append({"szene": nr, "dauer": round(k["dauer"], 3), "woerter_pro_s": round(k["wps"], 2),
                          "streuung": round(k["streuung"], 2), "wortfehler": k["fehler"], "markierung": k["markierung"],
                          "fassungen": k["fassungen"], "rechen_s": round(time.time() - t, 1), "gehoert": k["gehoert"]})
        if fehlt or not werte:
            raise SystemExit(f"{fid} unvollstaendig, Szenen ohne Ton: {fehlt}; kein ZIP")
        paket = ordner / f"kurzprobe-{fid}.zip"
        with zipfile.ZipFile(paket, "w") as z:
            for d in dateien:
                z.write(d, d.name)
            z.writestr("werte.json", json.dumps(werte, indent=1))
            z.writestr("stimme.json", json.dumps({"pruefsumme": stadt_stimme.pruefsumme(folge)}))
        gh.hoch(paket)
        print(f"{fid} fertig: {len(werte)} Szenen, {sum(w['dauer'] for w in werte):.1f} s Ton, "
              f"{sum(w['markierung'] != '' for w in werte)} pruefen, {time.time() - start:.0f} s Rechenzeit", flush=True)
        return 0
    except SystemExit as e:
        print(e, flush=True)
    except Exception as e:                   # no traceback: it may quote the text
        print(f"{fid}: Abbruch {type(e).__name__} in Zeile {e.__traceback__.tb_lineno}", flush=True)
    return 1


if __name__ == "__main__":
    from autopilot.konfig import ROOT
    from autopilot.stadt_vorrat import Gh
    with tempfile.TemporaryDirectory() as tmp:
        sys.exit(lauf(sys.argv[1], Path(tmp), Gh(ROOT), s.modelle))
