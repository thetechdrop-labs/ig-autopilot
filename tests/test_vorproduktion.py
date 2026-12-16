"""Breitentest, Paket 3B: Vorproduktion (content/vorrat). Alles mit tmp-Pfaden und einem Attrappen-Client: kein API-Aufruf,
nie echte log/ oder content/vorrat."""
import copy
import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
import yaml

from autopilot import breitentest, erzeugen, texte, vorproduktion
from autopilot.konfig import ROOT
from .fakes import gate_antwort

VOR_TAG = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)   # Vorabend des Tests: kein Slot ist vorbei
SAEULEN = ("tools", "claude", "prompt", "karriere", "humor")
HINWEIS_SATZ = "Never claim or imply that this is the whole prompt"


def thema(i, saeule=None, **kw):
    return {"id": f"tp-{i}", "version": 2, "saeule": saeule or SAEULEN[i % 5], "thema": f"Thema {i}", "fakten": "x",
            "viral_score": 10, **kw}


def projekt(tmp_path, je_stapel=5, usd_stapel=1.5, usd_gesamt=28, pool=120, ohne_wort=()):
    """Mini-Repo: echte config.yaml und echter Plan, Wort-Datei mit 14 Einträgen, Testpool."""
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    cfg["breitentest"]["vorproduktion"] = {"je_stapel": je_stapel, "usd_je_stapel": usd_stapel, "usd_gesamt": usd_gesamt}
    (tmp_path / "config.yaml").write_text(yaml.safe_dump(cfg), encoding="utf-8")
    (tmp_path / "content").mkdir(exist_ok=True)
    shutil.copy(ROOT / "content" / "breitentest_plan.json", tmp_path / "content" / "breitentest_plan.json")
    shutil.copy(ROOT / "content" / "playbook.md", tmp_path / "content" / "playbook.md")
    woerter = [{"nr": n, "wort": f"WORT{chr(65 + n)}"*1, "thema": thema(100 + n, "prompt", id=f"w{n}-x"),
                "prompt": "p", "nachricht": "Here is the full prompt: p"} for n in range(1, 15) if n not in ohne_wort]
    (tmp_path / "content" / "wort_test.json").write_text(json.dumps({"woerter": woerter}), encoding="utf-8")
    (tmp_path / "content" / "themen_test.json").write_text(
        json.dumps({"themen": [thema(i) for i in range(pool)]}), encoding="utf-8")
    return tmp_path


class FakeApi:
    """anthropic-Ersatz: liefert zu jeder Drehbuch-Anfrage ein gültiges Drehbuch (eigener Hook je Aufruf), Gate lauter 9.
    `usage` (input, output) je Aufruf für die Kostenzeile; `fehler(n)` darf die n-te Drehbuch-Anfrage scheitern lassen."""
    def __init__(self, usage=(0, 0), fehler=None, hooks=()):
        self.messages = self
        self.usage = NS(input_tokens=usage[0], output_tokens=usage[1], cache_read_input_tokens=0, cache_creation_input_tokens=0)
        self.fehler, self.hooks, self.prompts, self.n, self.themen = fehler, list(hooks), [], 0, []

    def create(self, model, **kw):
        g = gate_antwort(self, kw)
        if g is not None:
            g.usage = self.usage
            return g
        self.n += 1
        if self.fehler and self.fehler(self.n):
            raise RuntimeError(self.fehler(self.n))
        user = kw["messages"][0]["content"]
        stil, tid = re.search(r'"stil": "([AB])", "thema_id": "([^"]+)"', user).groups()
        self.prompts.append(user)
        self.themen.append(tid)
        d = texte.beispiel_drehbuch(stil)
        d["hook"] = self.hooks.pop(0) if self.hooks else f"Hook number {self.n} for {tid}"
        d["hook_kandidaten"] = [d["hook"], "Hook two here", "Hook three here", "Hook four here", "Hook five here"]
        d["thema_id"] = tid
        if "ONE concrete recipient" in user:
            d["outro"] = {"bild": "Send this to the *coworker* who copies", "sprech": "Send this to the coworker who copies."}
        elif "real opinion" in user:
            d["outro"] = {"bild": "Which one did you *try*?", "sprech": "Which of these have you tried?"}
        return NS(content=[NS(type="tool_use", input=d)], usage=self.usage, stop_reason=None)


def alle(root, ziel, api=None, **kw):
    """Stapel um Stapel (wie der Workflow, höchstens 4) bis Exit 3; liefert den letzten Exit-Code."""
    for _ in range(4):
        rc = lauf(root, ziel, api, **kw)
        if rc != 0:
            return rc
    return rc


def lauf(root, ziel=20, api=None, jetzt=VOR_TAG, env=None):
    env = {"VORPRODUKTION_ZIEL": str(ziel), "ANTHROPIC_API_KEY": "k", **(env or {})}
    return vorproduktion.main([], env=env, root=root, client=api or FakeApi(), jetzt=jetzt)


def dateien(root):
    return sorted(p.name for p in (Path(root) / "content" / "vorrat").glob("t*.json"))


def vorrat(root, zid):
    return json.loads((Path(root) / "content" / "vorrat" / f"{zid}.json").read_text(encoding="utf-8"))


def plan_ids(root, n):
    return [breitentest.zeilen_id(z) for z in breitentest.lade_plan(root)[:n]]


# ---------- Probe: 20 Dateien, Abbruch, Fortsetzung ----------
def test_zwanzig_dateien_abbruch_nach_stapel_2_zweiter_lauf_nur_fehlendes(tmp_path, capsys):
    root = projekt(tmp_path)
    api = FakeApi(usage=(1000, 500))
    assert lauf(root, 20, api) == 0 and lauf(root, 20, api) == 0   # Stapel 1 und 2, dann bricht der Job ab
    erste = {n: (root / "content" / "vorrat" / n).read_bytes() for n in dateien(root)}
    assert dateien(root) == sorted(f"{z}.json" for z in plan_ids(root, 10))
    n_vorher = api.n
    api2 = FakeApi(usage=(1000, 500))
    assert lauf(root, 20, api2) == 0 and lauf(root, 20, api2) == 3   # zweiter Lauf: Stapel 3, dann Rest und fertig
    assert dateien(root) == sorted(f"{z}.json" for z in plan_ids(root, 20))
    assert all((root / "content" / "vorrat" / n).read_bytes() == b for n, b in erste.items())   # nichts neu geschrieben
    assert api2.n == n_vorher                       # genau 10 weitere Zeilen, je ein Entwurf (Gate zählt nicht)
    assert not list((root / "content" / "vorrat").glob(".*.tmp"))
    assert lauf(root, 20, FakeApi()) == 3           # alles da: nichts zu tun, kein API-Aufruf nötig


def test_vorratsdatei_hat_das_format_des_vertrags(tmp_path):
    root = projekt(tmp_path)
    assert lauf(root, 1, FakeApi(usage=(100_000, 10_000))) == 3
    v = vorrat(root, "t1_0010")
    assert set(v) == {"id", "plan", "thema", "drehbuch", "qualitaet", "verworfen", "kosten_usd", "erzeugt", "gesperrt"}
    assert v["id"] == "t1_0010" and v["gesperrt"] is False and v["plan"]["slot"] == "00:10" and v["qualitaet"] == 9
    assert v["drehbuch"]["thema_id"] == v["thema"]["id"] and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", v["erzeugt"])
    assert v["kosten_usd"] == pytest.approx(2 * 0.3 * 1.15, abs=1e-3)       # Entwurf plus Gate, je 0,3 USD plus 15 %
    assert breitentest.lade_vorrat(root, v["plan"]) is not None             # so liest es der Slot
    assert breitentest.vorproduktion_faellig(yaml.safe_load((root / "config.yaml").read_text()), {"VORPRODUKTION_ZIEL": "5"},
                                             root, VOR_TAG) is True


def test_ziel_begrenzt_auf_die_ersten_zeilen_und_leer_ist_exit_3(tmp_path):
    root = projekt(tmp_path)
    assert lauf(root, 3) == 3
    assert dateien(root) == sorted(f"{z}.json" for z in plan_ids(root, 3))
    for ziel in ("0", "", "abc", "99"):
        assert vorproduktion.main([], env={"VORPRODUKTION_ZIEL": ziel, "ANTHROPIC_API_KEY": "k"}, root=root, client=FakeApi(), jetzt=VOR_TAG) == 3


def test_ohne_schluessel_exit_1(tmp_path):
    root = projekt(tmp_path)
    assert vorproduktion.main([], env={"VORPRODUKTION_ZIEL": "5"}, root=root, jetzt=VOR_TAG) == 1
    assert dateien(root) == []


def test_vergangene_slots_ausgelassen(tmp_path):
    root = projekt(tmp_path)
    jetzt = datetime(2026, 12, 18, 5, 0, tzinfo=timezone.utc)   # alle Slots vor 05:00 sind vorbei
    assert lauf(root, 5, jetzt=jetzt) == 3
    erste = breitentest.lade_plan(root)[:5]
    assert len(erste) == 5 and dateien(root) == sorted(f"{breitentest.zeilen_id(z)}.json" for z in erste if z["slot"] > "05:00")


def test_gepostete_zeile_wird_nicht_neu_geschrieben(tmp_path):
    root = projekt(tmp_path)
    (root / "log").mkdir()
    (root / "log" / "posts.jsonl").write_text(json.dumps({"test_zeile": "t1_0010", "media_id": "m1"}) + "\n")
    lauf(root, 2)
    assert dateien(root) == [plan_ids(root, 2)[1] + ".json"]


def test_vorhandene_gueltige_und_gesperrte_dateien_bleiben(tmp_path):
    root = projekt(tmp_path)
    (root / "content" / "vorrat").mkdir(parents=True)
    gesperrt = root / "content" / "vorrat" / "t1_0010.json"
    gesperrt.write_text(json.dumps({"id": "t1_0010", "gesperrt": True}))
    kaputt = root / "content" / "vorrat" / "t1_0410.json"
    kaputt.write_text("{halb")
    lauf(root, 3)
    assert json.loads(gesperrt.read_text()) == {"id": "t1_0010", "gesperrt": True}   # nie überschrieben
    assert vorrat(root, "t1_0410")["id"] == "t1_0410"                                # defekte Datei wird ersetzt


# ---------- Wort-Zeilen ----------
def wort_zeile(root):
    return next(z for z in breitentest.lade_plan(root)[:14] if z["wort"])


def test_wort_zeile_bekommt_wort_thema_und_hinweis_ohne_kommentar_wunsch(tmp_path):
    root = projekt(tmp_path)
    z = wort_zeile(root)
    api = FakeApi()
    assert alle(root, 14, api) == 3
    v = vorrat(root, breitentest.zeilen_id(z))
    assert v["thema"]["id"] == f"w{z['wort']}-x"
    i = api.themen.index(v["thema"]["id"])
    p = api.prompts[i]
    assert HINWEIS_SATZ in p and "single most important line of the prompt" in p and "Never mention comments, DMs" in p
    assert all((HINWEIS_SATZ in q) == bool(re.fullmatch(r"w\d+-x", api.themen[j])) for j, q in enumerate(api.prompts))   # nur Wort-Themen
    assert "wort_schluss" not in v["drehbuch"]
    for d in (vorrat(root, f)[ "drehbuch"] for f in [p.stem for p in (root / "content" / "vorrat").glob("t*.json")]):
        assert "wort_schluss" not in d


def test_fehlender_wort_eintrag_laesst_die_zeile_aus(tmp_path, capsys):
    z = wort_zeile(projekt(tmp_path))
    (tmp_path / "zwei").mkdir()
    root2 = projekt(tmp_path / "zwei", ohne_wort=(z["wort"],))
    assert alle(root2, 14) == 3
    assert breitentest.zeilen_id(z) + ".json" not in dateien(root2) and len(dateien(root2)) == 13
    assert "Wort" in capsys.readouterr().out


def test_testpool_leer_stoppt_mit_exit_3_und_behaelt_fertiges(tmp_path, capsys):
    root = projekt(tmp_path, pool=1)
    rc = lauf(root, 8)
    ids = dateien(root)
    assert rc == 3 and "t1_0010.json" in ids and len(ids) < 8
    assert "Testpool leer" in capsys.readouterr().out


def test_saeulen_wechseln_zwischen_benachbarten_zeilen(tmp_path):
    root = projekt(tmp_path)
    lauf(root, 10, FakeApi())
    lauf(root, 10, FakeApi())
    zeilen = breitentest.lade_plan(root)[:10]
    s = [vorrat(root, breitentest.zeilen_id(z))["thema"]["saeule"] for z in zeilen]
    normal = [z["wort"] is None for z in zeilen]
    paare = [(s[i], s[i + 1]) for i in range(9) if normal[i] and normal[i + 1]]
    assert paare and all(a != b for a, b in paare)
    ids = [vorrat(root, breitentest.zeilen_id(z))["thema"]["id"] for z in zeilen]
    assert len(set(ids)) == 10                      # kein Thema doppelt vergeben


def test_hook_dublette_einmal_neu_dann_fehler(tmp_path):
    root = projekt(tmp_path)
    (root / "log").mkdir()
    (root / "log" / "posts.jsonl").write_text(json.dumps({"hook": "Same hook", "media_id": "m"}) + "\n")
    api = FakeApi(hooks=["Same hook", "Other hook"])
    assert lauf(root, 1, api) == 3
    assert vorrat(root, "t1_0010")["drehbuch"]["hook"] == "Other hook"
    (tmp_path / "b").mkdir()
    root2 = projekt(tmp_path / "b")
    (root2 / "log").mkdir()
    (root2 / "log" / "posts.jsonl").write_text(json.dumps({"hook": "Same hook", "media_id": "m"}) + "\n")
    assert lauf(root2, 1, FakeApi(hooks=["Same hook", "same hook!"])) == 1
    assert dateien(root2) == []


def test_hook_dublette_gegen_den_vorrat(tmp_path):
    root = projekt(tmp_path)
    lauf(root, 1, FakeApi(hooks=["Shared hook"]))
    api = FakeApi(hooks=["Shared hook", "Fresh hook"])
    lauf(root, 2, api)
    assert vorrat(root, plan_ids(root, 2)[1])["drehbuch"]["hook"] == "Fresh hook"


# ---------- Kosten und Abbruch ----------
def test_zeile_usd_preise_und_aufschlag():
    assert vorproduktion.zeile_usd({"input": 1_000_000, "output": 0}) == pytest.approx(2.3)
    assert vorproduktion.zeile_usd({"input": 0, "output": 1_000_000}) == pytest.approx(11.5)
    assert vorproduktion.zeile_usd({"cache_write": 1_000_000, "cache_read": 1_000_000}) == pytest.approx((2.5 + 0.1) * 1.15)
    assert vorproduktion.zeile_usd({"input": "x", "output": None, "cache_read": True}) == 0.0
    assert vorproduktion.zeile_usd("kaputt") == 0.0


def test_kostendeckel_je_stapel_beendet_den_stapel_nicht_den_job(tmp_path):
    root = projekt(tmp_path, usd_stapel=1.5)
    api = FakeApi(usage=(100_000, 10_000))        # 0,345 USD je Aufruf, 0,69 je Zeile
    assert lauf(root, 20, api) == 0               # Zeile 1 und 2 (1,38), vor Zeile 4 ist 2,07 >= 1,5: Stopp nach 3
    assert len(dateien(root)) == 3
    st = json.loads((root / "content" / "vorrat" / "_stand.json").read_text())
    assert st["kosten_usd"] == pytest.approx(3 * 0.69, abs=0.01)
    assert lauf(root, 20, FakeApi(usage=(100_000, 10_000))) == 0 and len(dateien(root)) == 6   # nächster Stapel, neuer Deckel


def test_kostenzaehler_zaehlt_nur_zeilen_dieses_prozesses(tmp_path):
    root = projekt(tmp_path, usd_stapel=1.5)
    (root / "log").mkdir()
    (root / "log" / "kosten.jsonl").write_text(json.dumps({"input": 50_000_000, "output": 0}) + "\n")   # alt: zählt nicht
    assert lauf(root, 20, FakeApi(usage=(1000, 1000))) == 0
    assert len(dateien(root)) == 5


def test_kostendeckel_gesamt_stoppt_mit_exit_3_und_bleibt_gestoppt(tmp_path, capsys):
    root = projekt(tmp_path, usd_gesamt=1.0)
    assert lauf(root, 20, FakeApi(usage=(100_000, 10_000))) == 3
    assert len(dateien(root)) == 2                # nach Zeile 2 sind 1,38 >= 1,0
    assert "Kostendeckel gesamt" in capsys.readouterr().out
    api = FakeApi(usage=(100_000, 10_000))
    assert lauf(root, 20, api) == 3 and api.n == 0 and len(dateien(root)) == 2   # Stand aus _stand.json: nichts mehr


def test_leeres_guthaben_stoppt_und_sichert_fertige_texte(tmp_path, capsys):
    root = projekt(tmp_path)
    api = FakeApi(fehler=lambda n: "Error code: 400 - Your credit balance is too low to access the Anthropic API" if n >= 3 else None)
    assert lauf(root, 20, api) == 3
    assert dateien(root) == sorted(f"{z}.json" for z in plan_ids(root, 2))        # Zeile 1 und 2 überleben
    assert "Guthaben leer" in capsys.readouterr().out
    assert all(vorrat(root, z)["drehbuch"]["hook"] for z in plan_ids(root, 2))
    assert (root / "content" / "vorrat" / "_stand.json").is_file()


def test_drei_api_fehler_in_folge_stoppen_mit_exit_3(tmp_path, capsys):
    root = projekt(tmp_path)
    api = FakeApi(fehler=lambda n: "Overloaded")
    assert lauf(root, 20, api) == 3
    assert dateien(root) == []
    aus = capsys.readouterr().out
    assert aus.count("fehlgeschlagen (") == 3 and "3 API-Fehler in Folge" in aus
    assert api.n == 3 * 6                                  # je Zeile 2 Modelle mit je 3 Anfragen, nach der dritten Zeile Schluss


def test_zwei_fehler_und_dann_erfolg_stoppt_nicht(tmp_path):
    root = projekt(tmp_path)
    ausfall = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12}   # die ersten beiden Zeilen scheitern vollständig (je 6 Anfragen)
    api = FakeApi(fehler=lambda n: "Overloaded" if n in ausfall else None)
    assert lauf(root, 20, api) == 0
    assert len(dateien(root)) == 3                      # Zeilen 3 bis 5


def test_alle_zeilen_scheitern_am_inhalt_exit_1(tmp_path):
    root = projekt(tmp_path)
    schlecht = FakeApi()
    echt = schlecht.create

    def create(model, **kw):
        r = echt(model, **kw)
        if getattr(r.content[0], "input", None) is not None and "hook" in r.content[0].input:
            r.content[0].input["hashtags"] = ["kaputt"]   # fällt durch pruefe_drehbuch: Inhaltsfehler, kein API-Fehler
        return r
    schlecht.create = create
    assert lauf(root, 5, schlecht) == 1
    assert dateien(root) == []
    assert json.loads((root / "content" / "vorrat" / "_stand.json").read_text())["verworfen"]   # durchgefallene Themen gemerkt


def test_verworfene_themen_bleiben_gesperrt(tmp_path):
    root = projekt(tmp_path)
    (root / "content" / "vorrat").mkdir(parents=True)
    (root / "content" / "vorrat" / "_stand.json").write_text(json.dumps({"kosten_usd": 0.5, "verworfen": ["tp-0", "tp-1"]}))
    api = FakeApi()
    lauf(root, 1, api)
    assert api.themen[0] not in ("tp-0", "tp-1")
    st = json.loads((root / "content" / "vorrat" / "_stand.json").read_text())
    assert st["verworfen"][:2] == ["tp-0", "tp-1"] and st["kosten_usd"] >= 0.5


def test_live_schreiben_im_slot_meidet_verworfene_themen_der_vorproduktion(tmp_path):
    root = projekt(tmp_path)
    (root / "content" / "vorrat").mkdir(parents=True)
    (root / "content" / "vorrat" / "_stand.json").write_text(json.dumps({"kosten_usd": 0.5, "verworfen": ["tp-0", "tp-1"]}))
    config = yaml.safe_load((root / "config.yaml").read_text(encoding="utf-8"))
    plan = breitentest.lade_plan(root)[0]
    api = FakeApi()
    e = erzeugen.schreibe_testdrehbuch(plan, config, root, {"ANTHROPIC_API_KEY": "k"}, [], client=api)
    assert e["thema"]["id"] not in ("tp-0", "tp-1") and e["id"] == "t1_0010"


def test_guthaben_leer_wird_auch_bei_langem_fehlertext_erkannt(tmp_path, capsys):
    root = projekt(tmp_path)
    voll = ("Error code: 400 - {'type': 'error', 'error': {'type': 'invalid_request_error', 'message': "
            "'Your credit balance is too low to access the Anthropic API. Please go to Plans and Billing.'}}")
    assert lauf(root, 5, FakeApi(fehler=lambda n: voll)) == 3
    assert "Guthaben leer" in capsys.readouterr().out


def test_formfehler_im_vorrat_fuehrt_zu_live_statt_absturz(tmp_path, capsys):
    from autopilot import run
    root = projekt(tmp_path)
    config = yaml.safe_load((root / "config.yaml").read_text(encoding="utf-8"))
    plan = breitentest.lade_plan(root)[0]
    (root / "content" / "vorrat").mkdir(parents=True)
    for kaputt in ({"szenen": 5}, {"hook": ["x"], "szenen": [1, None], "hashtags": 3}):
        (root / "content" / "vorrat" / "t1_0010.json").write_text(json.dumps(
            {"id": "t1_0010", "plan": plan, "thema": {"id": "tp-1"}, "drehbuch": kaputt}), encoding="utf-8")
        a = run.test_angaben(config, {}, root, "2026-12-18", VOR_TAG, plan, [], [], 1)
        assert a["vorrat"] is None and a["plan"] == plan
    assert "nicht brauchbar" in capsys.readouterr().out


def test_atomares_schreiben_laesst_bei_fehler_die_alte_datei(tmp_path, monkeypatch):
    pfad = tmp_path / "x.json"
    vorproduktion.schreibe_atomar(pfad, {"a": 1})

    def kaputt(a, b):
        raise OSError("platte voll")
    monkeypatch.setattr(vorproduktion.os, "replace", kaputt)
    with pytest.raises(OSError):
        vorproduktion.schreibe_atomar(pfad, {"a": 2})
    assert json.loads(pfad.read_text()) == {"a": 1}


# ---------- Workflow ----------
def test_workflow_kann_nicht_posten_und_hat_die_vorgaben():
    t = (ROOT / ".github" / "workflows" / "vorproduktion.yml").read_text(encoding="utf-8")
    d = yaml.safe_load(t)
    assert "IG_TOKEN" not in t and "IG_USER_ID" not in t and "autopilot.run" not in t and "medien" not in t.replace("medien-", "")
    assert d["concurrency"] == {"group": "vorproduktion", "cancel-in-progress": False}
    assert d["permissions"] == {"contents": "write"} and d["jobs"]["vorproduktion"]["timeout-minutes"] == 150
    assert d["jobs"]["vorproduktion"]["if"] == "vars.VORPRODUKTION_ZIEL != '' && vars.VORPRODUKTION_ZIEL != '0'"
    assert set(re.findall(r"secrets\.(\w+)", t)) == {"ANTHROPIC_API_KEY"}
    assert list(d["on"] if "on" in d else d[True]) == ["repository_dispatch"]
    assert "for stapel in 1 2 3 4" in t and "6600" in t and "git pull --rebase origin" in t and "python -m autopilot.vorproduktion" in t


def test_modul_importiert_keinen_posting_code():
    q = (ROOT / "autopilot" / "vorproduktion.py").read_text(encoding="utf-8")
    assert not re.search(r"instagram|medien|IG_TOKEN|publish", q)
