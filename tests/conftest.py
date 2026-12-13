import pytest


@pytest.fixture(autouse=True)
def _ohne_strategie(monkeypatch):
    """strategie.yaml (Overlay) beeinflusst Tests nicht; eigene Tests schalten es mit delenv wieder an."""
    monkeypatch.setenv("IG_OHNE_STRATEGIE", "1")


@pytest.fixture
def feste_themen(monkeypatch):
    """Entkoppelt von der echten themen.json und log/insights.jsonl (die sich per Actions-Lauf ändern, z. B. v2-Themen)."""
    from autopilot import optimierung, texte
    themen = [{"id": f"t{i}", "saeule": s, "thema": f"Thema {i}", "fakten": f"Fakt {i}."}
              for i, s in enumerate(["tools", "claude", "prompt", "tools", "claude", "prompt"], 1)]
    monkeypatch.setattr(texte, "lade_themen", lambda pfad=None: ("Nische", themen))
    monkeypatch.setattr(optimierung, "lade_insights", lambda pfad=None: [])
    return themen


@pytest.fixture(autouse=True)
def _ohne_github_trends(monkeypatch):
    """Kein echter GitHub-Aufruf in Tests (echte config.yaml hat trends.an); eigene Tests setzen trends_modul neu."""
    import types
    from autopilot import themen_auffuellen
    monkeypatch.setattr(themen_auffuellen, "trends_modul", types.SimpleNamespace(sammle=lambda *a, **k: []))

