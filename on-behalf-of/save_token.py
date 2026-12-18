"""Ask the finance bot for the token it would use, and save it so you can inspect or replay it.

  python save_token.py exchange     the bot acting FOR Rohan   -> state/exchanged.jwt
  python save_token.py service      the bot acting as itself   -> state/service.jwt
  python save_token.py exchange --as meera

The lab must be running (python lab.py up), and the user signed in (python lab.py login rohan).
"""
import argparse

import common as C
from bot import Bot

p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
p.add_argument("mode", choices=["exchange", "service"])
p.add_argument("--as", dest="user", default="rohan")
a = p.parse_args()

tok, note = Bot(a.mode, a.user).token("reports:read" if a.mode == "exchange" else "")
if tok is None:
    raise SystemExit(note)
path = C.STATE / ("exchanged.jwt" if a.mode == "exchange" else "service.jwt")
path.write_text(tok)
print(f"saved {path.relative_to(C.HERE)}  ({note})")
