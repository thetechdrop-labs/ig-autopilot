"""Learned rules (Playbook), Format-Anteile und Gate-Kalibrierung der Strategie. Playbook nur als Fixture."""
import json
from types import SimpleNamespace

import pytest
import yaml

from autopilot import strategie as st

KOPF = "# Playbook\n\n## 1. Hard limits\n- H1 keine Links\n\n"
FUSS = "\n## Anhang\n- bleibt\n"
KOMMENTAR = "<!-- Nur Strategie pflegt das. -->\n"
PB = KOPF + "## Learned rules\n" + KOMMENTAR + FUSS
BASIS = {"sperrwoerter": ["rabatt"], "optimierung": {"min_posts": 6}, "slots_utc": ["08:10"], "stimmen": ["a"],
         "format_anteile": {"reel": {"R1": 0.5, "R2": 0.3, "R3": 0.2, "R4": 0}, "karussell": {"C1": 0.6, "C2": 0.4}}}


def _p(fmt, reach, i, **kw):
    z = {"media_id": f"{fmt}{i}", "datum": "2026-12-01", "art": "reel", "format": fmt, "hook_art": None,
         "reach": reach, "saved": 0, "shares": 0, "gate_note": None}
    z.update(kw)
    return z


def _posten(n1=6, n2=6, r1=200, r2=100):
    return [_p("R1", r1, i) for i in range(n1)] + [_p("R2", r2, i) for i in range(n2)]


def _regel(text="Open with the concrete result.", **kw):
    r = {"regel": text, "dimension": "format", "wert": "R1", "vergleich": "R2", "kennzahl": "reach"}
    r.update(kw)
    return r


def test_nur_abschnitt_wird_geaendert_rest_bytegleich():
    neu, ok, nein = st.aktualisiere_regeln(PB, [_regel()], [], _posten(), "2026-12-13")
    assert len(ok) == 1 and not nein
    g = st._abschnitt_grenzen(neu)
    assert neu.startswith(KOPF + "## Learned rules\n" + KOMMENTAR)
    assert neu.endswith(FUSS)
    assert neu.count("\n- ") == PB.count("\n- ") + 1
    assert "Open with the concrete result." in neu[g[0]:g[1]]
    assert "(n=6/6, reach-Median 200 vs 100, 2026-12-13)" in neu
    # zweiter Lauf behält Kommentar und erste Regel
    neu2, _, _ = st.aktualisiere_regeln(neu, [_regel("Name the tool in the first second.")], [], _posten(), "2026-12-20")
    assert neu2.startswith(KOPF) and neu2.endswith(FUSS) and len(st.lese_regeln(neu2)) == 2


def test_abschnitt_am_dateiende_und_fehlend():
    pb = KOPF + "## Learned rules\n" + KOMMENTAR
    neu, ok, _ = st.aktualisiere_regeln(pb, [_regel()], [], _posten(), "2026-12-13")
    assert neu.startswith(pb) and ok
    ohne = KOPF
    assert st.aktualisiere_regeln(ohne, [_regel()], [], _posten(), "2026-12-13") == (ohne, [], [
        "Playbook ohne Abschnitt Learned rules"])


def test_beleg_n_und_median():
    for posten in (_posten(n1=5), _posten(n2=5), _posten(r1=100, r2=100), _posten(r1=50)):
        neu, ok, nein = st.aktualisiere_regeln(PB, [_regel()], [], posten, "2026-12-13")
        assert neu == PB and not ok and nein
    # unbekannte Dimension / gleicher Wert / Kennzahl
    for bad in (_regel(dimension="zufall"), _regel(vergleich="R1"), _regel(kennzahl="likes")):
        assert st.aktualisiere_regeln(PB, [bad], [], _posten(), "2026-12-13")[0] == PB


@pytest.mark.parametrize("text", ["Rabatt Hook nutzen", "see example.com now", "Politik Hooks nutzen", "Ask adult tools",
                                  "Tag @someone", "Wahl Tipps", "x" * 190, "Use 18+ content"])
def test_ablehnung_sperrwort_url_tabu_laenge(text):
    neu, ok, nein = st.aktualisiere_regeln(PB, [_regel(text)], [], _posten(), "2026-12-13", ["rabatt"])
    assert neu == PB and not ok and nein


def test_max_zwei_neu_pro_woche_und_max_15():
    reg = [_regel(f"Rule number {i} about hooks.") for i in range(4)]
    neu, ok, nein = st.aktualisiere_regeln(PB, reg, [], _posten(), "2026-12-13")
    assert len(st.lese_regeln(neu)) == 2 and sum("Wochenlimit" in x for x in nein) == 2
    voll = st.setze_regeln(PB, [f"alt {i}" for i in range(15)])
    neu, ok, nein = st.aktualisiere_regeln(voll, [_regel()], [], _posten(), "2026-12-13")
    assert neu == voll and any("voll" in x for x in nein)
    # Streichen schafft Platz, höchstens 2
    neu, ok, nein = st.aktualisiere_regeln(voll, [_regel()], [1, 2, 3], _posten(), "2026-12-13")
    regeln = st.lese_regeln(neu)
    assert len(regeln) == 14 and any("Streichung 1" in x or "Streichung 2" in x for x in nein)


def test_doppelte_regel_nein():
    neu, _, _ = st.aktualisiere_regeln(PB, [_regel()], [], _posten(), "2026-12-13")
    neu2, ok, nein = st.aktualisiere_regeln(neu, [_regel()], [], _posten(), "2026-12-13")
    assert neu2 == neu and any("doppelt" in x for x in nein)


def test_rollback_playbook():
    neu, _, _ = st.aktualisiere_regeln(PB, [_regel()], [], _posten(), "2026-12-13")

    def git(args):
        if args[0] == "log":
            assert args[-1] == "content/playbook.md"
            return "abc|2026-12-14T05:00:00+00:00|strategie\n"
        assert args == ["show", "abc^:content/playbook.md"]
        return PB
    assert st.rollback_playbook(neu, "2026-12-21", git) == PB
    assert st.rollback_playbook(PB, "2026-12-21", git) is None         # nichts zurückzurollen
    assert st.rollback_playbook(neu, "2026-12-21", lambda a: "") is None  # keine Änderung letzte Woche


# ---------- Format-Anteile ----------

def _fa(**kw):
    return {"reel": {"R1": 0.6, "R2": 0.2, "R3": 0.2, "R4": 0}} if not kw else kw


def test_format_anteile_whitelist():
    s, v = st.bereinige({"format_anteile": _fa()}, BASIS)
    assert s == {"format_anteile": _fa()} and not v
    for bad in ({"reel": {"R1": 0.9, "R2": 0.1, "R3": 0.0, "R4": 0}}, {"reel": {"R1": 0.5, "R2": 0.3}},
                {"reel": {"R1": 0.5, "R2": 0.3, "R3": 0.3, "R4": 0}}, {"foto": {"X": 1}}, {"reel": {"R1": "a", "R2": 0.3, "R3": 0.2}}):
        assert st.bereinige({"format_anteile": bad}, BASIS)[0] == {}, bad
    assert st.bereinige({"karussell": {"an": True}}, BASIS)[0] == {}   # bleibt verboten


def test_format_anteile_verschiebung():
    ov = {}
    neu, ok, nein = st.wende_format_an(_fa(), ov, BASIS, _posten(), 6)
    assert ok and neu["format_anteile"] == _fa() and ov == {}
    # Schritt zu groß
    assert st.wende_format_an({"reel": {"R1": 0.7, "R2": 0.1, "R3": 0.2, "R4": 0}}, ov, BASIS, _posten(), 6)[1] is None
    # falsche Richtung (R2 schwächer, bekommt mehr)
    r = st.wende_format_an({"reel": {"R1": 0.4, "R2": 0.4, "R3": 0.2, "R4": 0}}, ov, BASIS, _posten(), 6)
    assert r[1] is None and "nicht belegt" in r[2][0]
    # zu wenig Daten
    assert st.wende_format_an(_fa(), ov, BASIS, _posten(n1=3), 6)[1] is None
    # ohne Ausgangsanteile in config
    r = st.wende_format_an(_fa(), ov, {}, _posten(), 6)
    assert r[1] is None


# ---------- Gate-Kalibrierung ----------

def _gate_posten(paare):
    return [_p("R1", reach, i, gate_note=note, shares=sh) for i, (note, reach, sh) in enumerate(paare)]


NAH_NULL = [(7.0, 100, 5), (8.0, 100, 1), (7.5, 100, 9), (7.5, 100, 5), (8.0, 100, 9), (7.0, 100, 1),
            (7.8, 100, 5), (7.2, 100, 5), (7.6, 100, 5), (7.4, 100, 5)]
# reach konstant -> r None; deshalb echte Streuung unten
def _nahe_null():
    note = [7.0, 8.0, 7.5, 8.5, 7.0, 8.0, 7.5, 8.5, 7.0, 8.0, 7.5, 8.5]
    reach = [100, 300, 200, 100, 300, 200, 100, 300, 200, 100, 300, 200]
    shares = [5, 3, 4, 5, 3, 4, 5, 3, 4, 5, 3, 4]
    return _gate_posten(list(zip(note, reach, shares)))


def test_gate_korrelation_und_regel_nahe_null():
    posten = _nahe_null()
    k = st.gate_korrelation(posten)
    assert k["n"] == 12 and abs(k["r_reach"]) < 0.15 and abs(k["r_shares"]) < 0.15
    zeile = st.gate_regel(posten, "2026-12-06")
    assert zeile.startswith("Gate calibration:") and len(zeile) <= 200
    assert st.pruefe_text(zeile) == []
    assert st.gate_regel(posten, "2026-12-13") is None          # nur 1. Lauf im Monat
    assert st.gate_regel(posten[:5], "2026-12-06") is None       # zu wenig n


def test_gate_starke_korrelation_keine_regel():
    note = [6, 6.5, 7, 7.5, 8, 8.5, 9, 9.5, 7, 8]
    posten = _gate_posten([(n, int(n * 100), int(n)) for n in note])
    assert st.gate_regel(posten, "2026-12-06") is None


# ---------- lauf: Eingänge ----------

class Fake:
    def __init__(self, antwort):
        self.aufrufe, self.messages, self._a = 0, self, antwort

    def create(self, **kw):
        self.aufrufe += 1
        b = SimpleNamespace(type="tool_use", input=self._a)
        return SimpleNamespace(content=[b], usage=SimpleNamespace(input_tokens=1, output_tokens=1))


def _repo(tmp_path, mit_outlier=True, mit_playbook=True):
    (tmp_path / "log").mkdir()
    (tmp_path / "content").mkdir()
    posts, ins = [], []
    for fmt, reach in (("R1", 200), ("R2", 100)):
        for i in range(6):
            mid = f"{fmt}{i}"
            posts.append({"datum": "2026-12-03", "media_id": mid, "art": "reel", "format": fmt})
            ins.append({"typ": "media", "media_id": mid, "post_datum": "2026-12-03", "format": fmt,
                        "metriken": {"reach": reach, "saved": 1, "shares": 1}})
    for n, z in (("posts", posts), ("insights", ins)):
        (tmp_path / "log" / f"{n}.jsonl").write_text("".join(json.dumps(x) + "\n" for x in z), encoding="utf-8")
    (tmp_path / "strategie.yaml").write_text("{}\n")
    if mit_playbook:
        (tmp_path / "content" / "playbook.md").write_text(PB, encoding="utf-8")
    if mit_outlier:
        (tmp_path / "log" / "outlier.jsonl").write_text(json.dumps(
            {"format": "R1", "metrik": "sends_reach", "faktor": 3.4, "klasse": "outlier", "n": 12}) + "\n")


ANTWORT = {"aenderungen": [], "fazit_vorwoche": "ok", "regeln": [_regel()],
           "format_anteile": {"reel": {"R1": 0.6, "R2": 0.2, "R3": 0.2, "R4": 0}}}


def test_lauf_schreibt_regel_format_und_playbook(tmp_path):
    _repo(tmp_path)
    assert st.lauf(BASIS, tmp_path, "2026-12-14", {}, client=Fake(ANTWORT), ausgabe=lambda x: None,
                   git=lambda a: "") == "geaendert"
    pb = (tmp_path / "content" / "playbook.md").read_text(encoding="utf-8")
    assert pb.startswith(KOPF) and pb.endswith(FUSS) and len(st.lese_regeln(pb)) == 1
    assert yaml.safe_load((tmp_path / "strategie.yaml").read_text())["format_anteile"]["reel"]["R1"] == 0.6


def test_lauf_ohne_outlier_datei_keine_regel_aber_hinweis(tmp_path):
    _repo(tmp_path, mit_outlier=False)
    st.lauf(BASIS, tmp_path, "2026-12-14", {}, client=Fake(ANTWORT), ausgabe=lambda x: None, git=lambda a: "")
    assert (tmp_path / "content" / "playbook.md").read_text(encoding="utf-8") == PB
    assert "outlier.jsonl fehlt" in (tmp_path / "log" / "strategie.md").read_text(encoding="utf-8")


def test_lauf_ohne_playbook(tmp_path):
    _repo(tmp_path, mit_playbook=False)
    st.lauf(BASIS, tmp_path, "2026-12-14", {}, client=Fake(ANTWORT), ausgabe=lambda x: None, git=lambda a: "")
    assert not (tmp_path / "content" / "playbook.md").exists()


def test_lauf_dry_run_schreibt_playbook_nicht(tmp_path):
    _repo(tmp_path)
    st.lauf(BASIS, tmp_path, "2026-12-14", {}, client=Fake(ANTWORT), dry_run=True, ausgabe=lambda x: None,
            git=lambda a: "")
    assert (tmp_path / "content" / "playbook.md").read_text(encoding="utf-8") == PB


def test_lade_lernen_tolerant(tmp_path):
    (tmp_path / "log").mkdir()
    assert st.lade_lernen(tmp_path) is None
    (tmp_path / "log" / "outlier.jsonl").write_text('kaputt\n{"format":"R1","faktor":3.1,"x":[1]}\n[1]\n')
    assert st.lade_lernen(tmp_path) == {"outlier": [{"format": "R1", "faktor": 3.1}]}


def test_konkurrenz_vorbild_kein_beleg():
    # Regel ohne eigene Daten (Dimension nur aus Fremdquelle) wird verworfen
    r = _regel(dimension="hook_art", wert="frage", vergleich="liste")
    assert st.aktualisiere_regeln(PB, [r], [], _posten(), "2026-12-13")[0] == PB


# ---------- Schnittstellen zwischen Paketen ----------
def test_ende_zu_ende_format_anteile_overlay_in_waehle_format(tmp_path, monkeypatch):
    import shutil
    from pathlib import Path
    from autopilot import konfig, texte
    root = Path(konfig.ROOT)
    shutil.copy(root / "config.yaml", tmp_path / "config.yaml")
    cfg = konfig.lade_config(tmp_path / "config.yaml")   # ohne strategie.yaml: Ausgangswerte
    assert abs(sum(cfg["format_anteile"]["reel"].values()) - 1) < 0.01 and cfg["format_anteile"]["reel"]["R3"] == 0
    woche = [texte.waehle_format(cfg, "karussell", datum=f"2026-12-{7 + i:02d}") for i in range(7)]
    assert woche.count("C1") == 4 and woche.count("C2") == 3
    vor = [texte.waehle_format(cfg, "reel", n) for n in range(80)]
    assert vor.count("R1") == 28 and vor.count("R2") == 24 and vor.count("R4") == 28   # R4 ab 09.12.
    _repo(tmp_path)
    cfg["optimierung"] = {**cfg["optimierung"], "min_posts": 6}   # Fixture hat 6 Posts je Format (Produktiv-Config: 10)
    antwort = {"aenderungen": [], "fazit_vorwoche": "ok", "regeln": [],
               "format_anteile": {"reel": {"R1": 0.4, "R2": 0.25, "R3": 0, "R4": 0.35}}}
    assert st.lauf(cfg, tmp_path, "2026-12-14", {}, client=Fake(antwort), ausgabe=lambda x: None,
                   git=lambda a: "") == "geaendert"
    monkeypatch.delenv("IG_OHNE_STRATEGIE")   # conftest schaltet das Overlay sonst ab
    neu = konfig.lade_config(tmp_path / "config.yaml")   # Overlay strategie.yaml daneben
    assert neu["format_anteile"]["reel"] == {"R1": 0.4, "R2": 0.25, "R3": 0, "R4": 0.35}
    assert neu["format_anteile"]["karussell"] == cfg["format_anteile"]["karussell"]
    reels = [texte.waehle_format(neu, "reel", n) for n in range(20)]
    assert reels.count("R1") == 8 and reels.count("R2") == 5 and reels.count("R4") == 7 and "R3" not in reels


def test_run_logeintrag_wird_von_strategie_gelesen(tmp_path, monkeypatch):
    import shutil
    from pathlib import Path
    from autopilot import erzeugen, konfig, run
    root = Path(konfig.ROOT)
    shutil.copy(root / "config.yaml", tmp_path / "config.yaml")
    echt = erzeugen.beispiel_post

    def post(art, d):
        p = echt(art, d)
        p.qualitaet, p.format, p.hook_formel = 8.5, "R1", "price_anchor"
        return p
    monkeypatch.setattr(erzeugen, "beispiel_post", post)
    assert run.main(["--dry-run", "--beispiel", "--art", "reel"], root=tmp_path, env={}) == 0
    zeile = json.loads((tmp_path / "out" / "posts.dry.jsonl").read_text().splitlines()[-1])
    assert (zeile["qualitaet"], zeile["format"], zeile["hook_formel"]) == (8.5, "R1", "price_anchor")
    # n Posts mit diesem Log-Eintrag, Insights wie insights.py sie schreibt (ohne hook_formel)
    posts, ins = [], []
    for i in range(st.GATE_MIN_N + 1):
        mid = f"m{i}"
        posts.append({**zeile, "media_id": mid, "datum": "2026-12-03", "qualitaet": 6 + i % 4})
        ins.append({"typ": "media", "media_id": mid, "post_datum": "2026-12-03", "format": "R1",
                    "metriken": {"reach": 100 + 10 * i, "shares": i % 5, "saved": 1}})
    (tmp_path / "log").mkdir()
    for n, z in (("posts", posts), ("insights", ins)):
        (tmp_path / "log" / f"{n}.jsonl").write_text("".join(json.dumps(x) + "\n" for x in z), encoding="utf-8")
    pz = st.lade_posten(tmp_path)
    assert all(z["gate_note"] is not None and z["format"] == "R1" and z["hook_formel"] == "price_anchor" for z in pz)
    assert st.gate_korrelation(pz)["n"] == len(pz)
    assert st.varianten(pz, 1) == {} or "struktur" not in st.varianten(pz, 1)   # ohne struktur sauber


def test_outlier_enthaelt_hook_formel(tmp_path):
    from autopilot import lernen
    (tmp_path / "log").mkdir()
    ins = [{"typ": "media", "media_id": f"m{i}", "datum": "2026-12-10", "post_datum": f"2026-12-0{i % 9 + 1}",
            "format": "R1", "kennzahlen": {"sends_reach": 0.5 if i == 0 else 0.01, "saves_reach": 0.01}}
           for i in range(12)]
    posts = [{"media_id": f"m{i}", "hook_formel": "price_anchor"} for i in range(12)]
    for n, z in (("posts", posts), ("insights", ins)):
        (tmp_path / "log" / f"{n}.jsonl").write_text("".join(json.dumps(x) + "\n" for x in z), encoding="utf-8")
    res = lernen.schreibe_outlier(tmp_path, "2026-12-11")
    assert res and all(r["hook_formel"] == "price_anchor" for r in res)
    assert "hook_formel" in (tmp_path / "log" / "outlier.jsonl").read_text()


def test_format_anteile_fehlender_schluessel_wird_mit_0_aufgefuellt():
    """Altdaten ohne später ergänztes Format (R4): auffüllen statt verwerfen; Summe muss weiter 1 sein."""
    alt = {"reel": {"R1": 0.6, "R2": 0.2, "R3": 0.2}}
    s, v = st.bereinige({"format_anteile": alt}, BASIS)
    assert s == {"format_anteile": _fa()} and not v
    assert st.bereinige({"format_anteile": {"reel": {"R1": 0.5, "R2": 0.3}}}, BASIS)[0] == {}   # Summe 0.8: weiter verworfen
    neu, ok, nein = st.wende_format_an(alt, {}, BASIS, _posten(), 6)
    assert ok and neu["format_anteile"] == _fa()


# ---------- Regelvorschlag mit leerem/None-Wert (Fix 10.12.) ----------
import pytest


@pytest.mark.parametrize("feld", ["wert", "vergleich"])
@pytest.mark.parametrize("leer", [None, "None", "none", "", "  ", "null"])
def test_regel_mit_leerem_wert_oder_vergleich_abgelehnt(feld, leer, caplog):
    # Posten ohne Feld `hook_art` würden str(None) == "None" sonst als Beleg zählen
    posten = [{**_p("R1", 200, i), "hook_art": None} for i in range(6)] + [{**_p("R2", 100, i), "hook_art": "zahl"} for i in range(6)]
    r = _regel(dimension="hook_art", wert="zahl", vergleich="None")
    r[feld] = leer
    if feld == "vergleich":
        r["wert"] = "zahl"
    with caplog.at_level("WARNING"):
        neu, ok, nein = st.aktualisiere_regeln(PB, [r], [], posten, "2026-12-13")
    assert neu == PB and not ok and len(nein) == 1 and "leer/None" in nein[0]
    assert "Regelvorschlag abgelehnt" in caplog.text


def test_regel_mit_echten_werten_bleibt_gueltig():
    neu, ok, nein = st.aktualisiere_regeln(PB, [_regel()], [], _posten(), "2026-12-13")
    assert len(ok) == 1 and not nein
