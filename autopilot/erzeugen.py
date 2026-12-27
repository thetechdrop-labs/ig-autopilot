"""Post erzeugen (Reel oder Karussell) und Beispiel-Post."""
import copy
import hashlib
import json
import logging
import os
import re
import struct
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from datetime import date, datetime, timezone

from . import breitentest, hintergrund3d, karussell, lernen, optimierung, pruefen, reel, texte
from .konfig import ROOT

log = logging.getLogger(__name__)


@dataclass
class Post:
    art: str                 # "karussell" | "reel"
    hook: str
    caption: str             # fertige Caption inkl. Hashtags
    medien: list             # Karussell: JPEG-Pfade; Reel: [MP4-Pfad]
    alt_texte: list = field(default_factory=list)
    cover: object = None     # optional JPEG für Reel
    ai_generated: bool = False
    stil: object = None      # Reel: "A" | "B"
    thema_id: object = None
    stimme: object = None
    hook_art: object = None
    saeule: object = None
    dauer: object = None
    laenge: object = None    # Reel: "kurz" | "lang" (A/B Reel-Länge)
    tempo: object = None     # Reel: "normal" | "schnell" (A/B Sprechtempo)
    tempo_wert: object = None  # Reel: tatsächlich verwendetes Tempo (Zahl, nach Kürzung ein anderer als TEMPOS[tempo]); `tempo` bleibt der Arm
    design: object = None
    qualitaet: object = None  # Note des Qualitäts-Gates (Schnitt 1-10, 1 Nachkommastelle) oder None
    hook_formel: object = None  # Id aus dem Playbook (F1-F12) oder None ohne Playbook
    format: object = None     # Format aus config.format_anteile (R1/R2/R3, C1/C2) -> Log-Feld `format`
    remix: object = None      # media_id des Gewinners, falls dieser Post ein Outlier-Remix ist
    untertitel: object = None  # Reel: Untertitel-Variante (nur per erzwingen im Dry-Run, sonst None)
    hooktext: object = None    # Reel: Hook-Text Szene 1 "kurz" (<= 4 Wörter) | "lang" (A/B)
    beat: object = None        # Reel: Bild-Beat-Variante (nur per erzwingen im Dry-Run, sonst None)
    beats_ok: object = None    # Reel: Anzahl überlebender Beat-Szenen (R4: zustand, beat=mockup: ui), sonst None
    woerter: object = None     # Reel: gesprochene Wörter (hook + sprechertext) des ersten Drehbuchs
    woerter_gekuerzt: object = None  # Reel: Wörter nach LLM-Kürzung, None = nicht gekürzt
    dauer_erste_synthese: object = None  # Reel: Sprechdauer der ersten Synthese in s (vor Kürzung/Notnagel)
    qualitaet_vor_kuerzung: object = None  # Reel: True, wenn `qualitaet` zum Text vor der LLM-Kürzung gehört, sonst None
    schluss: object = None     # Reel: Schlussanlass "schicken" | "frage" | "serie" (Log-Feld `schluss`), sonst None
    verworfen: object = None   # Thema-IDs, die in diesem Lauf durchgefallen sind (Note unter Mindestnote oder Inhaltsfehler) -> Log-Feld `verworfen`
    quelle_drehbuch: object = None  # Breitentest: "vorrat" | "live", sonst None
    wort: object = None        # Breitentest: Wort, das wirklich im Reel steht (Bild, Sprache, Caption), sonst None
    dreid: object = None       # 3D-Reel: "mg" | "figur", sonst None
    render_s: object = None    # 3D-Reel: Blender-Renderzeit in s
    render_engine: object = None  # 3D-Reel: Blender-Engine (CYCLES, BLENDER_EEVEE_NEXT ...)
    nische: object = None      # 3D-Reel figur: Nische aus dem Story-Drehbuch
    stadt: object = None       # Serie Barkington: Log-Felder (nische, serie, linie, folge, ...), sonst None
    song: object = None        # Serie, Folge mit Song laut Plan: {"audio_id", "titel", "audio_volume", "datei": MP4 ohne Musik oder None}
    hintergrund: object = None         # Reel: "standard" | "3d_<motiv>" (bewegter Blender-Loop), Log-Feld `hintergrund`
    hintergrund_fehler: object = None  # Reel: Kurztext, wenn der Loop nicht nutzbar war (normaler Hintergrund), sonst None


def waehle_hintergrund(config, env, plan, saeule, thema_id, hook, vorrat=None, datum=None):
    """Motiv des 3D-Hintergrunds (code|licht|desk) oder None (Schalter HG3D_AN aus, oder dieses Reel gehört zur Standard-Hälfte).
    Hälfte: mit bekanntem Slot (Planzeile) Slotnummer-Parität in der sortierten 2D-Tagesliste plus Plantag (bei 14 Slots genau 7,
    am Folgetag die andere Hälfte); ohne Slot der im Vorrat mitgeführte Wert `hg3d`, sonst sha1(datum|thema|hook)."""
    if not hintergrund3d.aktiv(env):
        return None
    try:
        drei = None
        if plan and plan.get("slot"):
            b = breitentest._block(config) or {}
            slots = (set(breitentest._basis(config)) | set(b.get("zusatz", []))) - set(breitentest.dreid_slots(config))
            drei = hintergrund3d.ist_3d_slot(plan.get("slot"), plan.get("tag"), slots)
        if drei is None and isinstance(vorrat, dict) and vorrat.get("hg3d") in ("3d", "standard"):
            drei = vorrat["hg3d"] == "3d"
        if drei is None:
            drei = hintergrund3d.ist_3d_hash(datum or datetime.now(timezone.utc).strftime("%Y-%m-%d"), thema_id, hook)
        return hintergrund3d.motiv_fuer(saeule, config) if drei else None
    except Exception as e:   # nie ein Ausfall wegen des Hintergrunds
        log.warning("Hintergrund-Wahl fehlgeschlagen (%s): Standard", type(e).__name__)
        return None


def _eintraege(log_pfade, art):
    """Erfolgreiche Log-Einträge der Art (Rotationszähler je Art)."""
    out = []
    for p in log_pfade:
        out += [e for e in pruefen.lese_log(p) if e.get("art") == art and not e.get("fehler")]
    return out


def _reels(log_pfade):
    return _eintraege(log_pfade, "reel")


def waehle_stil(config, eintraege):
    """Stil des nächsten Reels: stile[Anzahl bisheriger Reels % Anzahl Stile]."""
    stile = config.get("stile") or list(texte.STILE)
    return stile[len(eintraege) % len(stile)]


ERZWINGEN_SCHLUESSEL = ("format", "design", "stil", "laenge", "tempo", "untertitel", "beat", "einstieg", "hooktext", "saeule", "hook_formel")
_ERZWINGEN_WERT = re.compile(r"^[A-Za-z0-9_-]+$")


def parse_erzwingen(text, dry_run):
    """`format=R4,beat=mockup` -> dict. Nur im Dry-Run wirksam (sonst {} + ::warning::). Unbekannte Schlüssel und Werte
    außerhalb [A-Za-z0-9_-] werden verworfen."""
    text = (text or "").strip()
    if not text:
        return {}
    if not dry_run:
        print("::warning::ERZWINGEN wird nur im Dry-Run ausgewertet und ignoriert", flush=True)
        return {}
    out = {}
    for teil in text.split(","):
        k, _, v = teil.partition("=")
        k, v = k.strip(), v.strip()
        if k in ERZWINGEN_SCHLUESSEL and _ERZWINGEN_WERT.match(v):
            out[k] = v
        else:
            log.warning("ERZWINGEN: Eintrag verworfen (%s)", k[:20])
    return out


def hook_art_index(n):
    """Zyklusposition der Hook-Art: Block je 4 Reels (n // 4), je 24 Reels um einen Block versetzt (n // 24).
    Vorher n // 2 im Takt von Tempo (n // 2): bei 2 oder 4 Hook-Arten völlig gekoppelt, mit 3 Arten an den Stil-Zyklus
    (n % 3) gekoppelt (Stil B nie mit Hook-Art 2). Block 4 deckt Tempo, Untertitel und Beat ab (alle 3 Arten schon in 12 Reels),
    der Versatz entkoppelt von Hooktext (n // 4), Stil (n % 3) und Länge: jede Paarung kommt über einen Zyklus
    (72 Reels bei 3 Arten) gleich oft vor, Tempo x Hook-Art x Hooktext jede Kombination gleich oft."""
    return n // 4 + n // 24


def stimme_index(n):
    """Zyklusposition der Stimme: n % 4 mit Versatz um 1 je 8 Reels. Vorher n % 4 allein: bei Stimmen [adam, michael, adam, george] hing
    die Stimme voll an Tempo, Untertitel und Beat (adam immer "gruppe"). Der Versatz kippt die Parität je 8 Reels, so dass jede
    Paarung mit allen anderen Dimensionen im Verhältnis der Gewichte vorkommt (voller Zyklus 288 Reels, geprüft im Kopplungstest)."""
    return n + n // 8


def laenge_index(n):
    """Zyklusposition der Länge: n // 3 + n // 4. Vorher n // 3 allein: Wechsel je 3 Reels bei Untertitel n % 2 ergab 2:1 statt
    gleich oft. Der n // 4-Term (Block je 4) macht Länge unabhängig von Untertitel, Tempo, Beat, Hooktext, Stil und Stimme."""
    return n // 3 + n // 4


def waehle_varianten(config, n):
    """(stil, stimme, hook_art) für das n-te Reel. Hook-Art wechselt blockweise (hook_art_index), nicht im Takt von Tempo/Stil."""
    stile = config.get("stile") or list(texte.STILE)
    stimmen = config.get("stimmen") or [config.get("stimme", "am_adam")]
    arten = list(texte.inhalt(config)["hook_arten"])
    return stile[n % len(stile)], stimmen[stimme_index(n) % len(stimmen)], arten[hook_art_index(n) % len(arten)]


def waehle_varianten_leistung(config, n, insights, datum=None):
    """Wie waehle_varianten, aber leistungsabhängig (optimierung.waehle, nur Reel-Insights), sobald genug Insights vorliegen."""
    datum = datum or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    stile = config.get("stile") or list(texte.STILE)
    stimmen = config.get("stimmen") or [config.get("stimme", "am_adam")]
    arten = list(texte.inhalt(config)["hook_arten"])
    # Hook-Art: Zyklusposition hook_art_index(n) statt n (siehe dort)
    return (optimierung.waehle("stil", stile, n, insights, config, datum, n, "reel"),
            optimierung.waehle("stimme", stimmen, stimme_index(n), insights, config, datum, n, "reel"),
            optimierung.waehle("hook_art", arten, hook_art_index(n), insights, config, datum, n, "reel"))


def waehle_laenge(config, n, insights=(), datum=None):
    """Reel-Länge `kurz`|`lang` (config `laengen`, Rückfall beide): zyklisch über laenge_index (n // 3 + n // 4, nicht an Stil, Stimme oder Untertitel gekoppelt),
    leistungsabhängig wie die anderen Varianten. Unbekannte Werte werden verworfen."""
    namen = [x for x in (config.get("laengen") or ["kurz", "lang"]) if x in texte.LAENGEN] or ["kurz"]
    datum = datum or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    try:
        return optimierung.waehle("laenge", namen, laenge_index(n), insights, config, datum, n, "reel")
    except Exception as e:
        log.warning("Längen-Rotation nicht möglich (%s): zyklisch", type(e).__name__)
        return namen[laenge_index(n) % len(namen)]


def waehle_tempo(config, n, insights=(), datum=None):
    """Sprechtempo der Reels: fest `fix` (11.12., Viral-Umbau; A/B normal/schnell beendet, Kalibrierung im Pilot in reel.TEMPOS).
    Signatur wie früher; das Feld `tempo` wird weiter geloggt. --erzwingen tempo=normal|schnell bleibt im Dry-Run möglich."""
    return "fix"


UNTERTITEL = ("gruppe", "zeile")


def waehle_hooktext(config, n, insights=(), datum=None):
    """Hook-Text Szene 1 `kurz`|`lang` (config `hooktexte`): zyklisch über n // 4 (Block je 4 Reels), damit gegen Tempo n // 2, Länge (laenge_index),
    Untertitel n % 2 und Beat (n + 1) // 2 über einen Zyklus alle Paare vorkommen (keine vollständige Kopplung),
    leistungsabhängig wie die anderen Varianten. Unbekannte Werte werden verworfen."""
    namen = [x for x in (config.get("hooktexte") or list(texte.HOOKTEXTE)) if x in texte.HOOKTEXTE] or ["lang"]
    datum = datum or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    try:
        return optimierung.waehle("hooktext", namen, n // 4, insights, config, datum, n, "reel")
    except Exception as e:
        log.warning("Hooktext-Rotation nicht möglich (%s): zyklisch", type(e).__name__)
        return namen[(n // 4) % len(namen)]
BEATS = ("text", "mockup")


def waehle_untertitel(config, n, insights=(), datum=None):
    """Untertitel-Variante `gruppe`|`zeile` (config `untertitel`): zyklisch n % 2, leistungsabhängig wie die anderen Varianten."""
    namen = [x for x in (config.get("untertitel") or list(UNTERTITEL)) if x in UNTERTITEL] or ["gruppe"]
    datum = datum or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    try:
        return optimierung.waehle("untertitel", namen, n, insights, config, datum, n, "reel")
    except Exception as e:
        log.warning("Untertitel-Rotation nicht möglich (%s): zyklisch", type(e).__name__)
        return namen[n % len(namen)]


def waehle_beat(config, n, insights=(), datum=None):
    """Bild-Beat `text`|`mockup` (config `beats`): zyklisch (n + 1) // 2 (gegen Tempo n // 2 und Untertitel n % 2 verschoben,
    damit alle Paare vorkommen), leistungsabhängig wie die anderen Varianten."""
    namen = [x for x in (config.get("beats") or list(BEATS)) if x in BEATS] or ["text"]
    datum = datum or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    try:
        return optimierung.waehle("beat", namen, (n + 1) // 2, insights, config, datum, n, "reel")
    except Exception as e:
        log.warning("Beat-Rotation nicht möglich (%s): zyklisch", type(e).__name__)
        return namen[((n + 1) // 2) % len(namen)]


def waehle_design(config, art, n, insights):
    """Name des Designs. Reels: fest `glow` (config `design_reel`, 11.12. Viral-Umbau: dunkel, Bewegung ab Frame 0); Karussell: zyklisch,
    leistungsabhängig sobald jede Variante genug Insights dieser Art hat."""
    namen = list(reel.lade_designs(config))   # "standard" zuerst
    if art == "reel":
        fest = str(config.get("design_reel") or "glow")
        return fest if fest in namen else "glow" if "glow" in namen else namen[0]
    datum = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    try:
        return optimierung.waehle("design", namen, n, insights, config, datum, n, art)
    except Exception as e:
        log.warning("Design-Rotation nicht möglich (%s): zyklisch", type(e).__name__)
        return namen[n % len(namen)]


def _score(t):
    s = t.get("viral_score")
    return s if isinstance(s, (int, float)) and not isinstance(s, bool) else 0


def gesperrte_themen(eintraege, heute=None):
    """Thema-IDs aus den `verworfen`-Feldern des Logs, 14 Tage ab Datum der Zeile (texte.gesperrte_ids; Zeile ohne Datum: gilt
    weiter; alte Zeilen ohne Feld, kaputte Werte: ignoriert)."""
    return texte.gesperrte_ids(eintraege, heute)


def waehle_thema(themen, eintraege, heute=None, ausser=(), fmt=None, gesperrt=None, mit_details=False):
    """Nächstes Thema: freie v2-Themen (version 2, nicht abgelaufen) nach viral_score absteigend, ohne dieselbe Säule wie
    der letzte Log-Eintrag (falls es eine andere gibt); gibt es kein freies v2, die freien v1 (Reihenfolge der Datei) mit
    derselben Säulen-Regel; sind alle benutzt, das am seltensten benutzte (abgelaufene News zuletzt). `ausser`: Thema-IDs.
    `gesperrt`: Thema-IDs, die in einem früheren Lauf durchgefallen sind (Standard: `verworfen` aus `eintraege`); sind alle
    gesperrt, gilt die bisherige Wahl ohne Sperre.
    `mit_details`: reiche Themen vor v2-Themen mit zu wenig Einzelheiten (texte.zu_wenig_details); arme dienen als Rückfall.
    `fmt`: Themen, deren `format_eignung` (Liste) das Format nennt, gehen vor (gibt es keine, gilt die bisherige Wahl)."""
    heute = heute or date.today()
    n = Counter(e.get("thema") for e in eintraege)
    letzte = next((e.get("saeule") for e in reversed(eintraege) if e.get("saeule")), None)
    gesperrt = gesperrte_themen(eintraege, heute) if gesperrt is None else set(gesperrt)
    ohne = [t for t in themen if t["id"] not in ausser]

    def reich(kand):   # v2-Themen mit wenig Einzelheiten (texte.zu_wenig_details) nur als Rückfall, sie bleiben erlaubt
        return [t for t in kand if not texte.zu_wenig_details(t)] if mit_details else kand
    frei = [t for t in ohne if t["id"] not in gesperrt]
    pool = reich(frei) or frei or reich(ohne) or ohne or list(themen)
    gueltig = [t for t in pool if not texte_abgelaufen(t, heute)] or pool

    def mit_rotation(kand):
        return next((t for t in kand if t.get("saeule") != letzte), kand[0])
    v2 = sorted([t for t in gueltig if t.get("version") == 2 and n[t["id"]] == 0], key=lambda t: -_score(t))
    passend = [t for t in v2 if fmt and fmt in (t.get("format_eignung") if isinstance(t.get("format_eignung"), list) else [])]
    v2 = passend or v2
    if v2:
        return mit_rotation(v2)
    v1 = [t for t in gueltig if t.get("version") != 2 and n[t["id"]] == 0]
    if v1:
        return mit_rotation(v1)
    return min(gueltig, key=lambda t: n[t["id"]])


def texte_abgelaufen(t, heute):
    """News mit aktuell_bis vor heute (kein oder ungültiges Datum: nicht abgelaufen)."""
    try:
        return date.fromisoformat(str(t.get("aktuell_bis"))[:10]) < heute
    except ValueError:
        return False


SCHLUESSE = ("schicken", "frage", "serie")   # Schlussanlässe der Reels, im Wechsel


def waehle_schluss(eintraege):
    """(schluss, teil): nächster Schlussanlass nach dem zuletzt veröffentlichten Reel (Zeile mit media_id und Feld `schluss`;
    alte Zeilen ohne Feld zählen nicht, erster Post: "schicken"). teil = Zahl der veröffentlichten Serien-Reels + 1."""
    reels = [e for e in eintraege if isinstance(e, dict) and e.get("art") == "reel" and e.get("media_id")]
    letzter = next((e["schluss"] for e in reversed(reels) if e.get("schluss") in SCHLUESSE), None)
    schluss = SCHLUESSE[(SCHLUESSE.index(letzter) + 1) % len(SCHLUESSE)] if letzter else SCHLUESSE[0]
    return schluss, sum(1 for e in reels if e.get("schluss") == "serie") + 1


def serie_outro(teil):
    """Schluss der Serie ohne Modell: Teil n, Aufruf zum Folgen für Teil n+1."""
    return {"bild": f"Part {teil}. *Follow* for part {teil + 1}", "sprech": f"Part {teil}. Follow for part {teil + 1}."}


def _inhaltsfehler(e):
    """True nur bei einem Fehler, der am Text/Thema liegt (DrehbuchFehler.inhalt), nie bei API-Ausfall."""
    return getattr(e, "inhalt", False) is True


def _mit_themenwechsel(schreibe, thema, themen, alle, mindest, fmt=None, verworfen=None, gesperrt=None):
    """schreibe(thema) -> Drehbuch. Liegt die Gate-Note unter `mindest`: einmal das nächste Thema versuchen und den besseren
    Entwurf nehmen (Note None = kein Gate, gilt als ok). Ein Fehler beim zweiten Thema ändert nichts. Scheitert schon das
    erste Thema am Inhalt (DrehbuchFehler.inhalt), gilt das als Wechsel: das nächste Thema wird versucht (danach höchstens
    noch der Notenwechsel). API-Fehler: kein Wechsel, keine Sperre. `verworfen` (Liste, wird ergänzt): Thema-IDs, die durchgefallen
    sind (Note unter `mindest` oder Inhaltsfehler). `gesperrt`: Sperre aus früheren Läufen (Standard: aus `alle`). (Drehbuch, Thema)."""
    verworfen = [] if verworfen is None else verworfen
    versucht = {thema["id"]}

    def merke(t):
        if t["id"] not in verworfen:
            verworfen.append(t["id"])

    def naechstes():
        return waehle_thema(themen, alle, ausser=versucht | set(verworfen), fmt=fmt, gesperrt=gesperrt, mit_details=True)
    try:
        dreh = schreibe(thema)
    except Exception as e:
        if not _inhaltsfehler(e):
            raise
        merke(thema)
        if len(themen) < 2:
            raise
        log.warning("Inhaltsfehler bei %s (%s): versuche das nächste Thema", thema["id"], str(e)[:120])
        thema = naechstes()
        if thema["id"] in versucht:
            raise
        versucht.add(thema["id"])
        try:
            dreh = schreibe(thema)
        except Exception as e2:
            if _inhaltsfehler(e2):
                merke(thema)
            raise
    q = dreh.get("qualitaet")
    if q is None or q >= mindest:
        return dreh, thema
    merke(thema)
    if len(themen) < 2:
        return dreh, thema
    log.warning("Qualität %.1f unter %.1f bei %s: versuche das nächste Thema", q, mindest, thema["id"])
    anderes = naechstes()
    if anderes["id"] in versucht:
        return dreh, thema
    try:
        dreh2 = schreibe(anderes)
    except Exception as e:
        if _inhaltsfehler(e):
            merke(anderes)
        log.warning("Zweites Thema fehlgeschlagen (%s): nehme den ersten Entwurf", type(e).__name__)
        return dreh, thema
    q2 = dreh2.get("qualitaet")
    if q2 is not None and q2 < mindest:
        merke(anderes)
    if (q2 if q2 is not None else 0) > q:
        return dreh2, anderes
    return dreh, thema


def _mit_design_rueckfall(rendern, designs, name):
    """rendern(design) -> Ergebnis; schlägt es mit einer Variante fehl: 1x neu mit DESIGN_STANDARD. (Ergebnis, Name)."""
    try:
        return rendern(designs[name]), name
    except Exception as e:
        if name == "standard":
            raise
        log.warning("Rendern mit Design %s fehlgeschlagen (%s): neuer Versuch mit standard", name, type(e).__name__)
        return rendern(reel.DESIGN_STANDARD), "standard"


def logge_drehbuch(dreh, art):
    """Fertiges Drehbuch vollständig ins Log (Actions-Gruppe), damit es dort lesbar ist. Nur das Drehbuch, keine Secrets."""
    log.info("::group::Drehbuch %s", art)
    log.info("%s", json.dumps(dreh, ensure_ascii=False, indent=2, default=str))
    log.info("::endgroup::")


def erzeuge_post(art, config, root=ROOT, env=None, log_pfade=(), stil=None, outdir=None, client=None, dry_run=False,
                 plan=None, wort_ok=False, vorrat=None, stadt=None):
    """Reel oder Karussell: Thema + Varianten wählen, Drehbuch (Claude oder Beispiel), rendern.
    Durchgefallene Themen stehen in `post.verworfen`, bei einem Fehler in `exception.verworfen` (run.py loggt sie).
    Breitentest: `plan` (Planzeile) legt Format, Stil, Hook-Formel usw. fest, `vorrat` (Vorratseintrag, schon geprüft) liefert
    Thema und Drehbuch, sonst schreibt `schreibe_testdrehbuch` live; `wort_ok` erlaubt den Wort-Schluss."""
    if stadt:   # Serie Barkington: fertige Folge aus dem Vorrat, nie ein LLM-Aufruf, kein Rückfall
        return _erzeuge_post_stadt(config, root, env, stadt["linie"], stadt["eintraege"], outdir)
    verworfen = []
    try:
        test_kw = {"plan": plan, "wort_ok": wort_ok, "vorrat": vorrat} if plan else {}   # nur im Breitentest (Test-Attrappen kennen sie nicht)
        post = _erzeuge_post(art, config, root, env, log_pfade, stil, outdir, client, dry_run, verworfen, **test_kw)
    except Exception as e:
        try:
            e.verworfen = list(verworfen)
        except Exception:   # Ausnahme ohne Attribute: nichts zu retten
            pass
        raise
    post.verworfen = list(verworfen)
    return post


def _erzeuge_post(art, config, root, env, log_pfade, stil, outdir, client, dry_run, verworfen, plan=None, wort_ok=False, vorrat=None):
    if art not in ("reel", "karussell"):
        raise ValueError(f"Unbekannte Art: {art}")
    env = os.environ if env is None else env
    if art == "reel" and plan and plan.get("dreid") is not None:   # 3D-Reel: eigener Weg, nie _mit_design_rueckfall
        return _erzeuge_post_dreid(config, root, env, log_pfade, outdir, client, verworfen, plan)
    roh = [e for p in log_pfade for e in pruefen.lese_log(p)]
    alle = [e for e in roh if not e.get("fehler")]
    sperre = gesperrte_themen(roh)   # auch Läufe ohne Post (Zeile mit `fehler`) sperren ihre durchgefallenen Themen
    eintraege = [e for e in alle if e.get("art") == art]
    n = len(eintraege)
    try:  # nie ein Post-Ausfall wegen insights.jsonl: sonst bisherige Rotation
        insights = optimierung.lade_insights(Path(root) / "log" / "insights.jsonl")
        insights = optimierung.ergaenze_aus_posts(insights, alle)
    except Exception:
        insights = []
    erz = parse_erzwingen(env.get("ERZWINGEN"), dry_run)
    nische_datei, themen = texte.lade_themen(Path(root) / "themen.json")
    inh = texte.inhalt(config, nische_datei)
    datum = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    try:
        fmt = texte.waehle_format(config, art, n, datum)
    except Exception as e:
        log.warning("Format-Mix nicht möglich (%s): ohne Format", type(e).__name__)
        fmt = None
    ef = erz.get("format")
    if ef and (ef[0] == ("R" if art == "reel" else "C")):   # Reel nur R*, Karussell nur C*
        fmt = ef
    else:
        erz = {k: v for k, v in erz.items() if k != "format"}
    formel = texte.waehle_hook_formel(fmt, n)
    tv = _test_varianten(plan, config) if plan and art == "reel" else None   # Breitentest: Planzeile gewinnt
    if tv:
        fmt, formel = tv["format"], tv["formel"]
    thema = waehle_thema(themen, alle, fmt=fmt, gesperrt=sperre, mit_details=True)
    es = erz.get("saeule")
    if es:   # Dry-Run: nur Themen dieser Säule (themen.json `saeule`); gibt es keine, bleibt die normale Wahl
        passend = [t for t in themen if t.get("saeule") == es]
        if passend:
            thema = waehle_thema(passend, alle, fmt=fmt, gesperrt=sperre, mit_details=True)
        else:
            log.warning("ERZWINGEN saeule=%s: kein Thema mit dieser Säule, normale Wahl", es)
    eh = erz.get("hook_formel")
    if eh:
        if eh in texte.HOOK_FORMELN:
            formel = eh
        else:
            log.warning("ERZWINGEN hook_formel=%s: unbekannte Formel, normale Wahl", eh[:30])
    remix_id, remix_text, remix_thema = None, None, None
    try:   # Outlier-Remix: nie ein Post-Ausfall wegen gewinner.jsonl
        gew = None if (tv or erz.get("format") or erz.get("saeule") or erz.get("hook_formel")) else lernen.waehle_remix(root, datum, art, config, alle)   # erzwungenes Format, Säule oder Hook-Formel gewinnt
        gt = next((t for t in themen if gew and t["id"] == gew.get("thema")), None)
        if gew and gt:
            remix_id, remix_thema, thema, fmt = gew["media_id"], gt["id"], gt, gew["format"]
            pool = texte.HOOK_FORMEL_NEWS if fmt in ("C1", "R2") else texte.HOOK_FORMELN
            neu = [f for f in pool if f != gew.get("hook_formel")] or list(pool)
            formel = neu[n % len(neu)]
            if formel in texte.HOOK_FORMEL_HALB and (n // len(neu)) % 2 == 1:   # F7 halbes Gewicht wie texte.waehle_hook_formel
                formel = neu[(n + 1) % len(neu)]
            remix_text = lernen.REMIX_HINWEIS
            log.info("Remix von %s: Thema %s, Format %s, neue Hook-Formel %s", remix_id, remix_thema, fmt, formel)
    except Exception as e:
        log.warning("Remix nicht möglich (%s): normaler Post", type(e).__name__)
    rx = lambda t: {"remix": remix_text} if remix_text and t["id"] == remix_thema else {}
    mindest = texte._gate_werte(config)[1]
    schluss, teil = waehle_schluss(alle) if art == "reel" else (None, None)
    if tv:
        schluss = tv["schluss"]
    designs = reel.lade_designs(config)
    design = waehle_design(config, art, n, insights)
    pd = plan.get("design") if plan and art == "reel" else None   # Breitentest ab Tag 3: Design je Planzeile (fehlt: design_reel)
    if pd is not None and pd not in designs:
        log.warning("Planzeile design=%s unbekannt: bleibt bei %s", str(pd)[:20], design)
    elif pd is not None:
        design = pd
    if erz.get("design") in designs:
        design = erz["design"]
    kategorie = texte.KATEGORIE.get(thema.get("saeule"), inh["kategorie"])
    ai = bool(config.get("ai_kennzeichnung", True))
    if art == "karussell":
        arten = list(inh["hook_arten"])
        hook_art = optimierung.waehle("hook_art", arten, hook_art_index(n), insights, config,
                                      datetime.now(timezone.utc).strftime("%Y-%m-%d"), n, "karussell")
        dreh, thema = _mit_themenwechsel(
            lambda t: texte.drehbuch_karussell(t, config, env, client=client, nische=inh["nische"], root=root,
                                               hook_art=hook_art, fmt=fmt, formel=formel, **rx(t)), thema, themen, alle, mindest, fmt, verworfen, sperre)
        logge_drehbuch(dreh, art)
        kategorie = texte.KATEGORIE.get(thema.get("saeule"), inh["kategorie"])
        out = Path(outdir or Path(root) / "out" / "karussell")
        (pfade, alts), design = _mit_design_rueckfall(
            lambda d: karussell.erzeuge_karussell(dreh, out, f"karussell_{thema['id']}", d, kategorie, inh["serie"]),
            designs, design)
        log.info("Karussell %s (%s): %d Folien, Design %s", thema["id"], dreh["hook"], len(pfade), design)
        return Post("karussell", dreh["hook"], texte.caption_text(dreh), pfade, alts, ai_generated=ai,
                    thema_id=thema["id"], hook_art=hook_art, saeule=thema.get("saeule"), design=design,
                    qualitaet=dreh.get("qualitaet"), format=fmt, hook_formel=dreh.get("hook_formel"),
                remix=remix_id if thema["id"] == remix_thema else None)
    try:
        v_stil, stimme, hook_art = waehle_varianten_leistung(config, n, insights)
    except Exception as e:
        log.warning("Leistungs-Rotation nicht möglich (%s): bisherige Rotation", type(e).__name__)
        v_stil, stimme, hook_art = waehle_varianten(config, n)
    stil = stil or v_stil
    laenge = waehle_laenge(config, n, insights)
    tempo = waehle_tempo(config, n, insights)
    if erz.get("stil") in texte.STILE:
        stil = erz["stil"]
    if erz.get("laenge") in texte.LAENGEN:
        laenge = erz["laenge"]
    if erz.get("tempo") in reel.TEMPOS:
        tempo = erz["tempo"]
    untertitel = waehle_untertitel(config, n, insights)
    beat = waehle_beat(config, n, insights) if fmt in ("R1", "R2") else None   # R4 hat eigene `zustand`-Beats
    hooktext = waehle_hooktext(config, n, insights) if fmt in ("R1", "R2") else None   # R4/Karussell: eigener Titel
    if erz.get("hooktext") in texte.HOOKTEXTE:
        hooktext = erz["hooktext"]
    if tv:
        stil, stimme, hook_art, untertitel, beat, laenge, hooktext = (tv[k] for k in (
            "stil", "stimme", "hook_art", "untertitel", "beat", "laenge", "hooktext"))
    if fmt == "R4" or design == "glow":   # glow-Design hat eigene feste Titelgrößen: kein hooktext-Test (null, Verhalten wie lang)
        hooktext = None
    if erz.get("untertitel") in UNTERTITEL:
        untertitel = erz["untertitel"]
    if erz.get("beat") in BEATS:
        beat = erz["beat"]
    if fmt == "R4":
        beat, laenge = None, "kurz"
    config = dict(config, stimme=stimme)
    ht_je = {}   # id(Drehbuch) -> hooktext, mit dem genau dieses Drehbuch entstanden ist

    def schreibe(t):
        def ruf(h):
            d = texte.erzeuge_drehbuch(stil, t, config, env, client=client, nische=inh["nische"], root=root,
                                       hook_art=hook_art, fmt=fmt, formel=formel, laenge=laenge, beat=beat, hooktext=h, **rx(t),
                                       schluss=schluss)
            ht_je[id(d)] = h
            return d
        try:
            return ruf(hooktext)
        except texte.DrehbuchFehler as e:
            if hooktext != "kurz":
                raise
            log.warning("Drehbuch mit hooktext=kurz gescheitert (%s): einmal neu mit lang", str(e)[:120])
            return ruf("lang")   # Rückfall nur für dieses Drehbuch

    if vorrat:   # Breitentest: Thema und Drehbuch aus dem Vorrat (run.py hat es geprüft)
        dreh, thema = copy.deepcopy(vorrat["drehbuch"]), copy.deepcopy(vorrat["thema"])
    elif tv:     # Breitentest ohne brauchbaren Vorrat: live, gleiche Funktion wie die Vorproduktion
        e = schreibe_testdrehbuch(plan, config, root, env, roh, vergeben=vorrat_themen(root, plan), client=client, verworfen=verworfen)
        dreh, thema = e["drehbuch"], e["thema"]
        if e.get("remix"):   # Remix-Zeile: Ausreißer im Log (Feld `remix`) wie im normalen Remix-Weg
            remix_id, remix_thema = e["remix"], thema["id"]
    else:
        dreh, thema = _mit_themenwechsel(schreibe, thema, themen, alle, mindest, fmt, verworfen, sperre)
    hooktext = ht_je.get(id(dreh), hooktext)   # hooktext des gewählten Drehbuchs (geloggt und gerendert)
    dreh.pop("wort_schluss", None)   # nie ein Wort-Schluss aus Modell oder Vorrat: nur der Code setzt ihn (unten)
    if schluss == "serie":   # Serie schreibt der Code, nicht das Modell
        dreh["outro"] = serie_outro(teil)
    elif schluss and not reel.outro_aus(dreh):   # outro fehlt/ungültig: alter Schluss (reel.segmente_aus), nicht als Anlass geloggt
        log.warning("Schlussanlass %s: outro fehlt oder ungültig, alter Schluss", schluss)
        schluss = None
    wort = _setze_wort(dreh, root, plan) if tv and wort_ok else None
    logge_drehbuch(dreh, art)
    beats_ok = None
    if fmt == "R4" or beat == "mockup":
        feld = "zustand" if fmt == "R4" else "ui"
        beats_ok = sum(1 for s in dreh.get("szenen", []) if isinstance(s, dict) and s.get(feld))
        if beats_ok == 0:
            log.warning("Kein Beat mit `%s` im Drehbuch übrig (format %s, beat %s)", feld, fmt, beat)
            if fmt != "R4":
                beat = None
    kategorie = texte.KATEGORIE.get(thema.get("saeule"), inh["kategorie"])
    dreh.setdefault("handle", config.get("handle"))
    dreh.setdefault("kategorie", kategorie)
    dreh.setdefault("serie", inh["serie"])
    out = Path(outdir or Path(root) / "out" / "reel")
    def kuerzen(ziel):   # Rückruf für reel.erzeuge_reel (reel.py bleibt ohne LLM); schreibt das Drehbuch neu ins Log
        neu = texte.kuerze_drehbuch(dreh, ziel, config, env, client=client, thema=thema, root=root, laenge=laenge)
        logge_drehbuch(neu, art + " gekürzt")
        return neu

    hg_motiv = waehle_hintergrund(config, env, plan, thema.get("saeule"), thema["id"], dreh.get("hook"), vorrat)
    hg_kw = {"hg3d_motiv": hg_motiv} if hg_motiv else {}   # ohne Schalter/Hälfte: Aufruf wie bisher
    (video, cover, info), design = _mit_design_rueckfall(
        lambda d: reel.erzeuge_reel(dreh, out, config, env, name=f"reel_{stil}_{thema['id']}", datum_index=n,
                                    root=root, design=d, laenge=laenge, tempo=tempo, untertitel=untertitel, hooktext=hooktext,
                                    kuerzen=kuerzen, **hg_kw), designs, design)
    log.info("Reel %s (%s): %.1fs, Hintergrund %s, Design %s", stil, thema["id"], info["dauer"], info["hintergrund"], design)
    return Post("reel", dreh["hook"], _caption(dreh, wort), [video], cover=cover, ai_generated=ai, stil=stil,
                thema_id=thema["id"], stimme=stimme, hook_art=hook_art, saeule=thema.get("saeule"),
                dauer=round(info["dauer"], 1), laenge=None if fmt == "R4" else laenge, tempo=tempo, tempo_wert=info.get("tempo_wert"), design=design, untertitel=untertitel, beat=beat, hooktext=hooktext, beats_ok=beats_ok, qualitaet=dreh.get("qualitaet"), format=fmt, hook_formel=dreh.get("hook_formel"),
                woerter=info.get("woerter"), woerter_gekuerzt=info.get("woerter_gekuerzt"), dauer_erste_synthese=info.get("dauer_erste_synthese"),
                qualitaet_vor_kuerzung=True if dreh.get("qualitaet_vor_kuerzung") else None, schluss=schluss,
                remix=remix_id if thema["id"] == remix_thema else None,
                quelle_drehbuch=("vorrat" if vorrat else "live") if tv else None, wort=wort,
                hintergrund=info.get("hg3d") or "standard", hintergrund_fehler=info.get("hg3d_fehler"))


# ---------- 3D-Reels (Blender): Slots 06:10/18:10, Planfeld `dreid` ----------
DREID_ARTEN = ("mg", "figur")
DREID_ENDE = "2026-12-31"   # letzter Tag der 3D-Slots


def dreid_seed(plan):
    """Stabiler Seed der Story aus Tag und Slot der Planzeile (gleiche Zeile, gleicher Seed)."""
    h = hashlib.sha256(f"{plan.get('tag')}|{plan.get('slot')}".encode("utf-8")).hexdigest()
    return int(h[:8], 16)


def _erzeuge_post_dreid(config, root, env, log_pfade, outdir, client, verworfen, plan):
    """3D-Reel einer Planzeile mit `dreid` mg|figur. mg: R1-Drehbuch wie jede Testzeile (`schreibe_testdrehbuch`); figur: Story
    aus `dreid_story.schreibe_story` (Import erst hier). Rendern über reel.erzeuge_reel(dreid=art), ohne Design-Rückfall:
    jeder Fehler (auch DreidFehler) geht an den Aufrufer, es gibt keinen Ersatzpost."""
    dart = plan.get("dreid")
    if dart not in DREID_ARTEN:
        raise ValueError(f"Unbekannte 3D-Art: {str(dart)[:20]}")
    roh = [e for p in log_pfade for e in pruefen.lese_log(p)]
    alle = [e for e in roh if not e.get("fehler")]
    n = len([e for e in alle if e.get("art") == "reel"])
    tv = _test_varianten(plan, config)
    schluss, thema_id, saeule, thema = None, None, None, None
    config = dict(config, stimme=tv["stimme"])
    if dart == "figur":
        from . import dreid_story
        seed = dreid_seed(plan)
        dreh = dreid_story.schreibe_story(root, seed, client=client)
        dreh = copy.deepcopy(dreh)
        dreh.setdefault("stil", tv["stil"])
        thema_id = dreh.get("thema_id") or f"story_{seed}"
    else:
        e = schreibe_testdrehbuch(plan, config, root, env, roh, vergeben=vorrat_themen(root, plan), client=client, verworfen=verworfen)
        dreh, thema = e["drehbuch"], e["thema"]
        thema_id, saeule = thema["id"], thema.get("saeule")
        teil = waehle_schluss(alle)[1]   # nur die Teilzahl der Serie; der Schlussanlass kommt aus tv
        schluss = tv["schluss"]
        dreh.pop("wort_schluss", None)
        if schluss == "serie":
            dreh["outro"] = serie_outro(teil)
        elif schluss and not reel.outro_aus(dreh):
            log.warning("Schlussanlass %s: outro fehlt oder ungültig, alter Schluss", schluss)
            schluss = None
    remix_id = e.get("remix") if dart == "mg" else None
    logge_drehbuch(dreh, "reel 3d_" + dart)
    try:
        nische_datei, _ = texte.lade_themen(Path(root) / "themen.json")
    except (OSError, ValueError, KeyError):
        nische_datei = ""
    inh = texte.inhalt(config, nische_datei)
    dreh.setdefault("handle", config.get("handle"))
    dreh.setdefault("kategorie", texte.KATEGORIE.get(saeule, inh["kategorie"]))
    dreh.setdefault("serie", inh["serie"])
    designs = reel.lade_designs(config)
    out = Path(outdir or Path(root) / "out" / "reel")
    if dart == "figur":   # Story-Stimme: eigenes Tempo (dreid.STORY_SPEED), nicht waehle_tempo; reel.erzeuge_reel nimmt nur einen TEMPOS-Schlüssel
        from . import dreid
        tempo = "story"
        reel.TEMPOS[tempo] = round(1.0 / dreid.STORY_SPEED, 4)   # tempo = 1/speed (wie dreid.probe)
    else:
        tempo = waehle_tempo(config, n, [])
    env_ = env

    def kuerzen(ziel):   # nur mg (R1-Text); die Story ist kurz geschrieben
        neu = texte.kuerze_drehbuch(dreh, ziel, config, env_, client=client, thema=thema, root=root, laenge="kurz")
        logge_drehbuch(neu, "reel 3d gekürzt")
        return neu

    video, cover, info = reel.erzeuge_reel(dreh, out, config, env, name=f"reel_3d_{dart}_{thema_id}", datum_index=n, root=root,
                                           design=designs.get("glow") or reel.DESIGN_STANDARD, laenge="kurz", tempo=tempo,
                                           untertitel=tv["untertitel"], hooktext=None,
                                           kuerzen=kuerzen if dart == "mg" else None, dreid=dart)
    log.info("Reel 3d_%s (%s): %.1fs, Render %s s (%s)", dart, thema_id, info["dauer"], info.get("render_s"), info.get("render_engine"))
    return Post("reel", dreh["hook"], texte.caption_text(dreh), [video], cover=cover, ai_generated=bool(config.get("ai_kennzeichnung", True)),
                stil=dreh.get("stil"), thema_id=thema_id, stimme=tv["stimme"], hook_art=tv["hook_art"], saeule=saeule,
                dauer=round(info["dauer"], 1), laenge="kurz", tempo=tempo, tempo_wert=info.get("tempo_wert"), design="3d_" + dart,
                untertitel=tv["untertitel"], beat=None, hooktext=None, beats_ok=None, qualitaet=dreh.get("qualitaet"),
                format=tv["format"], hook_formel=dreh.get("hook_formel"), woerter=info.get("woerter"),
                woerter_gekuerzt=info.get("woerter_gekuerzt"), dauer_erste_synthese=info.get("dauer_erste_synthese"),
                qualitaet_vor_kuerzung=True if dreh.get("qualitaet_vor_kuerzung") else None, schluss=schluss, remix=remix_id,
                quelle_drehbuch="live", wort=None, dreid=dart, render_s=info.get("render_s"),
                render_engine=info.get("render_engine"), nische=dreh.get("nische"))


# ---------- Serie Barkington: vorgerenderte Folge laden und prüfen (Schalter STADT_AN, run.py) ----------
def stadt_fortsetzung(folge):
    """Satz zur Fortsetzung fuer die Bildunterschrift; "tomorrow" bei Mehrteilern nur, wenn der naechste Teil folgt (`reel.naechster_teil`)."""
    teil, teile = folge.get("teil"), folge.get("teile")
    if folge.get("serie") == "emma" or not (isinstance(teil, int) and isinstance(teile, int) and 1 <= teil <= teile and teile > 1):
        return "New story tomorrow."
    out = [f"Part {teil} of {teile}."]
    if teil == 2:
        out.append("Part 1 is on the profile.")
    elif teil > 2:
        out.append(f"Parts 1 {'and' if teil == 3 else 'to'} {teil - 1} are on the profile.")
    naechster = reel.naechster_teil(folge)
    if naechster:
        out.append(f"Part {naechster} tomorrow, same time.")
        if teil == 1:
            out.append("Follow @brunobarkington to see it.")
    return " ".join(out)


def stadt_caption(folge):
    """Bildunterschrift der Serie: Text, Satz zur Fortsetzung, Hashtags. Ueber 2200 Zeichen: ohne den Zusatz."""
    mit = texte.caption_text({**folge, "caption": folge["caption"].strip() + "\n\n" + stadt_fortsetzung(folge)})
    return mit if len(mit) <= 2200 else texte.caption_text(folge)


def _erzeuge_post_stadt(config, root, env, linie, eintraege, outdir):
    """Nächste Folge der Linie aus dem Vorrat (`stadt_vorrat.naechste_folge`, Import erst hier). Prüfsumme (`sha256` im Ergebnis
    oder in der Folge, Pflicht) und `reel.pruefe_ausgabe` mit config.stadt.max_dauer; jeder Fehler geht an den Aufrufer."""
    from . import dreid, stadt_ids, stadt_vorrat, trend_audio
    ziel = Path(outdir or Path(root) / "out" / "stadt")
    ziel.mkdir(parents=True, exist_ok=True)
    res = stadt_vorrat.naechste_folge(Path(root), env, linie, eintraege, ziel)
    folge, mp4 = res["folge"], Path(res["mp4"])
    if not folge.get("id"):
        raise ValueError("Folge ohne id")
    soll = res.get("sha256") or folge.get("sha256")
    if not soll:
        raise ValueError("Prüfsumme fehlt (sha256)")
    if not mp4.is_file() or hashlib.sha256(mp4.read_bytes()).hexdigest() != str(soll).lower():
        raise ValueError("Prüfsumme des Videos stimmt nicht")
    max_dauer = float(stadt_ids.grenze(folge["id"], "max_dauer", dreid.stadt_config(config)["max_dauer"]))
    fehler = reel.pruefe_ausgabe(mp4, max_dauer)
    if fehler:
        raise ValueError("; ".join(fehler))
    saetze = reel.saetze(str(((folge.get("szenen") or [{}])[0]).get("satz") or ""))
    hook = saetze[0] if saetze else str(folge.get("titel") or "")
    felder = {"nische": pruefen.SERIE_NISCHE, "serie": folge.get("serie"), "linie": folge.get("linie") or linie,
              "folge": folge.get("folge"), "folge_id": folge["id"], "bogen": folge.get("bogen"), "teil": folge.get("teil"),
              "ersatz": bool(res.get("ersatz")), "render_engine": res.get("render_engine") or folge.get("render_engine")}
    song = trend_audio.waehle(config, env, folge)
    if song:   # Song-Fassung: Bild kopiert, Ton ohne Musikteppich; geht etwas schief, datei=None (normale Fassung)
        song["datei"] = None
        try:
            if res.get("ohne"):
                datei = reel.ton_tauschen(mp4, res["ohne"], mp4.with_name(f"{mp4.stem}.song.mp4"))
                if not reel.pruefe_ausgabe(datei, max_dauer):
                    song["datei"] = datei
        except Exception as e:
            print(f"::warning::Song-Fassung nicht gebaut ({type(e).__name__})", flush=True)
    return Post("reel", hook, stadt_caption(folge), [mp4], song=song, cover=res.get("cover"),
                ai_generated=bool(config.get("ai_kennzeichnung", True)), format="stadt",
                dauer=round(float(reel.ffprobe(mp4)["format"]["duration"]), 1), stadt=felder)


# ---------- Breitentest: Planzeile, Vorrat, Wort-Reels ----------
TEST_THEMEN_PFAD = "content/themen_test.json"
VORRAT_VERGLEICH = ("format", "stil", "hook_formel", "hook_art", "beat", "schluss", "wort", "saeule", "trend", "remix")   # Planfelder, die zum Vorrat passen müssen
VORRAT_NAME = re.compile(r"t([1-9][0-9]?)_[0-9]{4}")   # Vorratsdatei einer Planzeile, Tag 1 bis breitentest.PLAN_TAGE
OUTLIER_PFAD = "log/outlier.jsonl"
WORT_HINWEIS = ("This reel must be useful on its own: show the trick itself and the single most important line of the prompt, "
                "word for word, in the scenes. Never claim or imply that this is the whole prompt or that more follows. "
                "Never mention comments, DMs, messages, following or links.")


class KeineThemen(Exception):
    """Kein Thema mehr frei (Testpool leer, bei nur_pool ohne Rückfall auf themen.json)."""


def _test_varianten(plan, config):
    """Varianten einer Planzeile (Format, Hook-Formel, Stil, Stimme, Hook-Art, Untertitel, Beat, Schluss); Länge kurz.
    Hook-Text: R4 ohne; sonst ohne, wenn das Reel-Design der Config (`design_reel`, nicht das Design der Planzeile) glow ist, sonst lang."""
    fmt = plan.get("format")
    formel = plan.get("hook_formel")
    return {"format": fmt, "formel": formel if formel in texte.HOOK_FORMELN else texte.waehle_hook_formel(fmt, 0),
            "stil": plan.get("stil"), "stimme": plan.get("stimme"), "hook_art": plan.get("hook_art"),
            "untertitel": plan.get("untertitel") if plan.get("untertitel") in UNTERTITEL else "gruppe",
            "beat": plan.get("beat") if fmt in ("R1", "R2") and plan.get("beat") in BEATS else None,
            "schluss": plan.get("schluss"), "laenge": "kurz",
            "hooktext": None if fmt == "R4" or waehle_design(config, "reel", 0, []) == "glow" else "lang"}


def _lese_themen(pfad):
    """Themen aus {"themen": [...]}; fehlt die Datei oder ist sie defekt: []. Nur Einträge mit Id."""
    try:
        liste = json.loads(Path(pfad).read_text(encoding="utf-8"))["themen"]
    except (OSError, ValueError, KeyError, TypeError):
        return []
    return [t for t in liste if isinstance(t, dict) and isinstance(t.get("id"), str) and t["id"]] if isinstance(liste, list) else []


def plan_wert(plan, k):
    """Planfeld für den Vergleich: trend und remix als bool (fehlt = False), sonst der Wert (fehlt = None)."""
    return bool(plan.get(k)) if k in ("trend", "remix") else plan.get(k)


def plan_geaendert(alt, neu):
    """True, wenn ein Feld aus VORRAT_VERGLEICH zwischen dem Plan im Vorrat und der Planzeile abweicht."""
    return any(plan_wert(alt, k) != plan_wert(neu, k) for k in VORRAT_VERGLEICH)


def ist_live_zeile(plan):
    """True bei trend-, remix- und 3D-Zeilen (`dreid`): nie Vorrat, der Slot schreibt sie live."""
    return isinstance(plan, dict) and bool(plan.get("trend") or plan.get("remix") or plan.get("dreid"))


def _vorrat_name_ok(stem):
    m = VORRAT_NAME.fullmatch(stem)
    return bool(m) and 1 <= int(m.group(1)) <= getattr(breitentest, "PLAN_TAGE", 14)


def vorrat_eintraege(root, ohne=None):
    """Gültige Vorratseinträge (content/vorrat, nicht gesperrt, Tag 1 bis PLAN_TAGE) als Liste; `ohne`: Zeilen-Id, die fehlen soll.
    Unterordner (content/vorrat/alt) zählen nie."""
    out = []
    for pfad in sorted((Path(root) / breitentest.VORRAT_VERZ).glob("t*_*.json")):
        if not _vorrat_name_ok(pfad.stem):
            continue
        e = breitentest._vorrat(pfad)
        if e is not None and pfad.stem != ohne:
            out.append(e)
    return out


def vorrat_themen(root, plan=None):
    """Themen (dicts) aller gültigen Vorratsdateien, ohne die der eigenen Planzeile."""
    return [e["thema"] for e in vorrat_eintraege(root, breitentest.zeilen_id(plan) if plan else None)
            if isinstance(e.get("thema"), dict) and e["thema"].get("id")]


def pruefe_vorrat(vorrat, plan, eintraege, heute, config):
    """Fehlertexte (leer = brauchbar): Plan passt nicht, Thema abgelaufen oder schon benutzt, Hook-Dublette, Drehbuch fällt
    durch `texte.pruefe_drehbuch(..., laenge="kurz")`."""
    d, t, p = vorrat.get("drehbuch"), vorrat.get("thema"), vorrat.get("plan")
    if not (isinstance(d, dict) and isinstance(t, dict) and t.get("id") and isinstance(p, dict)):
        return ["Vorrat unvollständig"]
    f = []
    if plan_geaendert(p, plan):
        f.append("Plan seit dem Schreiben geändert")
    if ist_live_zeile(plan):
        f.append("trend- oder remix-Zeile: nur live")
    if texte_abgelaufen(t, heute):
        f.append("Thema abgelaufen")
    eintraege = [e for e in eintraege if isinstance(e, dict)]
    if any(e.get("thema") == t["id"] for e in eintraege if not e.get("fehler")):
        f.append("Thema schon benutzt")
    f += pruefen.pruefe_dublette(d.get("hook"), eintraege)
    return f + texte.pruefe_drehbuch(d, plan.get("stil"), config.get("sperrwoerter", []), config.get("max_hashtags", 5), t,
                                     laenge="kurz", hooktext=_test_varianten(plan, config)["hooktext"])


def _stand_verworfen(root):
    """Thema-Ids aus content/vorrat/_stand.json (`verworfen`); fehlt oder defekt: leer."""
    try:
        v = json.loads((Path(root) / breitentest.VORRAT_VERZ / "_stand.json").read_text(encoding="utf-8"))["verworfen"]
    except (OSError, ValueError, KeyError, TypeError):
        return set()
    return {x for x in v if isinstance(x, str)} if isinstance(v, list) else set()


def trend_themen(themen, heute, ohne=()):
    """Trend-Themen (aktuell_bis nach `heute`, also News höchstens 48 h alt), frischestes zuerst (spätestes aktuell_bis, dann
    viral_score, dann später in der Datei). `ohne`: Thema-Ids, die fehlen sollen. Ungültiges Datum: kein Trend-Thema."""
    kand = []
    for i, t in enumerate(themen):
        if not isinstance(t, dict) or not t.get("id") or t["id"] in ohne:
            continue
        try:
            bis = date.fromisoformat(str(t.get("aktuell_bis"))[:10])
        except ValueError:
            continue
        if bis > heute:
            kand.append((bis, _score(t), i, t))
    return [k[-1] for k in sorted(kand, key=lambda k: k[:3], reverse=True)]


def neuester_ausreisser(root, posts):
    """Neuester Eintrag aus log/outlier.jsonl (post_datum, dann datum, dann faktor), der ein Thema hat und noch nicht
    remixt wurde (Feld `remix` im Posts-Log, ohne Fehlerzeilen) und dessen Thema noch nicht remixt wurde (Feld `thema_id` dieser Posts); fehlt die Datei oder ist nichts frei: None."""
    try:
        zeilen = (Path(root) / OUTLIER_PFAD).read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    remixt = [p for p in posts if isinstance(p, dict) and p.get("remix") and not p.get("fehler")]
    schon = {p["remix"] for p in remixt}
    themen = {p["thema_id"] for p in remixt if isinstance(p.get("thema_id"), str) and p["thema_id"]}   # dasselbe Thema nicht noch einmal
    frei = []
    for z in zeilen:
        try:
            o = json.loads(z)
        except ValueError:
            continue
        if isinstance(o, dict) and isinstance(o.get("media_id"), str) and o["media_id"] and isinstance(o.get("thema"), str) \
                and o["thema"] and o["media_id"] not in schon \
                and o["thema"] not in themen:
            frei.append(o)
    f = lambda o: o.get("faktor") if isinstance(o.get("faktor"), (int, float)) and not isinstance(o.get("faktor"), bool) else 0
    return max(frei, key=lambda o: (str(o.get("post_datum") or ""), str(o.get("datum") or ""), f(o)), default=None)


def schreibe_testdrehbuch(plan, config, root, env, eintraege, vergeben=(), client=None, verworfen=None, nur_pool=False, heute=None):
    """Vorratseintrag für eine Planzeile (Vorproduktion und Slot nutzen diese Funktion). `eintraege`: Log (auch Fehlerzeilen,
    für Sperre, Rotation und Hook-Dubletten); `vergeben`: schon vergebene Themen (dicts oder Ids), sie zählen als Pseudo-Einträge,
    damit die Säulen wechseln; `verworfen` (Liste, wird ergänzt): durchgefallene Thema-Ids, Vorgabe sperrt sie. Thema: bei einer
    Wort-Zeile das Wort-Thema, sonst der Testpool (ohne Vergebene und Verworfene), sonst themen.json; mit `nur_pool` ohne
    diesen Rückfall (`KeineThemen`). `kosten_usd` füllt der Aufrufer.
    Planfelder (optional): `trend` nimmt das frischeste Trend-Thema aus themen.json (`trend_themen`), `remix` das Thema des
    neuesten Ausreißers (`neuester_ausreisser`, Eintrag bekommt `remix`: media_id); fehlt es, gilt die normale Wahl. `saeule`
    filtert den Pool auf diese Säule; ist er dann leer: Warnung, normale Rotation. `heute`: Datum (Standard: UTC heute)."""
    verworfen = [] if verworfen is None else verworfen
    vorher = set(verworfen)
    tv = _test_varianten(plan, config)
    roh = [e for e in (eintraege or []) if isinstance(e, dict)]
    alle = [e for e in roh if not e.get("fehler")]
    sperre = gesperrte_themen(roh) | vorher | _stand_verworfen(root)   # auch die in der Vorproduktion durchgefallenen Themen
    belegt = [t if isinstance(t, dict) else {"id": t} for t in vergeben]
    belegt_ids = {t["id"] for t in belegt}
    mit_pseudo = alle + [{"thema": t["id"], "saeule": t.get("saeule")} for t in belegt]
    root = Path(root)
    try:
        nische_datei, themen_json = texte.lade_themen(root / "themen.json")
    except (OSError, ValueError, KeyError):
        nische_datei, themen_json = "", []
    inh = texte.inhalt(config, nische_datei)
    wort = breitentest.lade_wort(root, plan["wort"]) if plan.get("wort") is not None else None
    wort_thema = wort.get("thema") if isinstance(wort, dict) else None
    wort_thema = wort_thema if isinstance(wort_thema, dict) and wort_thema.get("id") else None
    if wort_thema:
        pool = [wort_thema]
    else:
        benutzt = {e.get("thema") for e in alle}
        pool = [t for t in _lese_themen(root / TEST_THEMEN_PFAD)
                if t["id"] not in belegt_ids and t["id"] not in sperre and t["id"] not in benutzt]
        if not pool:
            if nur_pool or not themen_json:
                raise KeineThemen("Testpool leer")
            pool = themen_json   # Rückfall: normale Wahl wie sonst
    heute = heute or datetime.now(timezone.utc).date()
    vorgabe, remix_id = None, None
    zid = breitentest.zeilen_id(plan)
    if not wort_thema and plan.get("trend"):
        benutzt = {e.get("thema") for e in alle}
        kand = trend_themen(themen_json, heute, ohne=benutzt | belegt_ids | sperre)
        if kand:
            pool, vorgabe = kand, kand[0]
            log.info("Trend-Zeile %s: frischestes Trend-Thema %s (aktuell bis %s)", zid, vorgabe["id"], vorgabe.get("aktuell_bis"))
        else:
            log.warning("Trend-Zeile %s: kein Trend-Thema, normales Thema der Säule", zid)
    elif not wort_thema and plan.get("remix"):
        o = neuester_ausreisser(root, roh)
        t = next((t for t in list(themen_json) + _lese_themen(root / TEST_THEMEN_PFAD) if o and t.get("id") == o["thema"]), None)
        if t:
            pool, vorgabe, remix_id = [t], t, o["media_id"]
            log.info("Remix-Zeile %s: Ausreißer %s, Thema %s", zid, remix_id, t["id"])
        else:
            log.warning("Remix-Zeile %s: kein Ausreißer mit bekanntem Thema, normales Thema", zid)
    saeule = plan.get("saeule")
    if saeule and not wort_thema and vorgabe is None:
        passend = [t for t in pool if t.get("saeule") == saeule]
        if not passend and not nur_pool and pool is not themen_json:
            passend = [t for t in themen_json if t.get("saeule") == saeule]
        if passend:
            pool = passend
        else:
            log.warning("Zeile %s: kein Thema der Säule %s, normale Rotation", zid, saeule)
    mindest = texte._gate_werte(config)[1]

    def schreibe(t):
        extra = {"remix": WORT_HINWEIS} if wort_thema and t["id"] == wort_thema["id"] else {}
        if remix_id and t["id"] == vorgabe["id"]:
            extra = {"remix": lernen.REMIX_HINWEIS}
        return texte.erzeuge_drehbuch(tv["stil"], t, config, env, client=client, nische=inh["nische"], root=root,
                                      hook_art=tv["hook_art"], fmt=tv["format"], formel=tv["formel"], laenge=tv["laenge"],
                                      beat=tv["beat"], hooktext=tv["hooktext"], schluss=tv["schluss"], **extra)
    hooks = [{"hook": e.get("hook")} for e in roh] + [{"hook": (e.get("drehbuch") or {}).get("hook")}
                                                      for e in vorrat_eintraege(root, breitentest.zeilen_id(plan))]
    for versuch in (1, 2):
        thema = vorgabe if vorgabe is not None and versuch == 1 else \
            waehle_thema(pool, mit_pseudo, fmt=tv["format"], gesperrt=sperre, mit_details=True)
        dreh, thema = _mit_themenwechsel(schreibe, thema, pool, mit_pseudo, mindest, tv["format"], verworfen, sperre)
        if not pruefen.pruefe_dublette(dreh.get("hook"), hooks):
            break
        if versuch == 2:
            raise texte.DrehbuchFehler(f"Hook-Dublette bei {thema['id']}", inhalt=True)
        log.warning("Hook-Dublette bei %s: einmal neu", thema["id"])
    dreh.pop("wort_schluss", None)
    eintrag = {"id": breitentest.zeilen_id(plan), "plan": dict(plan), "thema": thema, "drehbuch": dreh,
               "qualitaet": dreh.get("qualitaet"), "verworfen": [x for x in verworfen if x not in vorher], "kosten_usd": None,
               "erzeugt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "gesperrt": False}
    if remix_id and thema["id"] == vorgabe["id"]:   # nur Remix-Zeilen (nie im Vorrat): Ausreißer fürs Log
        eintrag["remix"] = remix_id
    return eintrag


def _setze_wort(dreh, root, plan):
    """Wort-Schluss ins Drehbuch (nur der Code): das Wort der Planzeile; fehlt der Eintrag oder ist das Wort ungültig: None."""
    try:
        ws = breitentest.wort_schluss(breitentest.lade_wort(root, plan["wort"])["wort"])
    except (KeyError, TypeError, ValueError):
        log.warning("Wort-Eintrag %s fehlt oder ist ungültig: Reel ohne Wort", plan.get("wort"))
        return None
    dreh["wort_schluss"] = ws
    return ws["wort"]


def _caption(dreh, wort):
    """Caption mit Hashtags; bei Wort steht die Aufforderung als eigene Zeile davor."""
    if not wort:
        return texte.caption_text(dreh)
    return dreh["caption"].strip() + "\n\n" + dreh["wort_schluss"]["caption"] + "\n\n" + " ".join(dreh["hashtags"])


def _dummy_jpeg(pfad, w, h):
    sof = b"\xff\xc0" + struct.pack(">HBHHB", 11, 8, h, w, 1) + b"\x01\x11\x00"
    Path(pfad).write_bytes(b"\xff\xd8\xff\xe0" + struct.pack(">H", 2) + sof + b"\xff\xd9")


def beispiel_post(art, outdir):
    """Dummy-Dateien mit gültigen Kopfbytes (kein echtes Bild/Video)."""
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    caption = "Beispiel-Caption ohne Werbung.\n\n#beispiel #test #dryrun #autopilot #demo"
    if art == "reel":
        v = out / "beispiel.mp4"
        v.write_bytes(b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom")
        return Post("reel", "Beispiel-Hook Reel", caption, [v])
    dreh = texte.beispiel_karussell()   # echte Folien (PIL) aus dem festen Beispiel-Drehbuch, ohne API; 3 Folien reichen
    dreh["folien"] = [dreh["folien"][0], dreh["folien"][1], dreh["folien"][-1]]
    pfade, alts = karussell.erzeuge_karussell(dreh, out, "folie")
    return Post("karussell", "Beispiel-Hook Karussell", caption, pfade, alts)
