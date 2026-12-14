from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from autopilot import texte
from .fakes import system_text

ROOT = Path(__file__).resolve().parent.parent
CFG = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))


def test_config_massnahmen():
    assert CFG["inhalt"]["hook_arten"] == ["zahl", "ergebnis", "fehler"]
    assert CFG["optimierung"]["ausnutzen"] == 0.3 and CFG["optimierung"]["min_posts"] == 10
    assert "dan_navaigate" not in CFG["konkurrenz"]["handles"]


def test_gate_minimum_65():
    assert texte.GATE_MINIMUM == 6.5 and texte._gate_werte({})[1] == 6.5


def _client(stop_reason):
    c = SimpleNamespace(aufrufe=[])
    c.messages = c

    def create(**kw):
        c.aufrufe.append(kw)
        return SimpleNamespace(stop_reason=stop_reason, content=[SimpleNamespace(type="text", text='{"a": ')])
    c.create = create
    return c


def test_max_tokens_klare_fehlermeldung(tmp_path):
    c = _client("max_tokens")
    with pytest.raises(ValueError, match="abgeschnitten"):
        texte._anfrage(c, "m", "sys", "user", root=tmp_path)
    assert c.aufrufe[0]["max_tokens"] == texte.MAX_TOKENS_DREHBUCH >= 8000
    assert "Schreibe keinen Text vor dem Aufruf" in system_text(c.aufrufe[0]["system"])


def test_end_turn_unveraendert(tmp_path):
    assert texte._anfrage(_client("end_turn"), "m", "s", "u", root=tmp_path) == '{"a": '
