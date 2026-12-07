"""Token verlängern und als Repo-Secret IG_TOKEN zurückschreiben. Token wird nie ausgegeben.
Doku: https://docs.github.com/en/rest/actions/secrets#create-or-update-a-repository-secret"""
import base64
import logging
import os
import sys

import requests

from .instagram import InstagramClient, InstagramError
from .konfig import lade_config

log = logging.getLogger("token_refresh")
GH = "https://api.github.com"


def encrypt_secret(public_key_b64, value):
    from nacl import encoding, public
    key = public.PublicKey(public_key_b64.encode(), encoding.Base64Encoder())
    return base64.b64encode(public.SealedBox(key).encrypt(value.encode())).decode()


def update_secret(owner, repo, name, value, gh_pat, session=None):
    s = session or requests.Session()
    h = {"Authorization": f"Bearer {gh_pat}", "Accept": "application/vnd.github+json",
         "X-GitHub-Api-Version": "2022-11-28"}
    base = f"{GH}/repos/{owner}/{repo}/actions/secrets"
    r = s.get(f"{base}/public-key", headers=h, timeout=30)
    if r.status_code != 200:
        raise RuntimeError(f"GitHub public-key: HTTP {r.status_code}")
    pk = r.json()
    r = s.put(f"{base}/{name}", headers=h, timeout=30,
              json={"encrypted_value": encrypt_secret(pk["key"], value), "key_id": pk["key_id"]})
    if r.status_code not in (201, 204):
        raise RuntimeError(f"GitHub Secret schreiben: HTTP {r.status_code}")


def main(env=None, client=None, session=None):
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    env = os.environ if env is None else env
    for k in ("IG_TOKEN", "IG_USER_ID", "GH_PAT"):
        if not env.get(k):
            log.error("Env %s fehlt", k)
            return 2
    if env.get("GITHUB_REPOSITORY"):
        owner, repo = env["GITHUB_REPOSITORY"].split("/", 1)
    else:
        c = lade_config()
        owner, repo = c["owner"], c["repo"]
    client = client or InstagramClient(env["IG_TOKEN"], env["IG_USER_ID"])
    try:
        neu, expires = client.refresh_token()
        update_secret(owner, repo, "IG_TOKEN", neu, env["GH_PAT"], session)
    except (InstagramError, RuntimeError) as e:
        log.error("Token-Refresh fehlgeschlagen: %s", str(e).replace(env["GH_PAT"], "***"))
        return 1
    log.info("Token verlängert, Secret aktualisiert (gültig %s s)", expires)
    return 0


if __name__ == "__main__":
    sys.exit(main())
