"""Welle 1, Paket 1A (Text): Einzelheiten im Prompt, Inhaltsfehler, Karussell-Ziele, Hook-Regel, Schlussanlass outro,
Hook-Formel aus dem Gate, Kommentar-Sperre. Fake-Client, kein API-Aufruf, Schreiben nur unter tmp_path."""
import copy
import json
from types import SimpleNamespace

import pytest

from autopilot import texte
from .fakes import FakeClaude, noten, system_text
from .test_texte import CFG, v2

FAKTEN = "- Command `ollama run llama3` pulls the 4.7 GB model\n- Runs offline on port 11434\n- Needs 8 GB RAM"
THEMA2 = {"id": "tool-ollama", "version": 2, "thema": "Ollama", "fakten": FAKTEN, "nutzen": "Run AI offline",
          "ueberraschung": "No account", "teilgrund": "Send to a friend"}


def entwurf(**kw):
    """Gültiger v2-Entwurf, der die Einzelheiten 11434 und 4.7 in der Caption nennt."""
    d = v2()
    d["caption"] = "Ollama runs models offline on port 11434 and the model is 4.7 GB."
    d.update(kw)
    return d


def prompts(c):
    return system_text(c.aufrufe[0]["system"]), c.aufrufe[0]["messages"][0]["content"]


def erzeuge(c, tmp_path, thema=THEMA2, **kw):
    return texte.erzeuge_drehbuch("B", thema, CFG, {}, client=c, root=tmp_path, **kw)


# ---------- Kosten (1): Einzelheiten im Prompt, zu wenige Einzelheiten ----------
def test_detail_tokens_stehen_woertlich_im_user_prompt_nicht_im_system(tmp_path):
    c = FakeClaude([entwurf()])
    erzeuge(c, tmp_path)
    system, user = prompts(c)
    toks = texte.detail_tokens(FAKTEN)
    assert len(toks) >= 2
    for k in toks[:texte.MAX_DETAILS_PROMPT]:
        assert json.dumps(k) in user
    assert "at least 2 of them exactly" in user and "caption" in user and "bildtext" in user
    assert "11434" not in system   # Themenabhängiges nur im hinteren, ungecachten Teil


def test_cache_praefix_gleich_fuer_zwei_themen(tmp_path):
    t2 = dict(THEMA2, id="b", thema="Other", fakten="- Run `foo --bar` for 99 files\n- Takes 12 s")
    s1, u1 = texte._prompt("B", THEMA2, "n", 5)
    s2, u2 = texte._prompt("B", t2, "n", 5)
    assert s1 == s2 and u1 != u2 and "foo --bar" in u2 and "foo --bar" not in s2


def test_v1_thema_ohne_liste_und_ohne_vorpruefung(tmp_path):
    v1 = {"id": "x", "thema": "X", "fakten": "x"}
    assert texte.detail_zeile(v1) == "" and not texte.zu_wenig_details(v1)


@pytest.mark.parametrize("fakten,n", [("Nothing concrete here at all", 0), ("Only `ollama run llama3` here", 1)])
def test_arme_themen_sind_erlaubt_kein_sofortabbruch(tmp_path, fakten, n):
    """Ein v2-Thema mit weniger als 2 Einzelheiten läuft: detail_fehler verlangt nur min(2, Anzahl)."""
    t = dict(THEMA2, fakten=fakten)
    assert len(texte.detail_tokens(fakten)) == n and texte.zu_wenig_details(t)
    c = FakeClaude([entwurf(caption="Ollama runs models offline, use `ollama run llama3` to start it.")])
    assert erzeuge(c, tmp_path, t)["thema_id"] == "tool-ollama" and len(c.aufrufe) == 1


def test_prompt_verlangt_hoechstens_so_viele_einzelheiten_wie_es_gibt():
    z = texte.detail_zeile(dict(THEMA2, fakten="Only `ollama run llama3` here"))
    assert "at least 1 of them" in z
    assert "at least 2 of them" in texte.detail_zeile(THEMA2)


def test_genau_zwei_einzelheiten_laeuft(tmp_path):
    t = dict(THEMA2, fakten="Port 11434 and the 4.7 GB model")
    assert len(texte.detail_tokens(t["fakten"])) == 2
    c = FakeClaude([entwurf()])
    assert erzeuge(c, tmp_path, t)["thema_id"] == "tool-ollama" and len(c.aufrufe) == 1


def test_detail_liste_gekappt_und_nur_echte_tokens(tmp_path):
    t = dict(THEMA2, fakten=" ".join(f"v{i}.{i}" for i in range(30)))
    z = texte.detail_zeile(t)
    assert z.count('"') // 2 == texte.MAX_DETAILS_PROMPT


# ---------- Kosten (3): DrehbuchFehler.inhalt ----------
def test_drehbuchfehler_standard_false():
    assert texte.DrehbuchFehler("x").inhalt is False
    assert texte.DrehbuchFehler("x", inhalt=True).inhalt is True


def test_pruefung_scheitert_nach_allen_versuchen_inhalt_true(tmp_path):
    schlecht = entwurf(caption="no details at all")   # < 2 Einzelheiten im Text
    c = FakeClaude([schlecht, schlecht, schlecht])
    with pytest.raises(texte.DrehbuchFehler) as ei:
        erzeuge(c, tmp_path)
    assert ei.value.inhalt is True and len(c.aufrufe) == 3   # 1 + 2 Reparaturen, kein Rückfallmodell


@pytest.mark.parametrize("fehl", [RuntimeError("overloaded"), TimeoutError("timeout"), ConnectionError("down")])
def test_api_fehler_inhalt_false(tmp_path, fehl):
    c = FakeClaude([fehl] * 6)
    with pytest.raises(texte.DrehbuchFehler) as ei:
        erzeuge(c, tmp_path)
    assert ei.value.inhalt is False


def test_kaputtes_json_ist_kein_inhaltsfehler(tmp_path):
    c = FakeClaude(["kein json"] * 3)
    with pytest.raises(texte.DrehbuchFehler) as ei:
        erzeuge(c, tmp_path)
    assert ei.value.inhalt is False


def test_pruefung_dann_api_ausfall_inhalt_false(tmp_path):
    c = FakeClaude([entwurf(caption="no details"), RuntimeError("overloaded"), RuntimeError("overloaded")] + [RuntimeError("x")] * 4)
    with pytest.raises(texte.DrehbuchFehler) as ei:
        erzeuge(c, tmp_path)
    assert ei.value.inhalt is False


def test_erstmodell_api_ausfall_ersatzmodell_ungueltig_inhalt_false(tmp_path):
    schlecht = entwurf(caption="no details at all")
    c = FakeClaude([RuntimeError("overloaded")] * 3 + [schlecht] * 3)
    with pytest.raises(texte.DrehbuchFehler) as ei:
        erzeuge(c, tmp_path)
    assert len(c.aufrufe) == 6 and ei.value.inhalt is False


# ---------- Kosten (2): Karussell-Ziele nur im Prompt ----------
def test_karussell_prompt_ziele_und_pruefgrenzen_bleiben():
    _, u = texte._prompt_karussell(THEMA2, "n", 5)
    assert "at most 30 words per slide" in u and "at most 60 characters per punkt" in u
    assert "hard limit 40" in u and "hard limit 80" in u
    assert texte.MAX_WOERTER_FOLIE == 40


def test_karussell_pruefgrenzen_40_woerter_und_80_zeichen_unveraendert():
    d = copy.deepcopy(texte.beispiel_karussell())
    d["folien"][1]["text"] = "wort " * 35   # 35 Wörter: über dem Ziel 30, unter der Grenze 40
    assert not any("Wörter" in x for x in texte.pruefe_karussell(d, ["rabatt"]))
    d["folien"][2]["punkte"] = ["a" * 80, "b" * 70]   # über dem Ziel 60, auf der Grenze 80
    assert not any("punkte" in x for x in texte.pruefe_karussell(d, ["rabatt"]))
    d["folien"][2]["punkte"] = ["a" * 81, "b"]
    assert any("punkte" in x for x in texte.pruefe_karussell(d, ["rabatt"]))


# ---------- Inhalt (4): Hook-Regel ----------
def test_hook_regel_im_prompt_mit_und_ohne_formel_und_im_user_teil():
    for kw in ({"formel": "stop_mistake", "playbook": "PB"}, {"hook_art": "zahl"}, {}):
        system, user = texte._prompt("B", THEMA2, "n", 5, **kw)
        assert "refute a mistake or a habit of the viewer" in user and "never with a date" in user
        assert "refute a mistake" not in system


def test_hook_regel_im_echten_playbook():
    pb = (texte.ROOT / "content" / "playbook.md").read_text(encoding="utf-8")
    assert "refuting a viewer's mistake or habit" in pb and "never a date, product name or technical term" in pb
    assert "a date or year first is rejected" in pb and len(pb) <= 12000
    assert "Write 5 candidates, keep the strongest. Examples show form only" in pb


# Quelle: log/posts.jsonl, Reel vom 2026-12-12 (Hook beginnt mit Datum) und 2026-12-11 (Versionsnummer, darf nicht greifen)
@pytest.mark.parametrize("hook", [
    "Oct 21: waitlist. Dec 10: an agent that starts first.", "In 2026, your prompts changed.", "2026 is the year of agents",
    "*2026* is here", "2026 is the year of agents", "16 May: new limit", "16.12. brings a new limit", "16.12.2026: new limit", "2026-12-16: new limit", "December 16 changed it",
    "16 December: Claude got faster", "In December, Claude got faster", "12/16/2026 changed it", "\"2025\" was wrong",
    "Oct 21: waitlist opens", "October 21, 2026 changes everything", "2026: the year agents win", "In 2026 you need this",
    "Sep. 3 launch", "On Oct 21st it drops", "Dec 16 changed it", "2030: rows", "By 2030 rows slow Excel"])
def test_hook_mit_datum_oder_jahr_ist_pruefehler(hook):
    assert texte.hook_datum_fehler(hook)
    d = entwurf(hook=hook)
    assert any("Datum" in x for x in texte.pruefe_drehbuch(d, "B", [], 5, THEMA2))


@pytest.mark.parametrize("hook", [
    "2.1.341 hides your SSH keys from scripts, but not Claude.", "33.2% fewer tokens. Code stays exact.",
    "Last year: 12 steps. Now: one prompt.", "May the best prompt win", "1/3 of your prompts fail", "3 prompts I reuse every Monday",
    "Claude Code hides your keys", "Your prompts fail because they are too polite", "2000 tokens fit in one prompt", "",
    "May 5 mistakes you make", "Sep 10 tips for Excel", "2030 rows slow Excel", "Mar 5 prompts for you", "June 3 tools you miss",
    "May I show you a trick", "2024 prompts tested: only 3 worked", "10 May be too many", "2025 rows slow Excel", "10 May tricks"])
def test_hook_ohne_datum_kein_pruefehler(hook):
    assert texte.hook_datum_fehler(hook) == []


def test_produktname_zuerst_ist_kein_pruefehler_nur_prompt():
    assert texte.hook_datum_fehler("Claude Code 2.1 hides your keys") == []


# ---------- Inhalt (5): Schlussanlass outro ----------
def mit_outro(o, **kw):
    return entwurf(outro=o, **kw)


GUT_S = {"bild": "Send it to *them*", "sprech": "Send this to the coworker who still copies files."}
GUT_F = {"bild": "What is *your* take?", "sprech": "Which of these have you tried already?"}


def test_outro_im_prompt_und_schema_je_schluss(tmp_path):
    for s in ("schicken", "frage"):
        c = FakeClaude([mit_outro(GUT_S if s == "schicken" else GUT_F)])
        erzeuge(c, tmp_path, schluss=s)
        system, user = prompts(c)
        assert "the field outro" in user and "reason to save or send" not in user and "9 words" in user
        assert ("coworker" in user) == (s == "schicken") and ("question mark" in user) == (s == "frage")
        assert "outro" not in system
        schema = c.aufrufe[0]["tools"][0]["input_schema"]
        assert schema["properties"]["outro"]["required"] == ["bild", "sprech"] and "outro" not in schema["required"]


@pytest.mark.parametrize("s", ["serie", None, "unsinn"])
def test_serie_none_unbekannt_kein_outro_im_prompt_und_schema(tmp_path, s):
    c = FakeClaude([mit_outro(GUT_S)])
    d = erzeuge(c, tmp_path, schluss=s)
    _, user = prompts(c)
    assert "the field outro" not in user and "outro" not in c.aufrufe[0]["tools"][0]["input_schema"]["properties"]
    assert "outro" not in d   # Modell darf keins liefern: Code setzt es (serie) oder alter Schluss (None)
    assert ("reason to save or send" in user) == (s != "serie")
    if s == "serie":
        assert "numbered series" in user


def test_gueltiges_outro_wird_uebernommen_und_normalisiert(tmp_path):
    for s, o in (("schicken", GUT_S), ("frage", GUT_F)):
        d = erzeuge(FakeClaude([mit_outro(dict(o, extra="x", sprech="  " + o["sprech"] + " "))]), tmp_path, schluss=s)
        assert d["outro"] == o


@pytest.mark.parametrize("s,o", [
    ("schicken", {"bild": "Send it", "sprech": "Send this to the coworker who still does it by hand today"}),   # 12 Wörter
    ("schicken", {"bild": "Send it", "sprech": "Send this to the coworker who still copies files by hand"}),   # 11
    ("schicken", {"bild": "Send it", "sprech": "Save this for later"}),   # kein Empfänger
    ("frage", {"bild": "Your take", "sprech": "Tell me what you think."}),   # keine Frage
    ("schicken", {"bild": "Comment *SEND*", "sprech": "Send this to a friend."}),
    ("schicken", {"bild": "Send it", "sprech": "Send this to a friend, then DM me."}),
    ("frage", {"bild": "Comment below", "sprech": "What do you think about this?"}),
    ("schicken", {"bild": "Send *it* to *them*", "sprech": "Send this to a friend."}),   # zwei Markierungen
    ("schicken", {"bild": "Send it", "sprech": "Send this link: https://x.example"}),
    ("schicken", {"bild": "Send it", "sprech": "Send this rabatt tip to a friend."}),   # Sperrwort
    ("schicken", {"bild": "", "sprech": "Send this to a friend."}),
    ("schicken", {"bild": "Send it"}), ("schicken", "Send this to a friend"), ("frage", ["x"]), ("frage", None)])
def test_ungueltiges_outro_alter_schluss_ohne_neuen_aufruf(tmp_path, s, o):
    c = FakeClaude([mit_outro(o)])
    d = erzeuge(c, tmp_path, schluss=s)
    assert "outro" not in d and len(c.aufrufe) == 1   # kein Reparatur-Aufruf


def test_outro_genau_9_woerter_ok_10_nicht():
    f = lambda sp: texte.pruefe_outro({"bild": "Send it", "sprech": sp}, "schicken")
    assert f("Send this to the coworker who still does it") == []   # 9
    assert f("Send this to the coworker who still does it now")   # 10


def test_fehlendes_outro_alter_schluss(tmp_path):
    c = FakeClaude([entwurf()])
    d = erzeuge(c, tmp_path, schluss="schicken")
    assert "outro" not in d and len(c.aufrufe) == 1


def test_outro_zaehlt_nicht_zu_den_gesprochenen_woertern():
    d = entwurf()
    n = texte.sprech_woerter(d)
    d["outro"] = GUT_S
    assert texte.sprech_woerter(d) == n


# ---------- Inhalt (6): Hook-Formel aus dem Gate ----------
def gate_mit(gate, tmp_path, formel=None):
    n = noten(9) | ({"hook_formel": gate} if gate is not None else {})
    c = FakeClaude([entwurf()], bewertungen=[n])
    return erzeuge(c, tmp_path, formel=formel), c


def test_gate_formel_bekannter_name_gewinnt(tmp_path):
    d, c = gate_mit("before_after", tmp_path, formel="stop_mistake")
    assert d["hook_formel"] == "before_after" and "gate_hook_formel" not in d
    assert "hook_formel" in c.gate_aufrufe[0]["tools"][0]["input_schema"]["properties"]
    assert "before_after" in c.gate_aufrufe[0]["messages"][0]["content"]


@pytest.mark.parametrize("roh", ["F7 stop_mistake", " Stop_Mistake ", "f7: stop_mistake"])
def test_gate_formel_toleriert_nummer_und_gross_klein(tmp_path, roh):
    d, _ = gate_mit(roh, tmp_path, formel="kontrast")
    assert d["hook_formel"] == "stop_mistake"


@pytest.mark.parametrize("roh", ["none", "freestyle", "", "not number_contrast", "F99", 7, None, ["kontrast"]])
def test_gate_formel_unbekannt_oder_fehlt_nimmt_vorgegebene(tmp_path, roh):
    d, _ = gate_mit(roh, tmp_path, formel="kontrast")
    assert d["hook_formel"] is None   # ohne Playbook: None wie bisher (Gate-Name unbekannt)
    d2, _ = gate_mit(roh, tmp_path)
    assert d2["hook_formel"] is None


def test_gate_formel_mit_playbook_vorgegebene_als_rueckfall(tmp_path):
    (tmp_path / "content").mkdir()
    (tmp_path / "content" / "playbook.md").write_text("# PB\n## 3. Hook formulas\nF13 kontrast", encoding="utf-8")
    cfg = dict(CFG, playbook="content/playbook.md")
    c = FakeClaude([entwurf()], bewertungen=[noten(9) | {"hook_formel": "unbekannt"}])
    d = texte.erzeuge_drehbuch("B", THEMA2, cfg, {}, client=c, root=tmp_path, formel="kontrast")
    assert d["hook_formel"] == "kontrast"
    c = FakeClaude([entwurf()], bewertungen=[noten(9) | {"hook_formel": "price_anchor"}])
    d = texte.erzeuge_drehbuch("B", THEMA2, cfg, {}, client=c, root=tmp_path, formel="kontrast")
    assert d["hook_formel"] == "price_anchor"


def test_gate_formel_gehoert_zum_gewaehlten_entwurf(tmp_path):
    c = FakeClaude([entwurf(), entwurf()], bewertungen=[noten(5) | {"hook_formel": "price_anchor"},
                                                        noten(9) | {"hook_formel": "result_first"}])
    d = erzeuge(c, tmp_path)
    assert d["hook_formel"] == "result_first"
    assert "price_anchor" not in c.aufrufe[1]["messages"][0]["content"].split("Your previous script:")[1].split("A strict")[0]


def test_gate_noten_und_rueckgabe_von_bewerte_unveraendert(tmp_path):
    c = FakeClaude([], bewertungen=[noten(8) | {"hook_formel": "kontrast"}])
    d = entwurf()
    assert texte.bewerte(c, CFG, THEMA2, d, "reel", tmp_path) == (8.0, "schwach")
    assert d["gate_hook_formel"] == "kontrast"


def test_karussell_uebernimmt_gate_formel(tmp_path):
    from .test_karussell import bsp
    c = FakeClaude([bsp()], bewertungen=[noten(9) | {"hook_formel": "number_contrast"}])
    d = texte.drehbuch_karussell({"id": "t", "thema": "T", "fakten": "x"}, CFG, {}, client=c, root=tmp_path, formel="kontrast")
    assert d["hook_formel"] == "number_contrast" and "gate_hook_formel" not in d


# ---------- Inhalt (7): Kommentar-Sperre ----------
@pytest.mark.parametrize("wo", ["hook", "caption", "bildtext", "sprechertext", "code", "liste", "outro_bild", "outro_sprech"])
@pytest.mark.parametrize("text", ["Comment SEND for the prompt", "DM me the word", "dm me"])
def test_kommentar_aufruf_ueberall_gesperrt(wo, text):
    d = entwurf()
    if wo in ("hook", "caption"):
        d[wo] = text + " " + d[wo]
    elif wo == "bildtext":
        d["szenen"][1]["bildtext"] = text
    elif wo == "sprechertext":
        d["szenen"][1]["sprechertext"] += " " + text
    elif wo == "code":
        d["szenen"][1]["code"] = text
    elif wo == "liste":
        d["szenen"][1]["liste"] = [text[:28], "second item"]
    else:
        d["outro"] = {"bild": "x", "sprech": "y"}
        d["outro"][wo.split("_")[1]] = text
    assert any("Kommentar-Aufruf" in x for x in texte.pruefe_drehbuch(d, "A" if wo in ("code", "liste") else "B", [], 5, THEMA2))


@pytest.mark.parametrize("frage", ["What would you change?", "Which prompt do you use most?", "Have you ever lost a draft to a crash?",
                                   "Does your team use it?"])
def test_echte_frage_ohne_schluesselwort_erlaubt(frage):
    d = entwurf()
    d["szenen"][-1]["sprechertext"] += " " + frage
    d["outro"] = {"bild": "Your take?", "sprech": frage}
    assert texte.kommentar_fehler([frage]) == []
    assert not any("Kommentar" in x for x in texte.pruefe_drehbuch(d, "B", [], 5, THEMA2))


# Quelle: log/posts.jsonl, Reels vom 2026-12-11 und 2026-12-12 (Caption ohne Kommentar-Aufruf; Wörter wie commented/command ok)
def test_echte_captions_ohne_aufruf_und_wortgrenzen():
    echt = ["Claude Code 2.1.341 hides saved SSH and cloud logins from sandboxed commands, but not from Claude's Read tool. "
            "Check your deploy and backup scripts, then allow exactly one path. Source: Claude Code release notes.",
            "Claude Duet left the waitlist on December 10: check your plan and country, then see if an agent that starts "
            "from your connected apps is worth trying."]
    assert texte.kommentar_fehler(echt + ["code comments and commented lines, command, admin, dmz"]) == []


def test_kommentar_im_erzeuge_drehbuch_loest_reparatur_aus(tmp_path):
    schlecht = entwurf(caption="Comment GUIDE for port 11434 and 4.7 GB")
    c = FakeClaude([schlecht, entwurf()])
    d = erzeuge(c, tmp_path)
    assert len(c.aufrufe) == 2 and "Kommentar-Aufruf" in c.aufrufe[1]["messages"][0]["content"] and "Comment" not in d["caption"]


def test_karussell_sperre_unveraendert_nur_letzte_folie():
    d = texte.beispiel_karussell()
    d["folien"][2]["text"] = "Comment GUIDE below"
    assert not any("Kommentar" in x for x in texte.pruefe_karussell(d, ["rabatt"]))   # nur die letzte Folie ist gesperrt


# ---------- Kommentar-Sperre: Wort in Grossbuchstaben, "type X in the comments" ----------
@pytest.mark.parametrize("text", ["Want the prompt? Just comment AI", "Follow and comment GUIDE for the file",
                                  "Type AI in the comments and I send it", "Drop GUIDE in the comments", "Leave YES in the comments",
                                  "Comment \"AI\" below", "Comment your idea below", "comment for the link"])
@pytest.mark.parametrize("wo", ["hook", "caption", "sprechertext"])
def test_kommentar_wort_aufrufe_ueberall_gesperrt(wo, text):
    d = entwurf()
    if wo == "sprechertext":
        d["szenen"][1]["sprechertext"] += " " + text
    else:
        d[wo] = text + " " + d[wo]
    assert any("Kommentar-Aufruf" in x for x in texte.pruefe_drehbuch(d, "B", [], 5, THEMA2))


@pytest.mark.parametrize("text", ["Claude can comment for you", "Add a comment in Excel", "Read the comments first", "Comment your code",
                                  "Use comments to explain each step", "Write tests in your editor"])
def test_kommentar_harmlose_saetze_gehen_durch(text):
    assert texte.kommentar_fehler([text]) == []


def test_kommentar_sperre_abschaltbar_standard_an():
    assert texte.kommentar_fehler(["Just comment AI"]) and texte.kommentar_fehler(["Just comment AI"], sperre=True)
    assert texte.kommentar_fehler(["Just comment AI"], sperre=False) == []


# ---------- detail_tokens: Backtick-Paare je Zeile ----------
def test_detail_tokens_lange_backtick_abschnitte_liefern_erste_vier_woerter():
    f = ("- Prompt: `Write a short summary of the following meeting notes in five bullets` and then "
         "`Now rewrite it for a manager who has no time at all`")
    toks = texte.detail_tokens(f)
    assert toks == ["write a short summary", "now rewrite it for"]   # kein Rest "and then" zwischen den Paaren


def test_detail_tokens_nie_zeilenumbruch_nie_rand_leerzeichen():
    f = "- `Summarize this email thread and list every open question for me`\n- step 2: `Reply to the sender in two short lines and add thanks`\n- `ab`"
    toks = texte.detail_tokens(f)
    assert toks == ["summarize this email thread", "reply to the sender", "ab"]
    assert all("\n" not in t and t == t.strip() and "`" not in t for t in toks)


def test_detail_tokens_kurze_abschnitte_wie_bisher_und_ausserhalb_von_backticks():
    f = "- Run `ollama run llama3` on port 11434\n- the model is 4.7 GB, `claude --resume` and \"Save as PDF\" and 33%"
    assert texte.detail_tokens(f) == ["ollama run llama3", "11434", "4.7", "claude --resume", "save as pdf", "33%"]


def test_detail_tokens_klammer_und_satzzeichen_am_ende():
    t = texte.detail_tokens("- `Summarize this (paste the whole text here) in three bullets, please do it now`")
    assert t == ["summarize this"]
    t = texte.detail_tokens("- `Explain it to me like I am five, then give three examples of it`")
    assert t == ["explain it to me"]
    t = texte.detail_tokens("- `Rewrite it, shorter, clearer, simpler, better, and faster than before please`")
    assert t == ["rewrite it, shorter, clearer"]


def test_detail_tokens_offenes_backtick_zaehlt_als_text():
    assert texte.detail_tokens("- needs port 8080 and a stray ` here\n- `ab-cd` ok") == ["8080", "ab-cd"]


def test_detail_zeile_enthaelt_keine_reste_zwischen_zwei_prompts():
    f = "- `Write a short summary of the following meeting notes in five bullets`\n- step 2: `Now rewrite it for a manager who has no time`"
    z = texte.detail_zeile({"version": 2, "fakten": f})
    assert "step 2" not in z and "\\n" not in z and '"write a short summary"' in z
