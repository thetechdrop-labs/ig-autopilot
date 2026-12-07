"""python -m autopilot.run [--dry-run] [--nur-container] [--token-check] [--art karussell|reel] [--beispiel] [--insights] [--themen-auffuellen]"""
import argparse
import json
import logging
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import erzeugen, insights, medien, optimierung, pruefen, takt, themen_auffuellen
from .instagram import InstagramClient, InstagramError, PublishUnklar
from .konfig import ROOT, lade_config

log = logging.getLogger("autopilot")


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


def verarbeite(art, args, config, env, root, client, datum, session=None, slot=None, zeit=None):
    out = root / "out"
    log_pfad = out / "posts.dry.jsonl" if args.dry_run else root / "log" / "posts.jsonl"
    check_log = root / "log" / "posts.jsonl"
    eintrag = {"datum": datum, "art": art, "hook": None, "container_id": None, "media_id": None, "fehler": None}
    if slot:
        eintrag.update({"slot": slot, "zeit": zeit})
    try:
        if args.beispiel:
            post = erzeugen.beispiel_post(art, out / "beispiel")
        else:
            # Rotation nur aus dem echten Log: Dry-Run verschiebt sie nicht
            post = erzeugen.erzeuge_post(art, config, root=root, env=env, log_pfade=[check_log], stil=args.stil,
                                         outdir=out / "reel")
    except Exception as e:  # Drehbuch, Reel, ffmpeg usw.
        eintrag["fehler"] = f"Erzeugen fehlgeschlagen: {type(e).__name__}: {e}"[:500]
        schreibe_log(log_pfad, eintrag)
        log.error("%s: %s", art, eintrag["fehler"])
        return False
    eintrag.update({"hook": post.hook, "stil": post.stil, "stimme": post.stimme, "hook_art": post.hook_art,
                    "thema": post.thema_id, "saeule": post.saeule, "dauer": post.dauer})
    fremd, api_nutzung, sicht_fehler = [], None, []
    if not args.dry_run:  # Tagesgrenze: auch frisches origin-Log und API-Quote
        try:
            fremd = origin_log(root, env)
            api_nutzung = int(client.publishing_limit().get("quota_usage"))
        except Exception as e:
            sicht_fehler = [f"Tagesgrenze nicht prüfbar: {type(e).__name__}: {e}"[:300]]
    fehler = sicht_fehler or pruefen.pruefe_post(post, config, check_log, datum, fremd, api_nutzung)
    if fehler:
        eintrag["fehler"] = "; ".join(fehler)
        schreibe_log(log_pfad, eintrag)
        log.error("%s: Prüfung fehlgeschlagen: %s", art, eintrag["fehler"])
        return False
    try:
        urls = medien.publish_media(post.medien + ([post.cover] if post.cover else []), datum, config, env,
                                    repo_dir=root, dry_run=args.dry_run)
        if args.dry_run:
            log.info("%s: Dry-Run ok, wäre veröffentlicht als %s", art, urls)
            schreibe_log(log_pfad, eintrag)
            return True
        ctype = "image/jpeg" if art == "karussell" else "video/mp4"
        for i, u in enumerate(urls):
            medien.wait_until_public(u, ctype if i < len(post.medien) else "image/jpeg", session=session)
        if art == "karussell":
            kinder = [client.create_image_container(u, is_carousel_item=True,
                                                    alt_text=(post.alt_texte[i] if i < len(post.alt_texte) else None))
                      for i, u in enumerate(urls)]
            for k in kinder:
                client.wait_until_finished(k, 120, 5)
            cid = client.create_carousel_container(kinder, post.caption, ai_generated=post.ai_generated)
        else:
            cid = client.create_reel_container(urls[0], post.caption,
                                               cover_url=urls[1] if post.cover else None,
                                               ai_generated=post.ai_generated)
        eintrag["container_id"] = cid
        client.wait_until_finished(cid, 300, 30)
        if not args.nur_container:
            eintrag["media_id"] = client.publish(cid)
        schreibe_log(log_pfad, eintrag)
        return True
    except (InstagramError, medien.MedienError) as e:
        eintrag["fehler"] = str(e)
        if isinstance(e, PublishUnklar):
            eintrag["unklar"] = True  # zählt zur Tagesgrenze
        schreibe_log(log_pfad, eintrag)
        log.error("%s: %s", art, e)
        return False


def main(argv=None, root=ROOT, env=None, client=None, session=None, jetzt=None):
    p = argparse.ArgumentParser(prog="autopilot.run")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--nur-container", action="store_true")
    p.add_argument("--token-check", action="store_true")
    p.add_argument("--art", choices=["karussell", "reel"])
    p.add_argument("--stil", choices=["A", "B"], help="Reel-Stil erzwingen (sonst Rotation aus dem Log)")
    p.add_argument("--beispiel", action="store_true", help="Dummy-Post statt Teil 2")
    p.add_argument("--insights", action="store_true", help="Insights der eigenen Posts nach log/insights.jsonl")
    p.add_argument("--themen-auffuellen", action="store_true", help="themen.json per Claude + Websuche auffüllen")
    args = p.parse_args(argv)
    env = os.environ if env is None else env
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    root = Path(root)
    config = lade_config(root / "config.yaml")
    jetzt = jetzt or datetime.now(timezone.utc)
    datum = jetzt.strftime("%Y-%m-%d")

    if args.themen_auffuellen:
        try:
            n = themen_auffuellen.auffuellen(config, env, root=root)
        except RuntimeError as e:
            log.error("%s", e)
            return 2
        except Exception as e:
            log.error("Themen auffüllen fehlgeschlagen: %s: %s", type(e).__name__, e)
            return 1
        log.info("Themen neu: %d", n)
        return 0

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
        return 0

    schedule = env.get("GITHUB_EVENT_NAME") == "schedule"   # workflow_dispatch und lokale Läufe übergehen die Slot-Prüfung
    slots = config.get("slots_utc") or []
    # Slot bevorzugt aus dem cron-String (github.event.schedule als Env SCHEDULE), Uhrzeit nur als Rückfall
    slot = takt.slot_aus_cron(env.get("SCHEDULE")) if env.get("SCHEDULE") else None
    slot = slot if slot in slots else takt.naechster_slot(slots, jetzt.strftime("%H:%M"))
    if schedule:
        datum = takt.lauf_datum(slot, jetzt)   # 23:10-Lauf nach Mitternacht gehört zum Vortag
        try:
            posts = pruefen.lese_log(root / "log" / "posts.jsonl")
            ins, warnung = takt.lade_insights_streng(root / "log" / "insights.jsonl")
            if warnung:
                print(f"::warning::{warnung}", flush=True)
            ziel = takt.tagesziel(config, ins, datum)
            heute = takt.waehle_slots(config, ins, posts, datum, ziel)
            fremd = origin_log(root, env)
        except Exception as e:   # Takt kaputt: lieber kein Post als ein falscher
            log.error("Takt/Slot-Wahl fehlgeschlagen: %s: %s", type(e).__name__, e)
            return 1
        if slot is None or slot not in heute:
            log.info("Slot %s heute nicht dran (Ziel %d)", slot or jetzt.strftime("%H:%M"), ziel)
            return 0
        if any(e.get("datum") == datum and e.get("slot") == slot and (e.get("media_id") or e.get("unklar"))
               for e in posts + fremd):
            log.info("Slot %s heute schon bedient", slot)
            return 0
        log.info("Slot %s dran (Ziel %d: %s)", slot, ziel, ", ".join(heute))

    arten = [args.art] if args.art else config.get("arten", ["karussell", "reel"])
    ok = [verarbeite(a, args, config, env, root, client, datum, session, slot, jetzt.strftime("%H:%M")) for a in arten]
    return 0 if all(ok) else 1


if __name__ == "__main__":
    sys.exit(main())
