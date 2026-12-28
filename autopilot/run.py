"""python -m autopilot.run [--dry-run] [--nur-container] [--token-check] [--art karussell|reel] [--beispiel] [--insights] [--themen-auffuellen] [--erzwingen [k=v,...]]"""
import argparse
import json
import logging
import os
import subprocess
import sys
from datetime import date, datetime, timezone
from pathlib import Path

from . import breitentest, erzeugen, insights, lernen, medien, optimierung, pruefen, stadt_ids, takt, themen_auffuellen
from .instagram import InstagramClient, InstagramError, PublishUnklar
from .konfig import ROOT, lade_config

log = logging.getLogger("autopilot")
STADT_CRON = "10 18 * * *"   # post.yml: 18:10 hat nur für die Serie einen cron
STADT_TEST_CRON = "10 21 * * *"
STADT_MAX_ZURUECK = 5   # so viele Folgen überspringt ein Slot höchstens, wenn die Post-Prüfung sie ablehnt


def schreibe_log(pfad, eintrag):
    pfad = Path(pfad)
    pfad.parent.mkdir(parents=True, exist_ok=True)
    with open(pfad, "a", encoding="utf-8") as f:
        f.write(json.dumps(eintrag, ensure_ascii=False) + "\n")


def schreibe_log_liste(pfad, eintraege):
    for e in eintraege:
        schreibe_log(pfad, e)


def origin_log(root, env, datei="posts.jsonl"):
    """Log aus origin/<Branch> (frischer Stand, nicht der Checkout). Nur in Actions; sonst []. Fehler -> Exception."""
    if env.get("GITHUB_ACTIONS") != "true":
        return []
    branch = env.get("GITHUB_REF_NAME") or "main"
    r = subprocess.run(["git", "fetch", "--quiet", "origin", branch], cwd=root, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"git fetch fehlgeschlagen: {r.stderr.strip()[:200]}")
    r = subprocess.run(["git", "show", f"origin/{branch}:log/{datei}"], cwd=root, capture_output=True, text=True)
    if r.returncode != 0:
        return []  # Datei dort (noch) nicht vorhanden
    tmp = root / "out" / f"origin_{datei}"
    tmp.parent.mkdir(parents=True, exist_ok=True)
    tmp.write_text(r.stdout, encoding="utf-8")
    return pruefen.lese_log(tmp)


def test_angaben(config, env, root, datum, jetzt, plan, posts, ins, testtag, vorschau=False):
    """Breitentest-Angaben eines Slots: Planzeile, Wort-Erlaubnis (`wort_erlaubt`, in der Vorschau immer) und brauchbarer Vorrat
    (`erzeugen.pruefe_vorrat`; Problem: Warnung, dann live). `felder` sind die neuen Log-Schlüssel."""
    wort_ok, grund = False, None
    if plan and plan.get("wort") and not plan.get("dreid"):   # 3D-Zeilen: nie ein Wort-Aufruf
        wort_ok, grund = (True, None) if vorschau else breitentest.wort_erlaubt(config, env, root, datum, jetzt, posts, ins)
    live = erzeugen.ist_live_zeile(plan)   # trend- und remix-Zeilen: nie Vorrat, der Slot schreibt sie live
    if live:
        art_zeile = "3D" if plan.get("dreid") else "Trend" if plan.get("trend") else "Remix"
        print(f"::notice::Zeile {breitentest.zeilen_id(plan)} ist eine {art_zeile}-Zeile: live", flush=True)
    vorrat = breitentest.lade_vorrat(root, plan) if plan and not live else None
    if vorrat is not None:
        try:
            probleme = erzeugen.pruefe_vorrat(vorrat, plan, posts, jetzt.date(), config)
        except Exception as e:   # Formfehler im Vorrat: nie ein Absturz, live mit derselben Planzeile
            probleme = [f"Prüfung fehlgeschlagen ({type(e).__name__})"]
        if probleme:
            print(f"::warning::Vorrat {breitentest.zeilen_id(plan)} nicht brauchbar ({'; '.join(probleme)[:300]}): live", flush=True)
            vorrat = None
    felder = {"testtag": testtag, "test_zeile": breitentest.zeilen_id(plan) if plan else None,
              "hook_gruppe": plan.get("hook_gruppe") if plan else None, "quelle_drehbuch": None, "wort": None,
              "wort_nr": plan.get("wort") if plan else None, "wort_grund": grund}
    return {"plan": plan, "wort_ok": wort_ok, "vorrat": vorrat, "felder": felder}


def verarbeite(art, args, config, env, root, client, datum, session=None, slot=None, zeit=None, status=None, test=None, stadt=None):
    """Ein Post. True bei Erfolg; `status["unklar"]` wird gesetzt, wenn der Ausgang offen ist (dann kein Neuversuch).
    `test`: Breitentest-Angaben aus `test_angaben` (Planzeile, Vorrat, Wort), sonst None.
    `stadt`: Serien-Slot ({"linie", "eintraege"}), sonst None."""
    status = {} if status is None else status
    out = root / "out"
    log_pfad = out / "posts.dry.jsonl" if args.dry_run else root / "log" / "posts.jsonl"
    check_log = root / "log" / "posts.jsonl"
    eintrag = {"datum": datum, "art": art, "hook": None, "container_id": None, "media_id": None, "fehler": None}
    if slot:
        eintrag.update({"slot": slot, "zeit": zeit})
    if test:   # neue Schlüssel nur im Testfenster
        eintrag.update(test["felder"])
    if stadt:
        eintrag.update({"nische": pruefen.SERIE_NISCHE, "linie": stadt["linie"]})
    zeile = (test or {}).get("plan") or {}
    eintrag.update({"trend": bool(zeile.get("trend")), "remix": False})   # Planzeile; `remix` wird bei echtem Remix zur media_id des Gewinners
    if zeile.get("dreid"):   # auch Fehlerzeilen tragen `dreid` (zusatz_gesperrt, kein zweiter Versuch)
        eintrag["dreid"] = zeile["dreid"]
    try:
        if args.beispiel:
            post = erzeugen.beispiel_post(art, out / "beispiel")
        else:
            # Rotation nur aus dem echten Log: Dry-Run verschiebt sie nicht
            plan_kw = {"plan": test["plan"], "wort_ok": test["wort_ok"], "vorrat": test["vorrat"]} if test and test["plan"] else {}
            post = erzeugen.erzeuge_post(art, config, root=root, env=env, log_pfade=[check_log], stil=args.stil,
                                         outdir=out / art, dry_run=bool(args.dry_run), **plan_kw,
                                         **({"stadt": stadt} if stadt else {}))
    except Exception as e:  # Drehbuch, Reel, ffmpeg usw.
        eintrag["fehler"] = f"Erzeugen fehlgeschlagen: {type(e).__name__}: {e}"[:500]
        if getattr(e, "verworfen", None):   # durchgefallene Themen sperren auch ohne Post (erzeugen.erzeuge_post)
            eintrag["verworfen"] = list(e.verworfen)
        schreibe_log(log_pfad, eintrag)
        log.error("%s: %s", art, eintrag["fehler"])
        return False
    eintrag.update({"hook": post.hook, "stil": post.stil, "stimme": post.stimme, "hook_art": post.hook_art,
                    "thema": post.thema_id, "saeule": post.saeule, "dauer": post.dauer, "laenge": getattr(post, "laenge", None), "tempo": getattr(post, "tempo", None), "tempo_wert": getattr(post, "tempo_wert", None), "design": post.design,
                    "untertitel": getattr(post, "untertitel", None), "beat": getattr(post, "beat", None), "hooktext": getattr(post, "hooktext", None), "beats_ok": getattr(post, "beats_ok", None),
                    "woerter": getattr(post, "woerter", None), "woerter_gekuerzt": getattr(post, "woerter_gekuerzt", None),
                    "dauer_erste_synthese": getattr(post, "dauer_erste_synthese", None), "qualitaet_vor_kuerzung": getattr(post, "qualitaet_vor_kuerzung", None),
                    "qualitaet": post.qualitaet,
                    "caption": post.caption,
                    **({"folien": len(post.medien)} if art == "karussell" else {}),
                    "format": getattr(post, "format", None) or "unbekannt",
                    "struktur": getattr(post, "format", None) or "unbekannt",   # Format-Id (R1/R2/C1/C2) für strategie.py
                    "remix": getattr(post, "remix", None) or False,
                    "hook_formel": getattr(post, "hook_formel", None),
                    "verworfen": list(getattr(post, "verworfen", None) or []),
                    "schluss": getattr(post, "schluss", None)})
    if stadt:
        eintrag.update(post.stadt)
        song = getattr(post, "song", None)
        eintrag["musik"] = {"art": "eigen", **({"rueckfall": True} if song else {})}   # "trend" erst mit fertigem Container
    if art == "reel" and not stadt and not getattr(post, "dreid", None):   # bewegter 3D-Hintergrund: standard | 3d_<motiv>; Fehlertext nur, wenn der Loop ausfiel
        eintrag["hintergrund"] = getattr(post, "hintergrund", None) or "standard"
        if getattr(post, "hintergrund_fehler", None):
            eintrag["hintergrund_fehler"] = post.hintergrund_fehler
    if getattr(post, "dreid", None):
        eintrag.update({"dreid": post.dreid, "render_s": post.render_s, "render_engine": post.render_engine, "nische": post.nische})
    if test:
        eintrag["quelle_drehbuch"] = getattr(post, "quelle_drehbuch", None)
        eintrag["wort"] = getattr(post, "wort", None)
        if test["wort_ok"] and not eintrag["wort"]:
            eintrag["wort_grund"] = "kein_wort"   # erlaubt, aber der Wort-Eintrag fehlte: Reel ohne Aufruf
    def notiere():
        """log/posts.jsonl ist öffentlich: von einer nicht geposteten Serienfolge keine Texte."""
        ohne = ("hook", "titel", "caption", "bogen") if stadt and not args.dry_run and not eintrag.get("media_id") else ()
        schreibe_log(log_pfad, {**eintrag, **{k: None for k in ohne if k in eintrag}})

    fremd, api_nutzung, sicht_fehler = [], None, []
    if not args.dry_run:  # Tagesgrenze: auch frisches origin-Log und API-Quote
        try:
            fremd = origin_log(root, env)
            api_nutzung = int(client.publishing_limit().get("quota_usage"))
        except Exception as e:
            sicht_fehler = [f"Tagesgrenze nicht prüfbar: {type(e).__name__}: {e}"[:300]]
    fehler = sicht_fehler or pruefen.pruefe_post(post, config, check_log, datum, fremd, api_nutzung,
                                 **({"test": True, "dreid_an": env.get("DREID_AN") == "ja"} if test else {}),
                                 **({"serie": post.stadt["folge_id"]} if stadt else {}))
    if fehler and stadt and not sicht_fehler and not any(x.startswith(("API-Kontingent", "Tagesgrenze", "Folge ")) for x in fehler):
        # liegt an dieser Folge: mit der nächsten weitermachen (stadt_vorrat lässt ihren ganzen Bogen aus)
        fid = post.stadt["folge_id"]
        zurueck = {e.get("folge_id") for e in stadt["eintraege"] if e.get("zurueckgestellt")}
        if fid not in zurueck and len(zurueck) < STADT_MAX_ZURUECK:
            arten = ", ".join(x.split(":")[0] for x in fehler)
            print(f"::warning::Folge {fid} zurückgestellt, Post-Prüfung: {arten[:200]}", flush=True)
            marke = {"nische": pruefen.SERIE_NISCHE, "folge_id": fid, "zurueckgestellt": True}
            return verarbeite(art, args, config, env, root, client, datum, session, slot, zeit, status=status,
                              stadt={**stadt, "eintraege": stadt["eintraege"] + [marke]})
    if fehler:
        eintrag["fehler"] = "; ".join(fehler)
        notiere()
        log.error("%s: Prüfung fehlgeschlagen: %s", art, eintrag["fehler"])
        return False
    status["veroeffentlichen"] = True   # ab hier ist ein Fehler ein Upload-/Instagram-Fehler
    try:
        urls = medien.publish_media(post.medien + ([post.cover] if post.cover else []), datum, config, env,
                                    repo_dir=root, dry_run=args.dry_run)
        if args.dry_run:
            log.info("%s: Dry-Run ok, wäre veröffentlicht als %s", art, urls)
            schreibe_log(log_pfad, eintrag)
            return True
        ctype = "image/jpeg" if art == "karussell" else "video/mp4"

        def normaler_reel():
            return client.create_reel_container(urls[0], post.caption, cover_url=urls[1] if post.cover else None,
                                                ai_generated=post.ai_generated)
        medien.warte_bis_oeffentlich([(u, ctype if i < len(post.medien) else "image/jpeg") for i, u in enumerate(urls)],
                                     config, env, session=session, merker=status, sha=medien.LETZTE_SHA)
        if art == "karussell":
            kinder = [client.create_image_container(u, is_carousel_item=True,
                                                    alt_text=(post.alt_texte[i] if i < len(post.alt_texte) else None))
                      for i, u in enumerate(urls)]
            for k in kinder:
                client.wait_until_finished(k, 120, 5)
            cid = client.create_carousel_container(kinder, post.caption, ai_generated=post.ai_generated)
        else:
            cid = None
            trial = (art == "reel" and not stadt and str(env.get("TRIAL_AN", "")).lower() in ("1", "true", "ja", "an")
                     and (not test or bool((test["plan"] or {}).get("trial")))   # im Test nur laut Plan
                     and not lernen.trial_gesperrt(root, datum)
                     and not lernen.trial_heute_schon(pruefen.lese_log(check_log), datum))
            if trial:
                try:
                    cid = client.create_reel_container(urls[0], post.caption,
                                                       cover_url=urls[1] if post.cover else None,
                                                       ai_generated=post.ai_generated, trial=True)
                    client.wait_until_finished(cid, 300, 30)
                    eintrag["trial"] = True
                except InstagramError as e:
                    if isinstance(e, PublishUnklar):
                        raise
                    print(f"::warning::Trial Reel abgelehnt, normaler Post; Neuversuch in 7 Tagen: {str(e)[:200]}",
                          flush=True)
                    lernen.trial_merken(root, datum, e)
                    cid = None
            song = getattr(post, "song", None) if stadt else None
            if song and song.get("datei") and getattr(client, "kann_audio", False):
                try:   # genau ein Versuch mit Song; jeder Fehler bis zum fertigen Container -> normale Fassung
                    url = medien.publish_media([song["datei"]], datum, config, env, repo_dir=root, dry_run=False)[0]
                    medien.warte_bis_oeffentlich([(url, ctype)], config, env, session=session, merker=status,
                                                 sha=medien.LETZTE_SHA)
                    cid = client.create_reel_container(url, post.caption, cover_url=urls[1] if post.cover else None,
                                                       ai_generated=post.ai_generated, audio={**song, "video_volume": 100})
                    client.wait_until_finished(cid, 300, 30)
                    eintrag["musik"] = {"art": "trend", "id": song["audio_id"], "titel": song["titel"]}
                except Exception as e:
                    print(f"::warning::Post mit Song nicht möglich ({type(e).__name__}, code {getattr(e, 'code', None)}), "
                          "normale Fassung", flush=True)
                    cid = None
            if cid is None:
                cid = normaler_reel()
        eintrag["container_id"] = cid
        client.wait_until_finished(cid, 300, 30)
        if not args.nur_container:
            try:
                eintrag["media_id"] = client.publish(cid)
            except InstagramError as e:
                mit_song = (eintrag.get("musik") or {}).get("art") == "trend"
                if isinstance(e, PublishUnklar) or not (eintrag.get("trial") or mit_song):
                    raise   # Ausgang unklar: nie ein zweiter Post
                if mit_song:
                    print(f"::warning::Post mit Song abgelehnt (code {e.code}), normale Fassung", flush=True)
                    eintrag["musik"] = {"art": "eigen", "rueckfall": True}
                else:
                    print(f"::warning::Trial Reel beim Veröffentlichen abgelehnt, normaler Post; Neuversuch in 7 Tagen: "
                          f"{str(e)[:200]}", flush=True)
                    lernen.trial_merken(root, datum, e)
                    eintrag.pop("trial", None)
                cid = normaler_reel()
                eintrag["container_id"] = cid
                client.wait_until_finished(cid, 300, 30)
                eintrag["media_id"] = client.publish(cid)
        notiere()
        return True
    except (InstagramError, medien.MedienError) as e:
        eintrag["fehler"] = f"Upload: {type(e).__name__}" if stadt else str(e)
        if isinstance(e, PublishUnklar):
            eintrag["unklar"] = True  # zählt zur Tagesgrenze
            if status is not None:
                status["unklar"] = True
        notiere()
        log.error("%s: %s", art, eintrag["fehler"])
        return False


def stadt_lauf(args, config, env, root, client, session, jetzt, extern):
    """Slot-Lauf der Serie (STADT_AN=ja): Vorrang vor Breitentest, Karussell, Takt und Enddatum. Nur die Serien-Slots posten,
    alle anderen enden mit rc 0 ohne Sprung zum Nachbarslot."""
    slots = takt.stadt_slots(config, env)
    uhr = jetzt.strftime("%H:%M")
    if extern:
        slot = (env.get("SLOT") or "").strip() or takt.letzter_faelliger_slot(list(slots), uhr)
        grenze = takt.MAX_VERSPAETUNG_MIN
    else:
        slot = takt.slot_aus_cron(env.get("SCHEDULE")) if env.get("SCHEDULE") else None
        grenze = takt.SCHEDULE_MAX_VERSPAETUNG_MIN
    if slot not in slots:
        print(f"::notice::Serie an: {str(slot or uhr)[:20]!r} ist kein Serien-Slot, kein Post", flush=True)
        return 0
    if takt.verspaetung_min(slot, uhr) > grenze:
        print(f"::notice::Slot {slot}: mehr als {grenze} min entfernt ({uhr}), übersprungen", flush=True)
        return 0
    datum = takt.lauf_datum(slot, jetzt)
    if slots[slot] == stadt_ids.TEST_LINIE and datum < takt.stadt_test(config)["ab"]:
        print(f"::notice::Testplatz {slot}: erst ab {takt.stadt_test(config)['ab']}, kein Post", flush=True)
        return 0
    if slots[slot] == stadt_ids.TEST_LINIE and datum in takt.stadt_test(config)["pause"]:
        print(f"::notice::Testplatz {slot}: {datum} ist ein Pausentag, kein Post", flush=True)
        return 0
    try:
        eintraege = pruefen.lese_log(root / "log" / "posts.jsonl") + origin_log(root, env)
    except Exception as e:   # ohne Log lieber kein Post als ein doppelter
        log.error("Log nicht lesbar: %s: %s", type(e).__name__, e)
        return 1
    if any(e.get("datum") == datum and e.get("slot") == slot and (e.get("media_id") or e.get("unklar")) for e in eintraege):
        log.info("::notice::Slot %s am %s schon bedient, kein weiterer Post", slot, datum)
        return 0
    if slots[slot] == stadt_ids.TEST_LINIE:   # Testplatz: faellt still aus, nie ein Fehler
        if any(e.get("datum") == datum and stadt_ids.ist_test_eintrag(e) and (e.get("media_id") or e.get("unklar"))
               for e in eintraege):
            print(f"::notice::Testplatz {slot}: am {datum} schon eine Testfolge gepostet, kein Post", flush=True)
            return 0
        try:
            from . import stadt_vorrat
            grund = stadt_vorrat.test_ausfall(root, env, eintraege)
        except Exception as e:
            grund = f"Vorrat nicht lesbar ({type(e).__name__})"
        if grund:
            print(f"::notice::Testplatz {slot}: fällt aus, {grund}", flush=True)
            return 0
    status = {}
    ok = verarbeite("reel", args, config, env, root, client, datum, session, slot, uhr, status=status,
                    stadt={"linie": slots[slot], "eintraege": eintraege})
    if not ok and not status.get("veroeffentlichen"):
        print(f"::warning::Serien-Slot {slot}: kein Post (Grund im Log), kein Ersatz", flush=True)
        return 0
    return 0 if ok else 1


def testzeile(args, config, env, root, jetzt):
    """--dry-run --testzeile ID: eine Planzeile lokal rendern, als wären alle Schalter an (Wort-Aufruf inklusive)."""
    plan = next((z for z in breitentest.lade_plan(root) if breitentest.zeilen_id(z) == args.testzeile), None)
    if plan is None:
        log.error("Planzeile %s nicht gefunden", str(args.testzeile)[:20])
        return 1
    datum = jetzt.strftime("%Y-%m-%d")
    posts = pruefen.lese_log(root / "log" / "posts.jsonl")
    angaben = test_angaben(config, env, root, datum, jetzt, plan, posts, [], plan["tag"], vorschau=True)
    return 0 if verarbeite("reel", args, config, env, root, None, datum, test=angaben) else 1


def main(argv=None, root=ROOT, env=None, client=None, session=None, jetzt=None):
    p = argparse.ArgumentParser(prog="autopilot.run")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--nur-container", action="store_true")
    p.add_argument("--token-check", action="store_true")
    p.add_argument("--art", choices=["karussell", "reel"])
    p.add_argument("--stil", choices=["A", "B"], help="Reel-Stil erzwingen (sonst Rotation aus dem Log)")
    p.add_argument("--beispiel", action="store_true", help="Dummy-Post statt Teil 2")
    p.add_argument("--testzeile", metavar="ID", help="nur mit --dry-run: Breitentest-Planzeile (z. B. t1_0410) lokal rendern, "
                                                    "ein Wort-Aufruf steht dann im Reel")
    p.add_argument("--insights", action="store_true", help="Insights der eigenen Posts nach log/insights.jsonl")
    p.add_argument("--themen-auffuellen", action="store_true", help="themen.json per Claude + Websuche auffüllen")
    p.add_argument("--erzwingen", nargs="?", const="ja", default="", metavar="SCHLUESSEL=WERT,...",
                   help="ohne Wert, mit --themen-auffuellen: auch bei vollem Vorrat neue v2-Themen holen (oder env THEMEN_ERZWINGEN=ja). "
                        "Mit Wert, nur mit --dry-run: Varianten erzwingen, z. B. saeule=karriere,hook_formel=kontrast "
                        "(Schlüssel siehe erzeugen.ERZWINGEN_SCHLUESSEL; wie env ERZWINGEN, im Live-Lauf ohne Wirkung)")
    args = p.parse_args(argv)
    env = os.environ if env is None else env
    if "=" in (args.erzwingen or ""):   # --erzwingen saeule=...,hook_formel=...: wie env ERZWINGEN (parse_erzwingen wertet nur im Dry-Run aus)
        env = dict(env, ERZWINGEN=args.erzwingen)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if args.testzeile and not args.dry_run:
        log.error("--testzeile gibt es nur mit --dry-run")
        return 2
    root = Path(root)
    config = lade_config(root / "config.yaml")
    jetzt = jetzt or datetime.now(timezone.utc)
    datum = jetzt.strftime("%Y-%m-%d")

    if args.themen_auffuellen:
        try:
            n = themen_auffuellen.auffuellen(config, env, root=root, erzwingen=bool(args.erzwingen))
        except RuntimeError as e:
            log.error("%s", e)
            return 2
        except Exception as e:
            log.error("Themen auffüllen fehlgeschlagen: %s: %s", type(e).__name__, e)
            return 1
        log.info("Themen neu: %d", n)
        return 0

    if args.testzeile:
        return testzeile(args, config, env, root, jetzt)

    if args.token_check or args.insights or not args.dry_run:
        if client is None:
            if not env.get("IG_TOKEN") or not env.get("IG_USER_ID"):
                log.error("IG_TOKEN und IG_USER_ID müssen als Env gesetzt sein")
                return 2
            client = InstagramClient(env["IG_TOKEN"], env["IG_USER_ID"])
    if args.token_check:
        try:
            m = client.me()
        except InstagramError as e:
            log.error("Token-Check fehlgeschlagen: %s", e)
            return 1
        log.info("Token ok: @%s (%s)", m.get("username"), m.get("account_type"))
        return 0

    if args.insights:
        try:
            neu = insights.sammle(client, root / "log" / "posts.jsonl", datum)
        except Exception as e:
            log.error("Insights fehlgeschlagen: %s", type(e).__name__)
            return 1
        schreibe_log_liste(root / "out" / "insights.dry.jsonl" if args.dry_run else root / "log" / "insights.jsonl", neu)
        log.info("Insights: %d Einträge", len(neu))
        if not args.dry_run:
            try:
                n = len(lernen.schreibe_outlier(root, datum))
                log.info("Outlier: %d (log/outlier.jsonl)", n)
            except Exception as e:
                log.warning("Outlier-Erkennung fehlgeschlagen: %s", type(e).__name__)
        return 0

    ereignis = env.get("GITHUB_EVENT_NAME")
    extern = ereignis == "repository_dispatch"   # externer Cron-Dienst ruft die GitHub-API auf
    schedule = ereignis == "schedule" or extern   # workflow_dispatch und lokale Läufe übergehen die Slot-Prüfung
    if schedule and env.get("STADT_AN") == "ja":
        return stadt_lauf(args, config, env, root, client, session, jetzt, extern)
    if ereignis == "schedule" and env.get("SCHEDULE") == STADT_CRON:   # dieser cron gehört allein der Serie
        print("::notice::cron 18:10: STADT_AN nicht ja, übersprungen", flush=True)
        return 0
    test = takt.stadt_test(config)   # der Testplatz gehört allein der Testlinie: Schalter aus = nie ein Sprung zum Nachbarn
    if test and ((ereignis == "schedule" and env.get("SCHEDULE") == STADT_TEST_CRON)
                 or (extern and (env.get("SLOT") or "").strip() == test["slot"])):
        print(f"::notice::Testplatz {test['slot']}: STADT_AN nicht ja, übersprungen", flush=True)
        return 0
    slots = config.get("slots_utc") or []
    if breitentest.aktiv(config, env, datum):   # Testtag: 14 Slots (aus: genau slots_utc, wie bisher)
        slots = breitentest.slots_am(config, env, datum, root)
    kar = config.get("karussell") if isinstance(config.get("karussell"), dict) else {}
    kslot = kar.get("slot") if kar.get("an") is True and kar.get("slot") in slots else None   # nur wenn eingeschaltet
    if extern:
        # Slot aus client_payload (Env SLOT) oder letzter fälliger Slot; nie später als MAX_VERSPAETUNG_MIN
        wunsch = (env.get("SLOT") or "").strip()
        if wunsch and wunsch not in slots and (wunsch in (config.get("slots_utc") or []) or breitentest.ist_zusatz(config, wunsch)):
            # bekannter Basis- oder Zusatz-Slot ohne Planzeile am Testtag: kein Fehler, kein Post (kein roter Lauf, kein Alarm)
            print(f"::notice::Slot {wunsch} hat am {datum} keine Planzeile, übersprungen", flush=True)
            return 0
        if wunsch and wunsch not in slots and not breitentest.ist_zusatz(config, wunsch):
            log.error("::error::Unbekannter Slot %r (erlaubt: %s): kein Post", wunsch, ", ".join(slots))
            return 1
        # 3D-Slots nur mit ausdrücklichem Slot im Payload (post.yml lädt Blender nur dann): ohne Slot nie Kandidat
        slot = wunsch or takt.letzter_faelliger_slot([s for s in slots if s not in breitentest.dreid_slots(config)],
                                                     jetzt.strftime("%H:%M"))
        if slot is None or takt.verspaetung_min(slot, jetzt.strftime("%H:%M")) > takt.MAX_VERSPAETUNG_MIN:
            print(f"::notice::Externer Auslöser: kein Slot in den letzten {takt.MAX_VERSPAETUNG_MIN} Min "
                  f"({slot or jetzt.strftime('%H:%M')}), übersprungen", flush=True)
            return 0
    else:
        # Slot bevorzugt aus dem cron-String (github.event.schedule als Env SCHEDULE), Uhrzeit nur als Rückfall
        slot = takt.slot_aus_cron(env.get("SCHEDULE")) if env.get("SCHEDULE") else None
        if schedule and slot in slots:   # GitHub feuert schedule oft Stunden zu spät: dann den echten Slot nicht blockieren
            spaet = takt.verspaetung_min(slot, jetzt.strftime("%H:%M"))
            if spaet > takt.SCHEDULE_MAX_VERSPAETUNG_MIN:
                print(f"::notice::Slot {slot} um {spaet} min verspätet (schedule), übersprungen", flush=True)
                return 0
        slot = slot if slot in slots else takt.naechster_slot([s for s in slots if s not in breitentest.dreid_slots(config)],
                                                              jetzt.strftime("%H:%M"))   # 3D-Slots nie per Zeitnähe (wie beim externen Auslöser)
    art = args.art or "reel"   # ohne --art = Reel; im Schedule-Lauf bestimmt der Slot die Art
    posts, fremd = [], []
    test, test_slots = False, []
    if schedule:
        datum = takt.lauf_datum(slot, jetzt)   # 23:10-Lauf nach Mitternacht gehört zum Vortag
        test = breitentest.aktiv(config, env, datum)
        test_slots = breitentest.slots_am(config, env, datum, root) if test else []
        if test != breitentest.aktiv(config, env, jetzt.strftime("%Y-%m-%d")):   # Lauf nach Mitternacht für den Vortag: Slots und Karussell-Slot des Lauf-Datums
            slots = test_slots if test else (config.get("slots_utc") or [])
            kslot = kar.get("slot") if kar.get("an") is True and kar.get("slot") in slots else None
        if slot and slot in breitentest.dreid_slots(config):   # 3D-Slot: Schalter DREID_AN, letzter Tag; sonst rc 0 ohne API-Aufruf
            if env.get("DREID_AN") != "ja":
                print(f"::notice::3D-Slot {slot}: DREID_AN nicht ja, übersprungen", flush=True)
                return 0
            if datum > erzeugen.DREID_ENDE:
                print(f"::notice::3D-Slot {slot} am {datum} nach {erzeugen.DREID_ENDE}, übersprungen", flush=True)
                return 0
        if slot and slot not in (test_slots if test else config.get("slots_utc") or []) and breitentest.ist_zusatz(config, slot):
            print(f"::notice::Zusatz-Slot {slot} am {datum} außerhalb des Tests, übersprungen", flush=True)
            return 0
        try:
            posts = pruefen.lese_log(root / "log" / "posts.jsonl")
            ins, warnung = takt.lade_insights_streng(root / "log" / "insights.jsonl")
            if warnung:
                print(f"::warning::{warnung}", flush=True)
            if test:   # Breitentest: alle Slots des Tages, kein Karussell, kein Tagesziel
                heute = test_slots
                ziel = len(heute)
            else:
                ziel = takt.tagesziel(config, ins, datum)
                # Karussell-Slot: genau 1 Karussell; Reels nur auf den übrigen Slots, gesamt höchstens 7
                heute = takt.waehle_slots(config, ins, posts, datum, min(ziel, len(slots) - 1) if kslot else ziel,
                                          ohne=(kslot,) if kslot else ())
                if kslot:
                    heute = sorted(heute + [kslot])
            fremd = origin_log(root, env)
        except Exception as e:   # Takt kaputt: lieber kein Post als ein falscher
            log.error("Takt/Slot-Wahl fehlgeschlagen: %s: %s", type(e).__name__, e)
            return 1
        if slot is None or slot not in heute:
            log.info("Slot %s heute nicht dran (Ziel %d)", slot or jetzt.strftime("%H:%M"), ziel)
            return 0
        if any(e.get("datum") == datum and e.get("slot") == slot and (e.get("media_id") or e.get("unklar"))
               for e in posts + fremd):
            log.info("::notice::Slot %s am %s schon bedient, kein weiterer Post", slot, datum)
            return 0
        if slot in breitentest.dreid_slots(config) and any(
                e.get("datum") == datum and e.get("slot") == slot for e in posts + fremd):   # 3D: ein Versuch, auch nach Fehler
            print(f"::notice::3D-Slot {slot} am {datum} schon versucht, kein zweiter Versuch", flush=True)
            return 0
        if test and breitentest.ist_zusatz(config, slot) and breitentest.zusatz_gesperrt(config, posts + fremd, datum):
            print(f"::notice::Zusatz-Slot {slot} am {datum} gesperrt (zu viele Fehler heute), übersprungen", flush=True)
            return 0
        if not args.art:
            art = "karussell" if slot == kslot and not test else "reel"
        log.info("Slot %s dran als %s (Ziel %d: %s)", slot, art, ziel, ", ".join(heute))

    zeit = jetzt.strftime("%H:%M")
    status = {}
    angaben = None
    if test and art == "reel":
        plan = breitentest.planzeile(config, env, root, datum, slot)
        angaben = test_angaben(config, env, root, datum, jetzt, plan, posts + fremd, ins, breitentest.testtag(config, datum))
    ok = verarbeite(art, args, config, env, root, client, datum, session, slot, zeit, status=status,
                    **({"test": angaben} if test else {}))
    if not ok and angaben and (angaben["plan"] or {}).get("dreid") and not status.get("unklar"):
        log.warning("3D-Slot %s fehlgeschlagen: rc 0, kein Ersatzpost", slot)   # Fehler steht im Log (waechter zählt ihn)
        return 0
    if art == "karussell" and not ok and schedule and not status.get("unklar") and not status.get("pages_tot"):
        log.warning("Karussell fehlgeschlagen: ein Neuversuch")
        ok = verarbeite(art, args, config, env, root, client, datum, session, slot, zeit, status=status)
        if not ok and not status.get("unklar") and not status.get("pages_tot") and not pruefen.pruefe_tagesgrenze(
                datum, posts + fremd, config.get("tagesgrenze", pruefen.HARTE_TAGESGRENZE)):
            log.warning("Karussell erneut fehlgeschlagen: Reel im Karussell-Slot")
            ok = verarbeite("reel", args, config, env, root, client, datum, session, slot, zeit, status=status)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
