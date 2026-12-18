"""Shared helpers for the on-behalf-of lab: tiny JWTs (HS256), state files, HTTP calls.

Standard library only. HS256 with one shared lab key keeps the lab readable;
a real authorization server signs with a private key and publishes a JWKS.
"""
import base64, hashlib, hmac, json, os, secrets, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
STATE = Path(os.environ.get("OBO_STATE", HERE / "state"))
IDP_URL = os.environ.get("OBO_IDP", "http://127.0.0.1:8401")
API_URL = os.environ.get("OBO_API", "http://127.0.0.1:8402")
TOKEN_LIFETIME_S = int(os.environ.get("OBO_TOKEN_LIFETIME", "300"))

# Who exists in the lab. Users and the agent each have their own entry.
USERS = {
    "rohan": {"team": "eng", "scopes": ["reports:read", "reports:comment"]},
    "meera":   {"team": "finance",  "scopes": ["reports:read", "reports:comment"]},
}
AGENTS = {
    # The agent's own identity: its own secret, and the most it may ever do.
    "finance-bot": {"allowed_scopes": ["reports:read"],
                 "service_account_scopes": ["reports:read", "reports:read:all"]},
}


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def lab_key() -> bytes:
    STATE.mkdir(exist_ok=True)
    f = STATE / "lab-key.txt"
    if not f.exists():
        f.write_text(secrets.token_hex(32))
        os.chmod(f, 0o600)
    return bytes.fromhex(f.read_text().strip())


def agent_secret(agent: str) -> str:
    """Each agent has its own client secret, kept in state/ (never the user's password)."""
    STATE.mkdir(exist_ok=True)
    f = STATE / f"agent-{agent}.secret"
    if not f.exists():
        f.write_text(secrets.token_urlsafe(24))
        os.chmod(f, 0o600)
    return f.read_text().strip()


def sign(claims: dict) -> str:
    head = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    body = _b64(json.dumps(claims, separators=(",", ":")).encode())
    mac = hmac.new(lab_key(), f"{head}.{body}".encode(), hashlib.sha256).digest()
    return f"{head}.{body}.{_b64(mac)}"


def decode(token: str, verify: bool = True) -> dict:
    try:
        head, body, mac = token.split(".")
    except ValueError:
        raise ValueError("not a JWT")
    if verify:
        want = hmac.new(lab_key(), f"{head}.{body}".encode(), hashlib.sha256).digest()
        if not hmac.compare_digest(want, _unb64(mac)):
            raise ValueError("bad signature")
    return json.loads(_unb64(body))


def new_claims(sub: str, aud: str, scopes: list, **extra) -> dict:
    now = int(time.time())
    c = {"iss": IDP_URL, "sub": sub, "aud": aud, "scope": " ".join(sorted(scopes)),
         "iat": now, "exp": now + TOKEN_LIFETIME_S, "jti": secrets.token_hex(8)}
    c.update(extra)
    return c


def revoked() -> set:
    f = STATE / "revoked-agents.json"
    return set(json.loads(f.read_text())) if f.exists() else set()


def set_revoked(names: set) -> None:
    STATE.mkdir(exist_ok=True)
    (STATE / "revoked-agents.json").write_text(json.dumps(sorted(names)))


def user_token_path(user: str) -> Path:
    return STATE / f"token-{user}.jwt"


def http(method: str, url: str, token: str = None, form: dict = None, body: dict = None):
    """Return (status, json_or_text)."""
    data, headers = None, {}
    if form is not None:
        data = urllib.parse.urlencode(form).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    elif body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            raw, status = r.read().decode(), r.status
    except urllib.error.HTTPError as e:
        raw, status = e.read().decode(), e.code
    try:
        return status, json.loads(raw)
    except json.JSONDecodeError:
        return status, raw
