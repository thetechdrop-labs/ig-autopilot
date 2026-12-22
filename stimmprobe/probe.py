"""Synthesize demo lines with one TTS model on CPU and log seconds per audio second."""
import json, resource, sys, time
from pathlib import Path
import soundfile as sf
import torch

BRUNO = [
    ("In this town, nobody opens a window after the bell rings.", "Low, mysterious storyteller voice. Slow and deliberate, building suspense."),
    ("Last night, mine was already open.", "Quiet and uneasy, almost a whisper, with a heavy pause before the word already."),
    ("I counted the footprints on the floor. They only went in.", "Tense and frightened, breath held, dropping to a whisper on the last sentence."),
    ("Mum, wake up! Somebody is sitting in my chair!", "Panicked child, urgent, voice shaking, fast."),
    ("And he's wearing my scarf.", "Barely audible whisper, chilling, very slow."),
]
EMMA = [
    ("My boyfriend says he's cooking tonight. Of course he is.", "Deadpan British woman, completely fed up, sarcastic, sighing on the last sentence."),
    ("He has used every pan we own. For toast.", "Accusing and exasperated British woman, rising disbelief, then flat and dry on the last two words."),
]
WER_B = "A young boy, about ten, British accent, small warm voice, tells a scary bedtime story with strong suspense. "
WER_E = "A British woman in her late twenties, dry, sarcastic, fed up with her boyfriend. "


def main(modell, aus):
    aus = Path(aus); aus.mkdir(exist_ok=True)
    torch.set_num_threads(4); torch.manual_seed(7)
    t = time.time(); liste = []
    if modell == "chatterbox":
        from chatterbox.tts import ChatterboxTTS
        m = ChatterboxTTS.from_pretrained(device="cpu")
        for ex, cfg in ((0.5, 0.5), (0.8, 0.3)):
            liste += [(f"std_ex{ex}", s, i, lambda s, i, ex=ex, cfg=cfg: (m.generate(s, exaggeration=ex, cfg_weight=cfg).squeeze(0).numpy(), m.sr))
                      for s, i in BRUNO + EMMA]
    else:
        from qwen_tts import Qwen3TTSModel
        art = "CustomVoice" if modell == "qwen_custom" else "VoiceDesign"
        m = Qwen3TTSModel.from_pretrained(f"Qwen/Qwen3-TTS-12Hz-1.7B-{art}", device_map="cpu", dtype=torch.float32)
        if art == "CustomVoice":
            print("speakers", m.get_supported_speakers(), flush=True)
            def eigen(sp):
                def f(s, i):
                    w, sr = m.generate_custom_voice(text=s, language="English", speaker=sp, instruct=i)
                    return w[0], sr
                return f
            for sp in ("Ryan", "Aiden"):
                liste += [(sp, s, i, eigen(sp)) for s, i in BRUNO]
            liste += [("Serena", s, i, eigen("Serena")) for s, i in EMMA]
        else:
            def entwurf(wer):
                def f(s, i):
                    w, sr = m.generate_voice_design(text=s, language="English", instruct=wer + i)
                    return w[0], sr
                return f
            liste += [("junge", s, i, entwurf(WER_B)) for s, i in BRUNO] + [("frau", s, i, entwurf(WER_E)) for s, i in EMMA]
    print(f"load {time.time() - t:.0f} s", flush=True)
    log = []
    for n, (name, satz, regie, f) in enumerate(liste):
        t = time.time()
        try:
            w, sr = f(satz, regie)
        except Exception as e:   # one failing line must not hide the others
            print(f"{name} {n}: {type(e).__name__}: {str(e)[:200]}", flush=True)
            continue
        datei = f"{modell}_{name}_{n:02d}.wav"
        sf.write(aus / datei, w, sr)
        d = len(w) / sr; s = time.time() - t
        log.append({"datei": datei, "satz": satz, "ton_s": round(d, 2), "rechen_s": round(s, 1), "rtf": round(s / d, 1)})
        print(log[-1], flush=True)
    (aus / "log.json").write_text(json.dumps(log, indent=1))
    print("peak GB", round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e6, 1))


main(*sys.argv[1:3])
