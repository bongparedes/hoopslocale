"""
Uploads a DRAFT copy of the website to Netlify and prints a link you can share.

    python deploy_preview.py          (or double-click run_preview.bat)

- Needs your Netlify personal access token in netlify_token.txt in this folder (one line),
  or in an environment variable called NETLIFY_AUTH_TOKEN.
- The first time, it creates a Netlify site called "hoopslocale-preview-xxxx" and remembers it
  in netlify_preview_site.json. Later runs upload to the same site.
- Draft uploads don't use Netlify's monthly credits. Each one gets its own link; the latest
  link is also saved in logs/preview_link.txt.
- Only the "website" folder is uploaded. Your keys and tokens are never uploaded.
"""

import hashlib
import json
import os
import secrets
import sys
import time
from pathlib import Path

import requests

PROJECT = Path(__file__).parent
SITE_FOLDER = PROJECT / "website"
TOKEN_FILE = PROJECT / "netlify_token.txt"
SITE_FILE = PROJECT / "netlify_preview_site.json"
LINK_FILE = PROJECT / "logs" / "preview_link.txt"
API = "https://api.netlify.com/api/v1"

# Files in the website folder that shouldn't be uploaded
SKIP_NAMES = {".DS_Store", "Thumbs.db", "desktop.ini"}


def load_token():
    token = os.environ.get("NETLIFY_AUTH_TOKEN", "").strip()
    if not token and TOKEN_FILE.exists():
        token = TOKEN_FILE.read_text(encoding="utf-8").strip()
    return token or None


def ask(session, method, path, **kwargs):
    response = session.request(method, API + path, timeout=60, **kwargs)
    if response.status_code == 401:
        raise RuntimeError("Netlify didn't accept the token. Check netlify_token.txt (or make a new token).")
    if not response.ok:
        raise RuntimeError(f"Netlify said {response.status_code}: {response.text[:300]}")
    return response.json() if response.content else {}


def get_site(session):
    """The Netlify site we upload previews to (made the first time)."""
    if SITE_FILE.exists():
        site_id = json.loads(SITE_FILE.read_text(encoding="utf-8"))["site_id"]
        try:
            return ask(session, "GET", f"/sites/{site_id}")
        except RuntimeError:
            print("The saved preview site wasn't found on Netlify (deleted?), making a new one...")
    name = f"hoopslocale-preview-{secrets.token_hex(2)}"
    site = ask(session, "POST", "/sites", json={"name": name})
    SITE_FILE.write_text(json.dumps({"site_id": site["id"], "name": site["name"]}, indent=1), encoding="utf-8")
    print(f"Made a new Netlify site for previews: {site['name']}")
    return site


def website_files():
    """{'/path/in/site': (local_path, sha1)} for everything in the website folder."""
    files = {}
    for path in sorted(SITE_FOLDER.rglob("*")):
        if path.is_file() and path.name not in SKIP_NAMES:
            digest = hashlib.sha1(path.read_bytes()).hexdigest()
            files["/" + path.relative_to(SITE_FOLDER).as_posix()] = (path, digest)
    return files


def main():
    token = load_token()
    if not token:
        print(f"No Netlify token found. Save it in {TOKEN_FILE.name} in this folder first.")
        return 1

    session = requests.Session()
    session.headers.update({"Authorization": f"Bearer {token}", "User-Agent": "hoopslocale-preview"})

    try:
        site = get_site(session)
        files = website_files()
        print(f"Uploading a draft of the website ({len(files)} files) to {site['name']}...")

        deploy = ask(session, "POST", f"/sites/{site['id']}/deploys", json={
            "files": {p: digest for p, (_, digest) in files.items()},
            "draft": True,
        })
        needed = set(deploy.get("required", []))
        to_send = [(p, local) for p, (local, digest) in files.items() if digest in needed]
        for count, (site_path, local) in enumerate(to_send, start=1):
            session.put(f"{API}/deploys/{deploy['id']}/files{site_path}", data=local.read_bytes(),
                        headers={"Content-Type": "application/octet-stream"}, timeout=120).raise_for_status()
            if count % 20 == 0 or count == len(to_send):
                print(f"  sent {count} of {len(to_send)} changed files")

        # Wait for Netlify to finish processing
        for _ in range(60):
            deploy = ask(session, "GET", f"/deploys/{deploy['id']}")
            if deploy["state"] == "ready":
                break
            if deploy["state"] == "error":
                raise RuntimeError(f"Netlify couldn't publish the draft: {deploy.get('error_message')}")
            time.sleep(2)
        else:
            raise RuntimeError("Netlify is taking unusually long. Check the site's Deploys page on netlify.com.")
    except (RuntimeError, requests.RequestException) as problem:
        print(f"\nProblem: {problem}")
        return 1

    link = deploy.get("deploy_ssl_url") or deploy.get("deploy_url")
    LINK_FILE.parent.mkdir(exist_ok=True)
    LINK_FILE.write_text(link + "\n", encoding="utf-8")
    print(f"\nDone! Share this link:\n\n    {link}\n")
    print("It's a snapshot: scores and cards stay as they are now. Run this again for a fresh link.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
