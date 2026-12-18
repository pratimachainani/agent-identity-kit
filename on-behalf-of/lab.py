"""The lab: a tiny authorization server (IdP) and a reports API, on your own machine.

  python lab.py up                      start both (Ctrl+C to stop)
  python lab.py login rohan             Rohan signs in; his token is for the bot (aud finance-bot)
  python lab.py login rohan --direct    a token Rohan uses himself, straight to the API
  python lab.py revoke finance-bot         switch off the agent (not Rohan)
  python lab.py restore finance-bot        switch it back on

Settings to show the risks (set before `up`):
  OBO_IDP_NO_ACT=1     token exchange leaves out the act claim (impersonation-style tokens)
  OBO_API_SKIP_AUD=1   the API forgets to check the audience (the "lazy API")
"""
import json, os, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import common as C

EXCHANGE = "urn:ietf:params:oauth:grant-type:token-exchange"
API_AUD = "reports-api"
REPORTS = json.loads((C.HERE / "data" / "reports.json").read_text())


def log(line: str) -> None:
    stamp = time.strftime("%H:%M:%S")
    text = f"{stamp}  {line}"
    if os.environ.get("OBO_QUIET") != "1":
        print(text, flush=True)
    C.STATE.mkdir(exist_ok=True)
    with open(C.STATE / "api.log", "a") as f:
        f.write(text + "\n")


class Base(BaseHTTPRequestHandler):
    def log_message(self, *a):  # keep the terminal for our own log lines
        pass

    def send(self, status: int, payload) -> None:
        raw = json.dumps(payload, indent=1).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


# ---------------------------------------------------------------- the IdP
class IdP(Base):
    def do_POST(self):
        if urlparse(self.path).path != "/token":
            return self.send(404, {"error": "not_found"})
        n = int(self.headers.get("Content-Length", 0))
        form = {k: v[0] for k, v in parse_qs(self.rfile.read(n).decode()).items()}
        agent = form.get("client_id", "")
        # 1. The agent proves who IT is, with its own secret. Never a user's password.
        if agent not in C.AGENTS or form.get("client_secret") != C.agent_secret(agent):
            log(f"IdP   token request from unknown or wrong client '{agent}' -> 401")
            return self.send(401, {"error": "invalid_client"})
        if agent in C.revoked():
            log(f"IdP   token request from {agent} -> 401 (agent switched off)")
            return self.send(401, {"error": "invalid_client", "error_description": "agent revoked"})
        grant = form.get("grant_type")

        if grant == "client_credentials":
            # The service-account way: the agent acting as itself, with its own big scopes.
            scopes = C.AGENTS[agent]["service_account_scopes"]
            tok = C.sign(C.new_claims(f"agent:{agent}", API_AUD, scopes, client_id=agent))
            log(f"IdP   service-account token for agent:{agent}  scope='{' '.join(scopes)}'")
            return self.send(200, {"access_token": tok, "token_type": "Bearer"})

        if grant == EXCHANGE:
            # 2. The user's token is only evidence that this user asked. Check it.
            try:
                subj = C.decode(form.get("subject_token", ""))
            except ValueError as e:
                return self.send(400, {"error": "invalid_grant", "error_description": str(e)})
            if subj.get("exp", 0) < time.time():
                return self.send(400, {"error": "invalid_grant", "error_description": "subject token expired"})
            if subj.get("aud") != agent:
                log(f"IdP   exchange refused: {subj.get('sub')}'s token was issued to '{subj.get('aud')}', not to {agent}")
                return self.send(400, {"error": "invalid_grant", "error_description": "subject token not issued to this agent"})
            user = subj["sub"]
            asked = set(form.get("scope", "").split()) or {"reports:read"}
            # 3. The new token gets only what the user may do AND the agent may do.
            granted = asked & set(C.USERS[user]["scopes"]) & set(C.AGENTS[agent]["allowed_scopes"])
            extra = {"client_id": agent}
            if os.environ.get("OBO_IDP_NO_ACT") != "1":
                extra["act"] = {"sub": f"agent:{agent}"}   # RFC 8693 delegation: the agent is named
            tok = C.sign(C.new_claims(user, form.get("audience", API_AUD), granted, **extra))
            who = f"{user} via agent:{agent}" if "act" in extra else f"{user} (no act claim)"
            log(f"IdP   exchange: {who}  asked='{' '.join(sorted(asked))}'  granted='{' '.join(sorted(granted)) or '(none)'}'")
            return self.send(200, {"access_token": tok, "issued_token_type": "urn:ietf:params:oauth:token-type:access_token",
                                   "token_type": "Bearer", "scope": " ".join(sorted(granted))})

        return self.send(400, {"error": "unsupported_grant_type"})


# ---------------------------------------------------------------- the API
def visible(report: dict, claims: dict) -> bool:
    scopes = claims.get("scope", "").split()
    if claims["sub"].startswith("agent:"):
        return "reports:read:all" in scopes          # a service account sees what its scope says
    team = C.USERS.get(claims["sub"], {}).get("team")
    return report["visibility"] == "all" or report["visibility"] == f"team:{team}"


class API(Base):
    def check(self):
        auth = self.headers.get("Authorization", "")
        if not auth.startswith("Bearer "):
            return None, (401, "no token")
        try:
            c = C.decode(auth[7:])
        except ValueError as e:
            return None, (401, str(e))
        if c.get("exp", 0) < time.time():
            return c, (401, "token expired")
        if os.environ.get("OBO_API_SKIP_AUD") != "1" and c.get("aud") != API_AUD:
            return c, (401, f"wrong audience '{c.get('aud')}' (this API is '{API_AUD}')")
        actor = c.get("act", {}).get("sub") or (c["sub"] if c["sub"].startswith("agent:") else None)
        if actor and actor.split(":", 1)[1] in C.revoked():
            return c, (401, f"{actor} is switched off")
        return c, None

    def who(self, c) -> str:
        if not c:
            return "who=?"
        act = c.get("act", {}).get("sub")
        return f"who={c['sub']}  via={act}" if act else f"who={c['sub']}"

    def route(self, method):
        path = urlparse(self.path).path.rstrip("/")
        c, err = self.check()
        if err:
            log(f"API   {method} {path}  {self.who(c)}  -> {err[0]} {err[1]}")
            return self.send(err[0], {"error": err[1]})
        scopes = c.get("scope", "").split()
        parts = path.split("/")[1:]
        if parts == ["reports"] and method == "GET":
            if "reports:read" not in scopes:
                return self.deny(method, path, c, "no reports:read scope")
            rows = [{"id": t["id"], "title": t["title"]} for t in REPORTS if visible(t, c)]
            log(f"API   {method} {path}  {self.who(c)}  -> 200 ({len(rows)} reports)")
            return self.send(200, rows)
        if len(parts) >= 2 and parts[0] == "reports":
            t = next((t for t in REPORTS if t["id"] == parts[1]), None)
            if not t:
                log(f"API   {method} {path}  {self.who(c)}  -> 404")
                return self.send(404, {"error": "no such report"})
            if not visible(t, c):
                return self.deny(method, path, c, f"{t['id']} is not visible to {c['sub']}")
            if len(parts) == 2 and method == "GET":
                if "reports:read" not in scopes:
                    return self.deny(method, path, c, "no reports:read scope")
                log(f"API   {method} {path}  {self.who(c)}  -> 200")
                return self.send(200, t)
            if len(parts) == 3 and parts[2] == "comments" and method == "POST":
                if "reports:comment" not in scopes:
                    return self.deny(method, path, c, "no reports:comment scope")
                log(f"API   {method} {path}  {self.who(c)}  -> 201 comment added")
                return self.send(201, {"ok": True, "author": c["sub"], "via": c.get("act", {}).get("sub")})
        return self.send(404, {"error": "not_found"})

    def deny(self, method, path, c, why):
        log(f"API   {method} {path}  {self.who(c)}  -> 403 {why}")
        return self.send(403, {"error": why})

    def do_GET(self):
        self.route("GET")

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        self.rfile.read(n)
        self.route("POST")


def serve(idp_port=8401, api_port=8402):
    """Start both servers in background threads; return them (used by selfcheck too)."""
    servers = [ThreadingHTTPServer(("127.0.0.1", idp_port), IdP),
               ThreadingHTTPServer(("127.0.0.1", api_port), API)]
    for s in servers:
        threading.Thread(target=s.serve_forever, daemon=True).start()
    return servers


def login(user: str, direct: bool = False) -> str:
    if user not in C.USERS:
        sys.exit(f"unknown user '{user}' (try: {', '.join(C.USERS)})")
    aud = API_AUD if direct else "finance-bot"
    claims = C.new_claims(user, aud, C.USERS[user]["scopes"])
    claims["exp"] = claims["iat"] + 3600   # a user session lasts an hour; tokens the bot gets last 5 minutes
    tok = C.sign(claims)
    path = C.STATE / (f"token-{user}-direct.jwt" if direct else f"token-{user}.jwt")
    C.STATE.mkdir(exist_ok=True)
    path.write_text(tok)
    return str(path)


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return
    cmd = argv[0]
    if cmd == "up":
        C.agent_secret("finance-bot")
        serve()
        flags = [k for k in ("OBO_IDP_NO_ACT", "OBO_API_SKIP_AUD") if os.environ.get(k) == "1"]
        print(f"IdP {C.IDP_URL}  ·  reports API {C.API_URL}  ·  risk settings on: {', '.join(flags) or 'none'}")
        print("Logs below. Ctrl+C to stop.\n", flush=True)
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            print("\nstopped")
    elif cmd == "login":
        p = login(argv[1], direct="--direct" in argv)
        print(f"{argv[1]} signed in. Token saved to {os.path.relpath(p)}")
    elif cmd == "revoke":
        C.set_revoked(C.revoked() | {argv[1]})
        print(f"{argv[1]} switched off. Users keep their own access.")
    elif cmd == "restore":
        C.set_revoked(C.revoked() - {argv[1]})
        print(f"{argv[1]} switched back on.")
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
