"""Story-Drehbuch fuer den 3D-Arm `figur`: kurze Alltagsgeschichte, Erzaehlerin (Ich-Form) ist genervt von ihrem Freund,
vorwurfsvoll-sarkastisch, Formel 'Of course he ...', trockene Pointe am Ende.

schreibe_story(root, seed, *, client=None) -> Drehbuch-dict wie bei R1 (hook, titel_hook, szenen[{bildtext, sprechertext}], outro,
caption, hashtags) plus `story: {"szenen": [{"set", "figuren", "satz"}]}` und `nische: "beziehung"`.
Der Anlass kommt aus content/story_anlaesse.json (Seed waehlt). Jeder Fehler (kein Schluessel, API, Pruefung) -> DreidFehler."""
import json
import logging
import os
import re
from pathlib import Path

from . import pruefen, texte
from .dreid import DreidFehler
from .konfig import lade_config

log = logging.getLogger(__name__)

SETS = ("apartment", "kitchen", "supermarket", "checkout", "sofa", "car", "bedroom", "restaurant")
FIGUREN = ("you", "partner", "friend", "cashier", "neighbor", "waiter", "parent")
MIN_SZENEN, MAX_SZENEN = 6, 14
# Sprechtempo ca. 0,40 s je Wort bei Tempo 0,92 (gemessen: 80 Woerter = 32,3 s), max_dauer 35 s, figur kuerzt nicht:
# 78 Woerter + Outro (max 9) bleiben knapp unter der Grenze
MIN_WOERTER, MAX_WOERTER = 55, 78
MAX_WOERTER_HOOK = 10
MIN_FORMEL = 2           # 'Of course' mindestens so oft im Sprechtext (Prompt verlangt 3)
OUTRO_MAX_WOERTER = 9
VERSUCHE = 3
MAX_TOKENS = 3000
NISCHE = "beziehung"
ANLASS_PFAD = "content/story_anlaesse.json"
HASHTAGS_STANDARD = ["#relationships", "#boyfriend", "#couplehumor", "#relatable", "#storytime"]


def lade_anlaesse(root):
    try:
        daten = json.loads((Path(root) / ANLASS_PFAD).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise DreidFehler(f"Anlaesse nicht lesbar: {type(e).__name__}") from e
    out = [a for a in daten if isinstance(a, dict) and isinstance(a.get("id"), str) and isinstance(a.get("anlass"), str)] \
        if isinstance(daten, list) else []
    if len(out) < 30:
        raise DreidFehler(f"{ANLASS_PFAD}: mindestens 30 Anlaesse erwartet, {len(out)} gefunden")
    return out


def waehle_anlass(root, seed):
    a = lade_anlaesse(root)
    return a[int(seed) % len(a)]


def story_schema():
    szene = {"type": "object", "required": ["set", "figuren", "satz"], "properties": {
        "set": {"type": "string", "enum": list(SETS), "description": "the place of this scene"},
        "figuren": {"type": "array", "minItems": 1, "maxItems": 3, "items": {"type": "string", "enum": list(FIGUREN)},
                    "description": "who is visible, 1-3 roles; 'you' is the main character"},
        "satz": {"type": "string", "description": "the sentence(s) spoken over this scene, 6-14 words, first person, short sentences with full stops"}}}
    return {"type": "object", "required": ["titel", "szenen", "outro_sprech", "outro_bild", "caption", "hashtags"], "properties": {
        "titel": {"type": "string", "description": "title card, max 7 words, 1-2 key words in *asterisks*"},
        "szenen": {"type": "array", "minItems": MIN_SZENEN, "maxItems": MAX_SZENEN, "items": szene},
        "outro_sprech": {"type": "string", "description": f"closing line, max {OUTRO_MAX_WOERTER} words, e.g. asking viewers to send it to someone"},
        "outro_bild": {"type": "string", "description": "closing line as on-screen text, max 8 words, one *key word*"},
        "caption": {"type": "string", "description": "1-2 short sentences, no hashtags, no links"},
        "hashtags": {"type": "array", "items": {"type": "string"}, "minItems": 3, "maxItems": 5}}}


def _prompt(anlass):
    system = (
        "You write very short comedy stories for an Instagram Reel. The narrator is a woman who is fed up with her boyfriend. "
        "She has no patience left for him. She tells the story in the first person ('I', 'he'), in the present tense. "
        "Tone: reproachful, sarcastic, dry. Never shouting, never cruel: the annoyance is tired and exact, like someone who has seen it a hundred times. "
        "Recurring formula: the sentence 'Of course he ...' returns at least three times, for example 'Of course he forgot.' or 'Of course he did.' "
        "Always write 'Of course.' or 'Of course he ...' so that it can stand as its own short sentence. "
        "The story is one small everyday situation that gets a little worse with every scene. The last scene is a dry punchline: one short, flat sentence, no exclamation mark. "
        "The text is read aloud by a speech engine, so punctuation steers the stress. Write short sentences of 2-7 words. "
        "End a sentence with a full stop whenever you want a pause or a stress: put a full stop, not a comma, before the punchline and before 'Of course'. "
        "No exclamation marks, no question marks in the punchline, no dashes, no brackets, no ellipsis, no colons, no emoji, no numerals (write numbers as words). "
        "It is shown as simple clay-like figures in toy-box sets, cut every 2-4 seconds, so every scene is one clear picture. "
        "Rules: invent everything. No real names, no brands, no products, no places, no quotes from existing shows or videos. "
        "No insults, nothing mean about any group of people, nothing about his body or his family: the annoyance is about what he does, not what he is. "
        "Figures are only roles: 'you' is the narrator herself (the figure that tells the story), 'partner' is her boyfriend. "
        "No hashtags or links in the story. Never ask for comments or DMs.")
    user = (f"Situation (the annoying thing about her boyfriend): {anlass}\n\n"
            f"Write the story with {7}-{10} scenes. The spoken text of all scenes together is {56}-{72} words. "
            f"The first scene's sentence is the hook: at most {MAX_WOERTER_HOOK} words, it starts with 'Of course he' and makes the viewer curious. "
            "Each scene: a set, 1-3 figures that are visible, and the sentence spoken over it (6-14 words, as two or three short sentences). "
            "The sentence must tell something the picture can show. Sentences stay in first person ('I', 'he', 'my'); never address the viewer as 'you'. "
            "The 'Of course he ...' sentence returns in at least three different scenes. The last scene carries the dry punchline. "
            f"Available sets: {', '.join(SETS)}. Available figures: {', '.join(FIGUREN)}. "
            "Also write a title card, a short caption (no hashtags) and 3-5 hashtags.")
    return system, user


def woerter(text):
    return sum(1 for w in str(text or "").split() if any(c.isalnum() for c in w))


def pruefe_story(d, sperrwoerter=(), max_hashtags=5):
    """Fehlerliste (leer = ok) fuer die Modellausgabe."""
    if not isinstance(d, dict):
        return ["Antwort ist kein Objekt"]
    f = []
    sz = d.get("szenen")
    if not isinstance(sz, list) or not MIN_SZENEN <= len(sz) <= MAX_SZENEN:
        return [f"szenen: {MIN_SZENEN} bis {MAX_SZENEN} erwartet"]
    n = 0
    for i, s in enumerate(sz, 1):
        if not isinstance(s, dict):
            f.append(f"szene {i}: kein Objekt")
            continue
        if s.get("set") not in SETS:
            f.append(f"szene {i}: set {s.get('set')!r} nicht in {', '.join(SETS)}")
        fg = s.get("figuren")
        if not (isinstance(fg, list) and 1 <= len(fg) <= 3 and all(x in FIGUREN for x in fg) and len(set(fg)) == len(fg)):
            f.append(f"szene {i}: figuren 1-3 verschiedene aus {', '.join(FIGUREN)}")
        sa = s.get("satz")
        if not isinstance(sa, str) or not sa.strip():
            f.append(f"szene {i}: satz fehlt")
        else:
            n += woerter(sa)
    if not MIN_WOERTER <= n <= MAX_WOERTER:
        f.append(f"Sprechtext {n} Woerter, erwartet {MIN_WOERTER}-{MAX_WOERTER}")
    if isinstance(sz[0], dict) and isinstance(sz[0].get("satz"), str) and woerter(sz[0]["satz"]) > MAX_WOERTER_HOOK:
        f.append(f"erster Satz (Hook) ueber {MAX_WOERTER_HOOK} Woerter")
    if sum(len(re.findall(r"\bof course\b", str(s.get("satz", "")).lower())) for s in sz if isinstance(s, dict)) < MIN_FORMEL:
        f.append(f"Formel 'Of course he ...' mindestens {MIN_FORMEL} mal im Sprechtext erwartet")
    for k in ("titel", "caption"):
        if not isinstance(d.get(k), str) or not d[k].strip():
            f.append(f"{k} fehlt")
    for k, mx in (("outro_sprech", OUTRO_MAX_WOERTER), ("outro_bild", 14)):
        if not isinstance(d.get(k), str) or not d[k].strip() or woerter(d[k]) > mx:
            f.append(f"{k}: 1-{mx} Woerter erwartet")
    ht = d.get("hashtags")
    if not isinstance(ht, list) or not ht or not all(isinstance(h, str) and re.fullmatch(r"#\w+", h) for h in ht):
        f.append("hashtags: Liste aus #wort erwartet")
    elif len(ht) > max_hashtags:
        f.append("zu viele hashtags")
    sichtbar = [d.get("titel"), d.get("caption"), d.get("outro_sprech"), d.get("outro_bild")] + \
               [s.get("satz") for s in sz if isinstance(s, dict)]
    for t in sichtbar:
        if isinstance(t, str):
            f += [x for x in pruefen.pruefe_caption(t, sperrwoerter, max_hashtags) if "Hashtags" not in x]
    f += texte.floskel_fehler(sichtbar)
    f += texte.kommentar_fehler(sichtbar)
    return f


def _kuerze_bildtext(satz, maxlen=88):
    satz = " ".join(satz.split())
    if len(satz) <= maxlen:
        return satz
    return satz[:maxlen].rsplit(" ", 1)[0].rstrip(",;:") + "..."


def baue_drehbuch(d, anlass, seed):
    """Modellausgabe (geprueft) -> Drehbuch-dict im R1-Format plus story/nische."""
    sz = [{"set": s["set"], "figuren": list(s["figuren"]), "satz": " ".join(s["satz"].split())} for s in d["szenen"]]
    hashtags = [h for h in d["hashtags"]][:5]
    return {
        "stil": "B", "thema_id": f"story-{anlass['id']}", "nische": NISCHE,
        "hook": sz[0]["satz"], "titel_hook": " ".join(d["titel"].split()),
        "szenen": [{"bildtext": _kuerze_bildtext(s["satz"]), "sprechertext": s["satz"]} for s in sz],
        "outro": {"bild": " ".join(d["outro_bild"].split()), "sprech": " ".join(d["outro_sprech"].replace("*", "").split())},
        "caption": " ".join(d["caption"].split()), "hashtags": hashtags,
        "story": {"szenen": sz, "anlass": anlass["id"], "seed": int(seed)},
    }


def _client(client):
    if client is not None:
        return client
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        raise DreidFehler("kein ANTHROPIC_API_KEY: Story nicht erzeugt")
    try:
        import anthropic
        return anthropic.Anthropic(api_key=key)
    except Exception as e:
        raise DreidFehler(f"anthropic-Client nicht erstellbar: {type(e).__name__}") from e


def schreibe_story(root, seed, *, client=None):
    root = Path(root)
    anlass = waehle_anlass(root, seed)
    try:
        config = lade_config(root / "config.yaml") if (root / "config.yaml").is_file() else {}
    except Exception:
        config = {}
    sperr, mh = config.get("sperrwoerter", []), config.get("max_hashtags", 5)
    modelle = [config.get("modell_stark", "claude-sonnet-5-5"), config.get("modell", "claude-haiku-5-5")]
    cl = _client(client)
    system, user = _prompt(anlass["anlass"])
    schema = story_schema()
    frage, fehler = user, []
    for versuch in range(VERSUCHE):
        modell = modelle[0] if versuch < VERSUCHE - 1 or len(modelle) < 2 else modelle[1]
        try:
            roh = texte._anfrage(cl, modell, system, frage, "B", schema, tool="story", root=root, modul="dreid_story",
                                 max_tokens=MAX_TOKENS, kosten_extra={"versuch": versuch + 1, "anlass": anlass["id"]})
            d = roh if isinstance(roh, dict) else texte._json_aus_text(roh)
        except Exception as e:
            fehler.append(f"{modell}: {type(e).__name__}: {str(e)[:120]}")
            log.warning("Story-Versuch %d fehlgeschlagen: %s", versuch + 1, fehler[-1])
            continue
        probleme = pruefe_story(d, sperr, mh)
        if not probleme:
            return baue_drehbuch(d, anlass, seed)
        fehler.append("; ".join(probleme)[:300])
        log.warning("Story-Pruefung (Versuch %d): %s", versuch + 1, fehler[-1])
        frage = (user + "\n\nYour previous script had these problems, fix them and call the tool again with the complete script:\n- "
                 + "\n- ".join(probleme))
    raise DreidFehler("Kein gueltiges Story-Drehbuch: " + " | ".join(fehler))
