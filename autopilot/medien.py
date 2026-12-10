"""Medien über GitHub Pages (Branch `medien`) öffentlich machen."""
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import requests

BRANCH = "medien"
LETZTE_SHA = None   # Commit des Medien-Pushes dieses Laufs (fuer den Abbruch eines haengenden Pages-Deploys)


class MedienError(Exception):
    pass


def _repo(config, env):
    r = env.get("GITHUB_REPOSITORY")
    if r and "/" in r:
        return r.split("/", 1)
    return config["owner"], config["repo"]


def _name(p):
    return re.sub(r"[^A-Za-z0-9._-]", "_", Path(p).name)


def pages_urls(local_paths, datum, config, env):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", datum):
        raise MedienError(f"Ungültiges Datum: {datum}")
    owner, repo = _repo(config, env)
    return [f"https://{owner}.github.io/{repo}/medien/{datum}/{_name(p)}" for p in local_paths]


def _git(args, cwd):
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if r.returncode != 0:
        raise MedienError(f"git {args[0]} fehlgeschlagen: {r.stderr.strip()[:300]}")
    return r.stdout


def publish_media(local_paths, datum, config, env, repo_dir=None, dry_run=False):
    """Kopiert nach medien/<datum>/ im Branch `medien`, commit + push. Nur in Actions."""
    global LETZTE_SHA
    LETZTE_SHA = None
    urls = pages_urls(local_paths, datum, config, env)
    if dry_run:
        return urls
    if env.get("GITHUB_ACTIONS") != "true":
        raise MedienError("Push nur in GitHub Actions (GITHUB_ACTIONS=true) erlaubt")
    repo_dir = str(repo_dir or Path(__file__).resolve().parent.parent)
    wt = tempfile.mkdtemp(prefix="medien-wt-")
    try:
        have = subprocess.run(["git", "fetch", "origin", BRANCH], cwd=repo_dir, capture_output=True).returncode == 0
        if have:
            _git(["worktree", "add", "-f", "-B", BRANCH, wt, f"origin/{BRANCH}"], repo_dir)
        else:
            _git(["worktree", "add", "-f", "--detach", wt], repo_dir)
            _git(["checkout", "--orphan", BRANCH], wt)
            subprocess.run(["git", "rm", "-rf", "--quiet", "."], cwd=wt, capture_output=True)
        ziel = Path(wt) / "medien" / datum
        ziel.mkdir(parents=True, exist_ok=True)
        for p in local_paths:
            shutil.copy2(p, ziel / _name(p))
        _git(["add", "-A"], wt)
        ident = ["-c", "user.name=ig-autopilot", "-c", "user.email=ig-autopilot@users.noreply.github.com"]
        _git([*ident, "commit", "-m", f"medien {datum}"], wt)
        for versuch in range(3):
            try:
                _git(["push", "origin", f"HEAD:{BRANCH}"], wt)
                LETZTE_SHA = _git(["rev-parse", "HEAD"], wt).strip()
                break
            except MedienError:
                if versuch == 2:
                    raise
                subprocess.run(["git", *ident, "pull", "--rebase", "origin", BRANCH], cwd=wt, capture_output=True)
    finally:
        subprocess.run(["git", "worktree", "remove", "--force", wt], cwd=repo_dir, capture_output=True)
        shutil.rmtree(wt, ignore_errors=True)
    return urls


def wait_until_public(url, content_type, timeout_s=600, poll_s=15, session=None, sleep=time.sleep):
    s = session or requests.Session()
    waited = 0
    ursache = "keine Antwort"
    while True:
        try:
            r = s.head(url, timeout=20, allow_redirects=True)
            if r.status_code == 200 and r.headers.get("Content-Type", "").split(";")[0].strip().lower() == content_type:
                return True
            ursache = f"HTTP {r.status_code}, Content-Type {r.headers.get('Content-Type')}"
        except requests.RequestException as e:
            ursache = f"{type(e).__name__}: {e}"
        if waited >= timeout_s:
            raise MedienError(f"Nicht öffentlich erreichbar innerhalb {timeout_s}s: {url} ({ursache[:200]})")
        sleep(poll_s)
        waited += poll_s


WARTE_S = 480   # je Wartephase; 2 Phasen + Neubau bleiben mit Erzeugen und IG-Container unter timeout-minutes 45


def pages_neu_bauen(config, env, session=None, sha=None):
    """Fordert einen neuen Pages-Build an (POST /pages/builds, braucht `pages: write`). Vorher best effort: haengenden
    Deploy abbrechen (sonst "in progress deployment"), und zwar den des eigenen Medien-Commits `sha`, ohne sha den des
    letzten Builds. True, wenn der Build angenommen wurde."""
    token = env.get("GITHUB_TOKEN")
    if not token:
        print("::warning::Pages-Neubau nicht moeglich (GITHUB_TOKEN fehlt)", flush=True)
        return False
    owner, repo = _repo(config, env)
    base = f"https://api.github.com/repos/{owner}/{repo}/pages"
    kopf = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    s = session or requests
    try:
        try:
            if not (sha and re.fullmatch(r"[0-9a-f]{7,64}", sha)):
                r = s.get(f"{base}/builds/latest", headers=kopf, timeout=30)
                sha = (r.json() or {}).get("commit") if r.status_code == 200 else None
            if sha and re.fullmatch(r"[0-9a-f]{7,64}", sha):
                r = s.post(f"{base}/deployments/{sha}/cancel", headers=kopf, timeout=30)
                print(f"Pages-Deploy {sha[:7]} abbrechen: HTTP {r.status_code}", flush=True)
        except Exception as e:   # Abbrechen ist nur ein Versuch
            print(f"::warning::Pages-Deploy nicht abgebrochen ({type(e).__name__})", flush=True)
        r = s.post(f"{base}/builds", headers=kopf, timeout=30)
        ok = r.status_code in (200, 201, 202)
        print(f"Pages-Neubau angefordert: HTTP {r.status_code}", flush=True)
        return ok
    except requests.RequestException as e:
        print(f"::warning::Pages-Neubau fehlgeschlagen ({type(e).__name__})", flush=True)
        return False


def warte_bis_oeffentlich(items, config, env, session=None, api_session=None, timeout_s=WARTE_S, poll_s=15,
                          sleep=time.sleep, merker=None, sha=None):
    """Wartet je (url, content_type) bis oeffentlich. Bei der ersten Zeitueberschreitung (z. B. 404, weil der Pages-Deploy
    haengt) wird hoechstens einmal je Lauf ein Pages-Build angefordert und erneut gewartet; danach MedienError.
    `merker` (dict, gilt fuer den ganzen Lauf inkl. Karussell-Neuversuch): "neubau" = Neubau verbraucht,
    "pages_tot" = Pages auch danach nicht erreichbar (run.py macht dann keinen Neuversuch mehr)."""
    merker = {} if merker is None else merker
    for url, ctype in items:
        try:
            wait_until_public(url, ctype, timeout_s, poll_s, session, sleep)
        except MedienError:
            if merker.get("neubau") or not pages_neu_bauen(config, env, api_session, sha):
                merker["neubau"] = True
                merker["pages_tot"] = True
                raise
            merker["neubau"] = True
            try:
                wait_until_public(url, ctype, timeout_s, poll_s, session, sleep)
            except MedienError:
                merker["pages_tot"] = True
                raise
