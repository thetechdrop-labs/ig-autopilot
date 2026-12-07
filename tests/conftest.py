import pytest


@pytest.fixture(autouse=True)
def _ohne_strategie(monkeypatch):
    """strategie.yaml (Overlay) beeinflusst Tests nicht; eigene Tests schalten es mit delenv wieder an."""
    monkeypatch.setenv("IG_OHNE_STRATEGIE", "1")
