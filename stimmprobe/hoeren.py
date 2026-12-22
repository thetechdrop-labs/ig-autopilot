"""Transcribe each clip: finds dropped or invented words."""
import json, sys
from pathlib import Path
from faster_whisper import WhisperModel
aus = Path(sys.argv[1]); log = json.loads((aus / "log.json").read_text()); m = WhisperModel("small.en", device="cpu", compute_type="int8")
for e in log:
    e["gehoert"] = " ".join(s.text.strip() for s in m.transcribe(str(aus / e["datei"]))[0])
    print(e["datei"], "|", e["satz"], "|", e["gehoert"], flush=True)
(aus / "log.json").write_text(json.dumps(log, indent=1))
