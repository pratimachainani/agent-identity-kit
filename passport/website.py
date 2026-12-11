"""A small website that decides which bots and agents get in.

  python website.py up --mode ua        trust the User-Agent string (what many sites still do)
  python website.py up --mode verify    check Web Bot Auth signatures; unsigned automated traffic is refused

Lab-only setting: http key directories are allowed on 127.0.0.1 / localhost (the draft requires https).
"""
import json, os, sys, time, urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

import common as C

KNOWN_UA = ("ChatGPT-User", "ChatGPT Agent", "GPTBot", "Googlebot", "Google-Agent", "ClaudeBot", "Claude-User")
MAX_WINDOW_S = 24 * 3600          # draft: expires RECOMMENDED no more than 24 h after created
SKEW_S = 30
SEEN_NONCES = {}                  # nonce -> expires (replay check)
MODE = {"value": "verify"}


def log(line):
    text = f"{time.strftime('%H:%M:%S')}  {line}"
    if os.environ.get("PP_QUIET") != "1":
        print(text, flush=True)
    C.STATE.mkdir(exist_ok=True)
    with open(C.STATE / "site.log", "a") as f:
        f.write(text + "\n")


def directory_url(agent_url: str) -> str:
    u = urlparse(agent_url)
    return agent_url if u.path not in ("", "/") else agent_url.rstrip("/") + C.DIR_PATH


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None   # the draft: redirects must not be followed


def fetch_directory(agent_url: str) -> dict:
    u = urlparse(agent_url)
    local = u.hostname in ("127.0.0.1", "localhost")
    if u.scheme != "https" and not local:
        raise ValueError(f"key directory must be https: {agent_url}")
    opener = urllib.request.build_opener(NoRedirect)
    try:
        with opener.open(directory_url(agent_url), timeout=5) as r:
            if r.status != 200:
                raise ValueError(f"directory answered {r.status}")
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise ValueError(f"directory answered {e.code}")
    except urllib.error.URLError as e:
        raise ValueError(f"directory not reachable ({e.reason})")
    except (OSError, json.JSONDecodeError) as e:
        raise ValueError(f"directory not usable ({type(e).__name__})")


def verify(headers, authority: str):
    """Return (agent_url, None) if valid, else (agent_url_or_None, reason)."""
    agent_url = None
    sin = headers.get("Signature-Input")
    if not sin:
        return None, "unsigned"
    try:
        si = C.parse_signature_input(sin)
        p, label = si["params"], si["label"]
        agents = C.parse_dict_strings(headers.get("Signature-Agent", ""))
        member = None
        for m in agents:
            if f'"signature-agent";key="{m}"' in si["components"]:
                member = m
        if p.get("tag") != C.TAG:
            return None, f"tag is '{p.get('tag')}', not web-bot-auth"
        if '"@authority"' not in si["components"] or not member:
            return None, "signature does not cover @authority and Signature-Agent"
        agent_url = agents[member]
        now = time.time()
        if "created" not in p or "expires" not in p:
            return agent_url, "created and expires are required"
        if p["created"] > now + SKEW_S:
            return agent_url, "created is in the future"
        if p["expires"] < now:
            return agent_url, f"expired {int(now - p['expires'])} s ago"
        if p["expires"] - p["created"] > MAX_WINDOW_S:
            return agent_url, "validity window longer than 24 h"
        nonce = p.get("nonce")
        if nonce and nonce in SEEN_NONCES:
            return agent_url, "replay: this nonce was already used"
        jwks = fetch_directory(agent_url)
        jwk = next((k for k in jwks.get("keys", []) if C.thumbprint(k) == p.get("keyid")), None)
        if not jwk:
            return agent_url, "keyid not in the agent's published key directory"
        base = C.signature_base(authority, agent_url, si["raw"], member)
        Ed25519PublicKey.from_public_bytes(C.unb64u(jwk["x"])).verify(C.parse_signature(headers.get("Signature"), label), base)
        if nonce:
            SEEN_NONCES[nonce] = p["expires"]
        return agent_url, None
    except InvalidSignature:
        return agent_url, "bad signature (wrong key, or a signed part was changed)"
    except ValueError as e:
        return agent_url, str(e)
    except Exception as e:  # fail closed on anything unexpected
        return agent_url, f"could not verify ({type(e).__name__})"


class Site(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, status, text):
        raw = (text + "\n").encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        ua = self.headers.get("User-Agent", "")
        authority = self.headers.get("Host", "")
        who = f"UA '{ua[:40]}'"
        if MODE["value"] == "ua":
            if any(k in ua for k in KNOWN_UA):
                log(f"site[ua]      {who}  -> 200 known bot name")
                return self.reply(200, "Welcome, known bot. (I only read your User-Agent.)")
            log(f"site[ua]      {who}  -> 403 unknown bot")
            return self.reply(403, "Unknown bot.")
        agent_url, err = verify(self.headers, authority)
        if err == "unsigned":
            log(f"site[verify]  {who}  unsigned  -> 403 unsigned automated traffic")
            return self.reply(403, "Unsigned automated traffic is not allowed here. Sign your requests (Web Bot Auth).")
        if err:
            log(f"site[verify]  {who}  agent={agent_url}  -> 401 {err}")
            return self.reply(401, f"Signature check failed: {err}")
        log(f"site[verify]  {who}  signed by {agent_url}  -> 200 verified agent")
        return self.reply(200, f"Welcome, verified agent from {agent_url}.")


def serve(mode="verify", port=8502, background=False):
    MODE["value"] = mode
    srv = ThreadingHTTPServer(("127.0.0.1", port), Site)
    if background:
        import threading
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        return srv
    print(f"site on http://127.0.0.1:{port}  mode: {mode}\nCtrl+C to stop.\n", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a or a[0] != "up":
        print(__doc__)
    else:
        serve(a[a.index("--mode") + 1] if "--mode" in a else "verify")
