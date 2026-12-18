"""The same finance bot without a model: type the calls yourself.

  python bot_cli.py --mode service  --as rohan list
  python bot_cli.py --mode exchange --as rohan read FIN-7
  python bot_cli.py --mode exchange --as rohan comment PUB-101 "On it"
"""
import argparse, json

from bot import Bot, MODES

p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
p.add_argument("--mode", choices=MODES, required=True)
p.add_argument("--as", dest="user", required=True)
p.add_argument("action", choices=["list", "read", "comment"])
p.add_argument("args", nargs="*")
a = p.parse_args()

bot = Bot(a.mode, a.user)
if a.action == "list":
    status, data, note = bot.list_reports()
elif a.action == "read":
    status, data, note = bot.read_report(a.args[0])
else:
    status, data, note = bot.add_comment(a.args[0], " ".join(a.args[1:]) or "noted")
print(f"HTTP {status}  ({note})")
print(json.dumps(data, indent=1))
