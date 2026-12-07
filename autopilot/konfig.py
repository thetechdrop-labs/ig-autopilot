import copy
import os
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent


def _tief(basis, oben):
    """Deep-Merge: dicts rekursiv, alles andere (auch Listen) wird ersetzt."""
    out = copy.deepcopy(basis)
    for k, v in oben.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _tief(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def _mit_overlay(cfg, overlay_pfad):
    """strategie.yaml (nur Whitelist) über cfg legen. Jeder Fehler -> cfg unverändert + Warnung."""
    try:
        p = Path(overlay_pfad)
        if not p.is_file():
            return cfg
        roh = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        if not isinstance(roh, dict):
            raise ValueError("strategie.yaml ist kein Mapping")
        from . import strategie
        sauber, verworfen = strategie.bereinige(roh, cfg)
        for v in verworfen:
            print(f"::warning::strategie.yaml: verworfen: {v}")
        out = _tief(cfg, sauber)
        designs = out.get("designs")
        if isinstance(designs, dict) and isinstance(designs.get("standard"), dict):
            std = designs["standard"]
            if "standard" in cfg.get("designs", {}):
                designs["standard"] = copy.deepcopy(cfg["designs"]["standard"])
            for name, d in designs.items():
                if name != "standard" and isinstance(d, dict):
                    designs[name] = _tief(std, d)   # fehlende Schlüssel vom Standard
        return out
    except Exception as e:  # Overlay darf den Betrieb nie stoppen
        print(f"::warning::strategie.yaml ignoriert ({type(e).__name__}: {e})")
        return cfg


def lade_config(pfad=None, overlay=True):
    """config.yaml; mit overlay=True und ohne IG_OHNE_STRATEGIE=1 liegt strategie.yaml (Whitelist) darüber."""
    with open(pfad or ROOT / "config.yaml", encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}
    if not overlay or os.environ.get("IG_OHNE_STRATEGIE") == "1":
        return cfg
    ov = (Path(pfad).parent if pfad else ROOT) / "strategie.yaml"
    return _mit_overlay(cfg, ov)
