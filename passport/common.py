"""Web Bot Auth in plain Python: keys, the key directory, and HTTP Message Signatures (RFC 9421).

Follows draft-ietf-webbotauth-httpsig-protocol-01 (29 Oct 2026):
  Signature-Agent: sig1="https://your-agent.example"          (dictionary form)
  Signature-Input: sig1=("@authority" "signature-agent";key="sig1");created=..;expires=..;
                   keyid="<JWK thumbprint>";alg="ed25519";nonce="..";tag="web-bot-auth"
  Signature:       sig1=:<base64 signature>:
  Key directory:   <agent origin>/.well-known/http-message-signatures-directory  (a JWKS)
"""
import base64, hashlib, json, os, re, secrets, time
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

HERE = Path(__file__).resolve().parent
STATE = Path(os.environ.get("PP_STATE", HERE / "state"))
DIR_PATH = "/.well-known/http-message-signatures-directory"
DIR_TYPE = "application/http-message-signatures-directory+json"
TAG = "web-bot-auth"
LIFETIME_S = int(os.environ.get("PP_LIFETIME", "60"))   # the draft recommends at most 24 h; short is safer


def b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def unb64u(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


# ------------------------------------------------------------------ keys
def public_jwk(pub: Ed25519PublicKey) -> dict:
    raw = pub.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return {"kty": "OKP", "crv": "Ed25519", "x": b64u(raw)}


def thumbprint(jwk: dict) -> str:
    """JWK SHA-256 thumbprint (RFC 7638; RFC 8037 A.3 for OKP): required members, sorted, no spaces."""
    req = {"crv": jwk["crv"], "kty": jwk["kty"], "x": jwk["x"]}
    return b64u(hashlib.sha256(json.dumps(req, separators=(",", ":"), sort_keys=True).encode()).digest())


def new_key(path: Path) -> Ed25519PrivateKey:
    k = Ed25519PrivateKey.generate()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                     serialization.NoEncryption()))
    os.chmod(path, 0o600)
    return k


def load_key(path: Path) -> Ed25519PrivateKey:
    return serialization.load_pem_private_key(path.read_bytes(), password=None)


def directory_json(keys: list) -> str:
    jwks = []
    for k in keys:
        j = public_jwk(k.public_key())
        j["kid"] = thumbprint(j)
        jwks.append(j)
    return json.dumps({"keys": jwks}, indent=1)


# ------------------------------------------------------------------ signing
def params_string(created: int, expires: int, keyid: str, nonce: str, member: str = "sig1") -> str:
    return (f'("@authority" "signature-agent";key="{member}")'
            f';created={created};expires={expires};keyid="{keyid}";alg="ed25519";nonce="{nonce}";tag="{TAG}"')


def signature_base(authority: str, agent_url: str, params: str, member: str = "sig1") -> bytes:
    lines = [f'"@authority": {authority.lower()}',
             f'"signature-agent";key="{member}": "{agent_url}"',
             f'"@signature-params": {params}']
    return "\n".join(lines).encode()


def sign_headers(key: Ed25519PrivateKey, agent_url: str, authority: str, lifetime: int = None) -> dict:
    now = int(time.time())
    keyid = thumbprint(public_jwk(key.public_key()))
    params = params_string(now, now + (lifetime or LIFETIME_S), keyid, b64u(secrets.token_bytes(32)))
    sig = key.sign(signature_base(authority, agent_url, params))
    return {"Signature-Agent": f'sig1="{agent_url}"',
            "Signature-Input": f"sig1={params}",
            "Signature": f"sig1=:{base64.b64encode(sig).decode()}:"}


# ------------------------------------------------------------------ parsing (just enough of RFC 8941)
def parse_dict_strings(value: str) -> dict:
    """sig1="https://a", sig2="https://b"  ->  {"sig1": "https://a", ...}"""
    return dict(re.findall(r'([a-z*][a-z0-9_\-.*]*)="([^"]*)"', value or ""))


def parse_signature_input(value: str) -> dict:
    m = re.match(r'\s*([a-z*][a-z0-9_\-.*]*)=(\(.*?\))(.*)$', value or "")
    if not m:
        raise ValueError("Signature-Input is missing or malformed")
    label, inner, rest = m.groups()
    params = {}
    for k, v in re.findall(r';([a-z]+)=("[^"]*"|-?\d+)', rest):
        params[k] = v.strip('"') if v.startswith('"') else int(v)
    return {"label": label, "components": inner, "params": params, "raw": inner + rest}


def parse_signature(value: str, label: str) -> bytes:
    m = re.search(rf'{re.escape(label)}=:([A-Za-z0-9+/=]+):', value or "")
    if not m:
        raise ValueError("Signature header is missing or malformed")
    return base64.b64decode(m.group(1))
