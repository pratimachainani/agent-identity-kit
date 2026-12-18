"""Call the reports API straight, with no bot in between. Shows what one token can do.

  python direct_call.py --as rohan comment PUB-101 "noted"      Rohan himself, with his own direct token
  python direct_call.py --as rohan read PUB-101
  python direct_call.py --token state/exchanged.jwt read PUB-101  any saved token, for example the bot's

Run `python lab.py login rohan --direct` first for --as rohan.
"""
import argparse, json
from pathlib import Path

import common as C

p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
who = p.add_mutually_exclusive_group(required=True)
who.add_argument("--as", dest="user", help="use this user's direct token (state/token-<user>-direct.jwt)")
who.add_argument("--token", help="path to a saved token file")
p.add_argument("action", choices=["read", "comment"])
p.add_argument("report_id")
p.add_argument("text", nargs="*")
a = p.parse_args()

path = Path(a.token) if a.token else C.STATE / f"token-{a.user.lower()}-direct.jwt"
if not path.exists():
    raise SystemExit(f"no token at {path}. For --as, run: python lab.py login {a.user} --direct")
tok = path.read_text().strip()
if a.action == "read":
    status, data = C.http("GET", f"{C.API_URL}/reports/{a.report_id}", token=tok)
else:
    status, data = C.http("POST", f"{C.API_URL}/reports/{a.report_id}/comments", token=tok,
                          body={"text": " ".join(a.text) or "noted"})
print(f"HTTP {status}")
print(json.dumps(data, indent=1))
