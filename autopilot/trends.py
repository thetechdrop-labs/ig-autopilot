"""python -m autopilot.trends [--nur-zeigen]: GitHub-Trends (Claude/KI-Agenten-Repos) per Search API -> log/trends.jsonl.
Je Lauf eine Zeile je Repo (datum, zeit, repo, stars, url, beschreibung). Zuwachs/Tag gegen den letzten Schnappschuss
vor heute; ohne Vorwert Sterne / Alter in Tagen. Token nur aus Env (GITHUB_TOKEN/GH_TOKEN), nie ausgegeben."""
import argparse
import json
import logging
import os
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests

from . import pruefen
from .konfig import ROOT, lade_config

log = logging.getLogger("autopilot")
API = "https://api.github.com/search/repositories"
STANDARD_SUCHEN = [
    {"q": "topic:claude-code", "feld": "created", "tage": 60},
    {"q": "topic:claude-code", "feld": "pushed", "tage": 14},
    {"q": "topic:claude-skills", "feld": "created", "tage": 60},
    {"q": "topic:agent-skills", "feld": "created", "tage": 60},
    {"q": "topic:mcp-server", "feld": "created", "tage": 60},
    {"q": '"claude code" in:name,description,readme', "feld": "created", "tage": 60},
]
MAX_BESCHREIBUNG = 200


def trends_config(config):
    c = dict((config or {}).get("trends") or {})
    return {"an": bool(c.get("an", False)), "min_sterne": int(c.get("min_sterne", 200)),
            "top_n": int(c.get("top_n", 8)), "suchen": c.get("suchen") or STANDARD_SUCHEN}


def _token(env):
    return env.get("GITHUB_TOKEN") or env.get("GH_TOKEN") or ""


def suche(cfg, env, heute, session=None):
    """Alle Suchen ausführen, entdoppeln, Forks/Archivierte und zu kleine Repos raus. Fehler je Suche werden nur gemeldet."""
    s = session or requests
    token = _token(env)
    kopf = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    if token:
        kopf["Authorization"] = f"Bearer {token}"
    else:
        log.warning("Kein GITHUB_TOKEN/GH_TOKEN: anonyme Suche, Rate-Limit 10 Anfragen/Minute")
    gefunden = {}
    for e in cfg["suchen"]:
        grenze = (heute - timedelta(days=int(e.get("tage", 60)))).isoformat()
        q = f"{e['q']} {e.get('feld', 'created')}:>{grenze} stars:>={cfg['min_sterne']} fork:false archived:false"
        try:
            r = s.get(API, params={"q": q, "sort": "stars", "order": "desc", "per_page": 30}, headers=kopf, timeout=20)
            if r.status_code != 200:
                log.warning("GitHub-Suche HTTP %s für %r", r.status_code, e["q"])
                continue
            items = r.json().get("items") or []
        except (requests.RequestException, ValueError) as ex:
            log.warning("GitHub-Suche fehlgeschlagen für %r: %s", e["q"], type(ex).__name__)
            continue
        for it in items:
            name = it.get("full_name")
            if (not name or it.get("fork") or it.get("archived") or name.lower() in gefunden
                    or (it.get("stargazers_count") or 0) < cfg["min_sterne"]):
                continue
            gefunden[name.lower()] = {
                "repo": name, "stars": int(it.get("stargazers_count") or 0),
                "url": it.get("html_url") or f"https://github.com/{name}",
                "beschreibung": (it.get("description") or "")[:MAX_BESCHREIBUNG],
                "erstellt": str(it.get("created_at") or "")[:10]}
    return list(gefunden.values())


def letzte_staende(pfad, heute):
    """repo -> (datum, stars) des jüngsten Schnappschusses vor heute."""
    out = {}
    for z in pruefen.lese_log(pfad):
        try:
            d = date.fromisoformat(str(z["datum"])[:10])
            if d < heute and (z["repo"] not in out or out[z["repo"]][0] < d):
                out[z["repo"]] = (d, int(z["stars"]))
        except (KeyError, ValueError, TypeError):
            continue
    return out


def bewerte(repos, vorher, heute):
    """Setzt `zuwachs` (Sterne pro Tag) und `zuwachs_art` (snapshot|alter); Rang absteigend nach Zuwachs, dann Sterne."""
    out = []
    for r in repos:
        r = dict(r)
        if r["repo"] in vorher:
            d, st = vorher[r["repo"]]
            r["zuwachs"] = round((r["stars"] - st) / max(1, (heute - d).days), 1)
            r["zuwachs_art"] = "snapshot"
        else:
            try:
                alter = (heute - date.fromisoformat(r.get("erstellt") or "")).days
            except ValueError:
                alter = 365
            r["zuwachs"] = round(r["stars"] / max(1, alter), 1)
            r["zuwachs_art"] = "alter"
        out.append(r)
    return sorted(out, key=lambda r: (-r["zuwachs"], -r["stars"], r["repo"]))


def schreibe_staende(pfad, repos, heute, jetzt=None):
    """Je Repo und Datum höchstens eine Zeile (zweiter Lauf am selben Tag schreibt nichts doppelt)."""
    vorhanden = {(z.get("datum"), z.get("repo")) for z in pruefen.lese_log(pfad)}
    jetzt = jetzt or datetime.now(timezone.utc).isoformat(timespec="seconds")
    p = Path(pfad)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a", encoding="utf-8") as f:
        for r in repos:
            if (heute.isoformat(), r["repo"]) in vorhanden:
                continue
            f.write(json.dumps({"datum": heute.isoformat(), "zeit": jetzt, "repo": r["repo"], "stars": r["stars"],
                                "url": r["url"], "beschreibung": r["beschreibung"]}, ensure_ascii=False) + "\n")


def sammle(config, env, root=ROOT, heute=None, session=None, schreiben=True):
    """Rangliste (Top top_n) der Trend-Repos; [] wenn `trends.an` aus. Schreibt den Schnappschuss (alle Funde)."""
    cfg = trends_config(config)
    if not cfg["an"]:
        return []
    heute = heute or date.today()
    pfad = Path(root) / "log" / "trends.jsonl"
    repos = suche(cfg, env, heute, session)
    if not repos:
        return []
    rang = bewerte(repos, letzte_staende(pfad, heute), heute)
    if schreiben:
        schreibe_staende(pfad, rang, heute)
    return rang[:cfg["top_n"]]


def main(argv=None):
    p = argparse.ArgumentParser(prog="autopilot.trends")
    p.add_argument("--nur-zeigen", action="store_true", help="nichts in log/trends.jsonl schreiben")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    config = lade_config()
    config.setdefault("trends", {})["an"] = True   # CLI zeigt immer
    rang = sammle(config, os.environ, schreiben=not args.nur_zeigen)
    for i, r in enumerate(rang, 1):
        print(f"{i:2}. {r['repo']}  {r['stars']} Sterne  +{r['zuwachs']}/Tag ({r['zuwachs_art']})  {r['url']}")
    if not rang:
        print("keine Treffer")
    return 0


if __name__ == "__main__":
    sys.exit(main())
