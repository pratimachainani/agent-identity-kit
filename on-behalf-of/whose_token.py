"""Whose token is this? Paste any JWT access token (from this lab, Keycloak, Okta, Entra, Auth0...).

  python whose_token.py <token>
  python whose_token.py state/token-rohan.jwt
  pbpaste | python whose_token.py

It reads the claims without checking the signature (it only explains; it never trusts) and tells you
if an agent is acting AS a user (impersonation), FOR a user (delegation), or as ITSELF.
"""
import base64, json, sys, time
from pathlib import Path


def claims_of(token: str) -> dict:
    parts = token.strip().split(".")
    if len(parts) != 3:
        sys.exit("That is not a JWT (it needs three parts separated by dots). Opaque tokens can't be read here.")
    body = parts[1] + "=" * (-len(parts[1]) % 4)
    return json.loads(base64.urlsafe_b64decode(body))


def main():
    raw = sys.argv[1] if len(sys.argv) > 1 else sys.stdin.read()
    if Path(raw.strip()).is_file():
        raw = Path(raw.strip()).read_text()
    elif raw.strip().endswith(".jwt") or "/" in raw.strip():
        here = Path(raw.strip()).parent
        saved = sorted(str(f) for f in here.glob("*.jwt")) if here.is_dir() else []
        sys.exit(f"No such file: {raw.strip()}" + (f"\nSaved tokens: {', '.join(saved)}" if saved else ""))
    c = claims_of(raw)
    sub, act = c.get("sub", "?"), c.get("act")
    client = c.get("azp") or c.get("appid") or c.get("client_id") or c.get("cid")
    aud = c.get("aud")
    left = int(c.get("exp", 0) - time.time())
    scope = c.get("scope", c.get("scp", ""))
    scope = " ".join(scope) if isinstance(scope, list) else scope

    print(f"subject (sub)   {sub}")
    print(f"actor (act)     {json.dumps(act) if act else '(none)'}")
    print(f"client          {client or '(none)'}")
    print(f"audience (aud)  {aud}")
    print(f"scope           {scope or '(none)'}")
    print(f"expires in      {left} s" if left > 0 else f"expired       {-left} s ago")
    print()

    if act:
        chain, a = [], act
        while a:
            chain.append(a.get("sub", "?"))
            a = a.get("act")
        print(f"DELEGATION: {' <- '.join(chain)} acting FOR {sub}.")
        print("  The API can tell the agent from the person, and can switch off the agent alone.")
    elif (str(sub).startswith(("agent:", "service-account", "agt_")) or (client and client == sub)
          or c.get("idtyp") == "app" or c.get("sub_profile") == "ai_agent"
          or str(c.get("preferred_username", "")).startswith("service-account-")
          or ("roles" in c and "scp" not in c and c.get("oid") == sub)):
        # agent: / service-account: this lab and Keycloak; idtyp=app or roles without scp: Entra app-only;
        # sub_profile=ai_agent / agt_: Auth0 agent as principal
        print(f"AGENT AS ITSELF: {sub}. Its own identity and its own permissions.")
        print("  Right for an agent that works for itself. Wrong for a bot that answers many people:")
        print("  it can read whatever this identity can read, whoever asked.")
    else:
        print(f"LOOKS LIKE THE PERSON: {sub} (no act claim).")
        if client:
            print(f"  The token was requested by '{client}', but nothing in it says an agent is acting.")
            print("  To the API, the agent and the person are the same caller: that is impersonation.")
        else:
            print("  If an agent is sending this token, it is acting AS the person (impersonation).")

    warn = []
    if left > 3600:
        warn.append(f"lives {left // 60} minutes: long for a token an agent holds")
    if any(s in scope.split() for s in ("*", "all", "admin")) or ":all" in scope:
        warn.append(f"broad scope '{scope}'")
    if isinstance(aud, list) and len(aud) > 1:
        warn.append(f"valid for {len(aud)} audiences: one stolen copy works in all of them")
    for w in warn:
        print(f"WATCH: {w}")


if __name__ == "__main__":
    main()
