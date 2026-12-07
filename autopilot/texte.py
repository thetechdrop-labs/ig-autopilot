"""Drehbuch je Stil per Claude API (offizielles anthropic-SDK) oder Beispiel-JSON ohne Schlüssel.

Drehbuch-JSON: stil, thema_id, hook, titel_hook, szenen[{bildtext, sprechertext?, code?}], caption, hashtags.
In bildtext/titel_hook markieren *Sternchen* Schlüsselwörter (Marker in der Optik, nie im Ton).
"""
import json
import logging
import re
from pathlib import Path

from . import pruefen
from .konfig import ROOT

log = logging.getLogger(__name__)

STILE = ("A", "B")
MAX_WOERTER_SZENE = 14
MIN_WOERTER_SPRECHER, MAX_WOERTER_SPRECHER = 40, 66   # grob 18-30 s Stimme inkl. Pausen; Länge prüft reel.py endgültig
KATEGORIE = {"tools": "AI tools & repos", "claude": "Claude & workflows", "prompt": "Prompts"}
STIL_BESCHREIBUNG = {
    "A": "Terminal tip: each scene shows a short line typed into a dark terminal; optional field 'code' holds a "
         "prompt, command or formula typed after it; optional 'liste' (2-4 items, max 28 characters each) shows a numbered list instead. Voice explains each scene.",
    "B": "Big on-screen text over a stock video background, voice reads and explains each scene.",
}


HOOK_ARTEN = {
    "zahl": "number or list hook, e.g. '3 free tools that ...' (a concrete number in the first words)",
    "frage": "question hook that the viewer wants answered, e.g. 'Why does your prompt keep failing?'",
    "fehler": "mistake hook, e.g. 'Stop doing X' or 'You're using X wrong'",
    "ergebnis": "result-promise hook, e.g. 'Do X in 2 minutes' (only a promise the tip can really keep)",
}


class DrehbuchFehler(Exception):
    pass


def lade_themen(pfad=None):
    d = json.loads(Path(pfad or ROOT / "themen.json").read_text(encoding="utf-8"))
    return d.get("nische", ""), d["themen"]


def ohne_marker(text):
    return text.replace("*", "")


def pruefe_drehbuch(d, stil, sperrwoerter=(), max_hashtags=30):
    """Liste von Fehlertexten (leer = ok)."""
    f = []
    if not isinstance(d, dict):
        return ["Drehbuch ist kein Objekt"]
    for k in ("hook", "titel_hook", "caption"):
        if not isinstance(d.get(k), str) or not d[k].strip():
            f.append(f"{k} fehlt/leer")
    sz = d.get("szenen")
    if not isinstance(sz, list) or not 3 <= len(sz) <= 5:
        return f + ["szenen: 3 bis 5 erwartet"]
    woerter = len(ohne_marker(d.get("hook") or "").split())
    for i, s in enumerate(sz, 1):
        if not isinstance(s, dict) or not isinstance(s.get("bildtext"), str) or not s["bildtext"].strip():
            f.append(f"szene {i}: bildtext fehlt")
            continue
        if len(s["bildtext"]) > 90:
            f.append(f"szene {i}: bildtext zu lang")
        li = s.get("liste")
        if li is not None and not (isinstance(li, list) and 2 <= len(li) <= 4 and all(isinstance(x, str) and len(x) <= 28 for x in li)):
            f.append(f"szene {i}: liste 2-4 Texte bis 28 Zeichen")
        if len((s.get("sprechertext") or "").split()) > MAX_WOERTER_SZENE:
            f.append(f"szene {i}: sprechertext über 14 Wörter")
        if "code" in s and not isinstance(s["code"], str):
            f.append(f"szene {i}: code kein Text")
        sp = s.get("sprechertext")
        if not isinstance(sp, str) or not sp.strip():
            f.append(f"szene {i}: sprechertext fehlt")
        else:
            woerter += len(sp.split())
    if not MIN_WOERTER_SPRECHER <= woerter <= MAX_WOERTER_SPRECHER:
        f.append(f"Sprechertext {woerter} Wörter, erwartet {MIN_WOERTER_SPRECHER}-{MAX_WOERTER_SPRECHER}")
    # Sperrwörter, Links, Fremdzitate auch in Hook und Szenentexten (nicht nur in der Caption)
    sichtbar = [d.get("hook"), d.get("titel_hook")] + [x for s in sz if isinstance(s, dict)
                                                      for x in (s.get("bildtext"), s.get("sprechertext"))]
    for t in sichtbar:
        if isinstance(t, str):
            f += [x for x in pruefen.pruefe_caption(t, sperrwoerter, max_hashtags) if "Hashtags" not in x]
    ht = d.get("hashtags")
    if not isinstance(ht, list) or not ht or not all(isinstance(h, str) and re.fullmatch(r"#\w+", h) for h in ht):
        f.append("hashtags: Liste aus #wort erwartet")
    elif len(ht) > max_hashtags:
        f.append("zu viele hashtags")
    if isinstance(d.get("caption"), str):
        f += pruefen.pruefe_caption(d["caption"] + "\n\n" + " ".join(ht if isinstance(ht, list) else []),
                                    sperrwoerter, max_hashtags)
    return f


def caption_text(d):
    return d["caption"].strip() + "\n\n" + " ".join(d["hashtags"])


def _json_aus_text(text):
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    dec = json.JSONDecoder(strict=False)
    pos, letzter = t.find("{"), None
    if pos < 0:
        raise ValueError("kein JSON-Objekt")
    while pos >= 0:
        try:
            obj, _ = dec.raw_decode(t, pos)
            if isinstance(obj, dict):
                return obj
        except ValueError as e:
            letzter = e
        pos = t.find("{", pos + 1)
    raise ValueError(f"kein gültiges JSON-Objekt: {letzter}")


def drehbuch_schema(stil):
    """JSON-Schema des Drehbuchs (Tool-Eingabe); Feinprüfung bleibt pruefe_drehbuch."""
    szene = {"type": "object", "properties": {
        "bildtext": {"type": "string", "description": "on-screen text, max 12 words, *asterisks* around 1-2 key words"},
        "sprechertext": {"type": "string", "description": f"one spoken sentence, 8-{MAX_WOERTER_SZENE} words, hard limit {MAX_WOERTER_SZENE} words"}},
        "required": ["bildtext", "sprechertext"]}
    if stil == "A":
        szene["properties"]["code"] = {"type": "string", "description": "optional prompt, command or formula typed in the terminal"}
        szene["properties"]["liste"] = {"type": "array", "minItems": 2, "maxItems": 4,
                                        "items": {"type": "string", "maxLength": 28}}
    return {"type": "object", "properties": {
        "stil": {"type": "string", "enum": [stil]},
        "thema_id": {"type": "string"},
        "hook": {"type": "string", "description": "spoken opening line, max 10 words; counts towards the total spoken words"},
        "titel_hook": {"type": "string", "description": "on-screen cover text, max 7 words"},
        "szenen": {"type": "array", "minItems": 3, "maxItems": 5, "items": szene},
        "caption": {"type": "string", "description": "1-2 sentences, no hashtags, no links"},
        "hashtags": {"type": "array", "items": {"type": "string", "pattern": r"^#\w+$"}}},
        "required": ["stil", "thema_id", "hook", "titel_hook", "szenen", "caption", "hashtags"]}


def _prompt(stil, thema, nische, ziel, hook_art=None):
    system = (
        "You write scripts for short faceless Instagram Reels in English. Niche: " + nische + ". "
        "Be factually correct, practical, no hype, no ads, no links, no calls to buy, no quotes with attributed names. "
        "Answer with ONE JSON object only, no prose."
    )
    user = (
        f"Style {stil}: {STIL_BESCHREIBUNG[stil]}\n"
        f"Topic: {thema['thema']}\nFacts you may use (do not invent others): {thema.get('fakten', '')}\n\n"
        "JSON schema: {\"stil\": \"" + stil + "\", \"thema_id\": \"" + thema["id"] + "\", "
        "\"hook\": spoken opening line (max 10 words), \"titel_hook\": on-screen cover text (max 7 words), "
        "\"szenen\": [3 to 5 objects {\"bildtext\": max 12 words, " + "\"sprechertext\": 1 sentence, 8-" + str(MAX_WOERTER_SZENE) + " words, "
        + "\"code\": optional formula/command (style A only)}], "
        "\"caption\": 1-2 sentences, no hashtags, no links, \"hashtags\": exactly " + str(ziel) + " strings like #excel}.\n"
        + (f"Hook type for this reel: {HOOK_ARTEN[hook_art]}. " if hook_art in HOOK_ARTEN else "")
        + "Mark 1-2 key words in bildtext and titel_hook with *asterisks*. "
        + f"Total spoken words (hook plus all sprechertext) between {MIN_WOERTER_SPRECHER + 6} and {MAX_WOERTER_SPRECHER - 6}; each sprechertext at most {MAX_WOERTER_SZENE} words (hard limit, count them, shorten sentences). "
        f"Hard limits: every sprechertext at most {MAX_WOERTER_SZENE} words; hook plus all sprechertext together {MIN_WOERTER_SPRECHER}-{MAX_WOERTER_SPRECHER} words."
    )
    return system, user


_OHNE_TOOL_CHOICE = set()   # Modelle, die tool_choice "tool" mit 400 ablehnen (pro Prozess gemerkt)
_NUR_TOOL = "Antworte ausschließlich mit einem Aufruf des Tools drehbuch."


def _anfrage(client, modell, system, user, stil="B"):
    """Drehbuch-dict aus erzwungenem Tool-Use; ohne tool_use-Block der Antworttext (str)."""
    def rufe(erzwingen):
        return client.messages.create(
            model=modell, max_tokens=4000, messages=[{"role": "user", "content": user}],
            system=system if erzwingen else system + "\n" + _NUR_TOOL,
            tools=[{"name": "drehbuch", "description": "Submit the finished reel script.",
                    "input_schema": drehbuch_schema(stil)}],
            tool_choice={"type": "tool", "name": "drehbuch"} if erzwingen else {"type": "auto"})
    if modell in _OHNE_TOOL_CHOICE:
        r = rufe(False)
    else:
        try:
            r = rufe(True)
        except Exception as e:
            if "tool_choice" not in str(e) or getattr(e, "status_code", 400) != 400:
                raise
            log.warning("%s: tool_choice tool nicht unterstützt, nutze auto", modell)
            _OHNE_TOOL_CHOICE.add(modell)
            r = rufe(False)
    for b in r.content:
        if getattr(b, "type", "") == "tool_use" and isinstance(getattr(b, "input", None), dict):
            return b.input
    return "".join(b.text for b in r.content if getattr(b, "type", "") == "text")


def _reparatur_prompt(user, d, probleme):
    return (user + "\n\nYour previous script:\n" + json.dumps(d, ensure_ascii=False)
            + "\n\nIt failed these checks:\n- " + "\n- ".join(probleme)
            + "\n\nFix only these points, shorten sentences, keep every limit "
              f"(each sprechertext at most {MAX_WOERTER_SZENE} words, hook plus all sprechertext "
              f"{MIN_WOERTER_SPRECHER}-{MAX_WOERTER_SPRECHER} words). Return the complete corrected script.")


def beispiel_drehbuch(stil, root=ROOT):
    return json.loads((Path(root) / "beispiele" / f"drehbuch_{stil}.json").read_text(encoding="utf-8"))


def erzeuge_drehbuch(stil, thema, config, env, client=None, nische="", root=ROOT, hook_art=None):
    """Drehbuch-Dict. Ohne ANTHROPIC_API_KEY (und ohne client): Beispiel-JSON."""
    if stil not in STILE:
        raise DrehbuchFehler(f"Unbekannter Stil: {stil}")
    if client is None:
        key = env.get("ANTHROPIC_API_KEY")
        if not key:
            log.warning("ANTHROPIC_API_KEY fehlt: nutze beispiele/drehbuch_%s.json", stil)
            return beispiel_drehbuch(stil, root)
        import anthropic
        client = anthropic.Anthropic(api_key=key)
    system, user = _prompt(stil, thema, nische, config.get("ziel_hashtags", 5), hook_art)
    modelle = [config.get("modell", "claude-haiku-5-5"), config.get("modell_stark", "claude-sonnet-5-5")]
    fehler = []
    for modell in modelle:
        frage = user
        for _ in range(3):   # 1 Anfrage + bis zu 2 Reparaturen je Modell, gesamt höchstens 6 Aufrufe
            try:
                roh = _anfrage(client, modell, system, frage, stil)
                if isinstance(roh, dict):
                    d = roh
                else:
                    try:
                        d = _json_aus_text(roh)
                    except ValueError:
                        log.warning("Antwortanfang (%s): %r", modell, roh[:300])
                        raise
            except Exception as e:  # kaputtes JSON oder API-Fehler -> neue Anfrage
                fehler.append(f"{modell}: {e}")
                log.warning("Drehbuch-Versuch fehlgeschlagen (%s): %s", modell, e)
                frage = user
                continue
            probleme = pruefe_drehbuch(d, stil, config.get("sperrwoerter", []), config.get("max_hashtags", 30))
            if not probleme:
                d["stil"], d["thema_id"] = stil, thema["id"]
                return d
            fehler.append(f"{modell}: " + "; ".join(probleme))
            log.warning("Schema-Prüfung fehlgeschlagen (%s): %s", modell, probleme)
            frage = _reparatur_prompt(user, d, probleme)
    raise DrehbuchFehler("Kein gültiges Drehbuch: " + " | ".join(fehler))
