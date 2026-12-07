"""Medien über GitHub Pages (Branch `medien`) öffentlich machen."""
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import requests

BRANCH = "medien"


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
