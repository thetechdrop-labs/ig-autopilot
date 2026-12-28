"""Speak single sentences again: satz_neu.py <id>:<scene> [takes]. Uploads every take as satzprobe-<id>-<scene>.zip to the draft.
The finished voice is never touched here; the best take is picked by hand. Prints numbers only, never text."""
import json, re, sys, tempfile, zipfile
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from autopilot import stadt_stimme as st, stadt_story
from autopilot.konfig import ROOT
from autopilot.stadt_vorrat import Gh

fid, nr = re.fullmatch(r"([abcdekr]\d{2,}):(\d{1,2})", sys.argv[1]).groups()
nr, anzahl = int(nr), int(sys.argv[2]) if len(sys.argv) > 2 else 10
with tempfile.TemporaryDirectory() as t:
    t, gh = Path(t), Gh(ROOT)
    gh.liste()
    gh.lade([f"{fid}.json"], t)
    folge = stadt_story.lade_folge(t / f"{fid}.json")
    sz = folge["szenen"][nr - 1]
    satz, regie = " ".join(sz["satz"].split()), st.anweisung(folge["serie"], sz.get("vortrag") or {})
    sprich, hoer = st.modelle()
    paket = t / f"satzprobe-{fid}-{nr:02d}.zip"
    werte = []
    with zipfile.ZipFile(paket, "w") as z:
        for n in range(anzahl):
            try:
                roh, sr = sprich(satz, st.SPRECHER[folge["serie"]], regie, 9000 + nr * 100 + n)   # new seeds
                x = st.kuerze(np.asarray(roh, np.float32))
                gehoert, vorlauf = hoer(x)
                k = {"nr": n, "dauer": round(len(x) / st.SR, 2), "wps": round(len(st.woerter(satz)) * st.SR / len(x), 2),
                     "streuung": round(st.streuung(x), 1), "fehler": st.fehler(satz, gehoert), "vorlauf": round(vorlauf, 2)}
                st.schreibe_wav(t / f"{n:02d}.wav", x)
                z.write(t / f"{n:02d}.wav", f"{n:02d}.wav")
                werte.append(k)
                print(k, flush=True)
            except Exception as e:   # type only, the message could quote the text
                print(n, type(e).__name__, flush=True)
        z.writestr("werte.json", json.dumps(werte))
    gh.hoch(paket)
