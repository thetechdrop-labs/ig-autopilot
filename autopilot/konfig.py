from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent


def lade_config(pfad=None):
    with open(pfad or ROOT / "config.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}
