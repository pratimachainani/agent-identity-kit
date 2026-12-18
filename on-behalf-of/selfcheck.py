"""Run every case of the lab in about 5 seconds, with no model and no network.

  python selfcheck.py

It starts its own IdP and API on ports 8411/8412 with a throwaway state folder,
so it never touches your running lab. The last line is the pass mark.
"""
import os, sys, tempfile, time

os.environ["OBO_STATE"] = tempfile.mkdtemp(prefix="obo-selfcheck-")
os.environ["OBO_IDP"] = "http://127.0.0.1:8411"
os.environ["OBO_API"] = "http://127.0.0.1:8412"
os.environ["OBO_QUIET"] = "1"
for k in ("OBO_IDP_NO_ACT", "OBO_API_SKIP_AUD"):
    os.environ.pop(k, None)

import common as C  # noqa: E402
import lab          # noqa: E402
from bot import Bot  # noqa: E402

servers = lab.serve(8411, 8412)
C.agent_secret("finance-bot")
lab.login("rohan")
lab.login("rohan", direct=True)
time.sleep(0.2)

rows, ok = [], {}


def case(name, status, want, note=""):
    good = status == want
    shown = {True: "yes", False: "no"}.get(status, status) if isinstance(status, bool) else status
    rows.append((name, shown, "ok" if good else "UNEXPECTED", note))
    ok[name] = good
    return status


def api_as_rohan_direct(path):
    tok = (C.STATE / "token-rohan-direct.jwt").read_text()
    return C.http("GET", f"{C.API_URL}{path}", token=tok)[0]


# 1. Service account: the bot's own key, used for whoever asks.
svc = Bot("service", "rohan")
case("service · Rohan lists the reports", svc.list_reports()[0], 200)
s, data, _ = svc.list_reports()
case("service · Rohan sees finance reports in the list?", any(t["id"].startswith("FIN") for t in data), True, "the leak")
case("service · Rohan's bot reads FIN-7", svc.read_report("FIN-7")[0], 200, "the leak")

# 2. Passthrough: the bot forwards Rohan's token (issued to the bot, not to the API).
pt = Bot("passthrough", "rohan")
case("passthrough · Rohan's bot reads PUB-101", pt.read_report("PUB-101")[0], 401, "API checks aud: safe but broken")
os.environ["OBO_API_SKIP_AUD"] = "1"
case("passthrough + lazy API · reads PUB-101", pt.read_report("PUB-101")[0], 200, "works only because the API skipped aud")
os.environ.pop("OBO_API_SKIP_AUD")

# 3. Exchange: new token names Rohan (sub) and the bot (act); scope = Rohan AND bot.
ex = Bot("exchange", "rohan")
case("exchange · Rohan's bot reads PUB-101", ex.read_report("PUB-101")[0], 200)
s, data, _ = ex.list_reports()
case("exchange · Rohan sees finance reports in the list?", s == 200 and any(t["id"].startswith("FIN") for t in data), False)
case("exchange · Rohan's bot reads FIN-7", ex.read_report("FIN-7")[0], 403, "never more than Rohan")
case("exchange · bot comments for Rohan", ex.add_comment("PUB-101", "on it")[0], 403, "never more than the bot")
case("direct · Rohan comments himself", C.http("POST", f"{C.API_URL}/reports/PUB-101/comments",
     token=(C.STATE / "token-rohan-direct.jwt").read_text(), body={"text": "on it"})[0], 201)

# 4. Switch off the agent: the bot stops, Rohan does not.
stolen, _ = ex.token("reports:read")
C.set_revoked({"finance-bot"})
case("revoked · bot reads PUB-101", ex.read_report("PUB-101")[0], 401)
case("revoked · stolen exchanged token", C.http("GET", f"{C.API_URL}/reports/PUB-101", token=stolen)[0], 401)
case("revoked · Rohan reads PUB-101 himself", api_as_rohan_direct("/reports/PUB-101"), 200)
C.set_revoked(set())

# 5. Tokens that should never work.
expired = C.sign(dict(C.decode(stolen), exp=int(time.time()) - 5))
case("expired exchanged token", C.http("GET", f"{C.API_URL}/reports/PUB-101", token=expired)[0], 401)
other = C.sign(dict(C.decode(stolen), aud="payroll-api"))
case("token for another API", C.http("GET", f"{C.API_URL}/reports/PUB-101", token=other)[0], 401)
meera_tok = C.sign(C.new_claims("meera", "some-other-bot", C.USERS["meera"]["scopes"]))
st, _ = C.http("POST", f"{C.IDP_URL}/token", form={
    "client_id": "finance-bot", "client_secret": C.agent_secret("finance-bot"),
    "grant_type": "urn:ietf:params:oauth:grant-type:token-exchange",
    "subject_token": meera_tok, "audience": "reports-api", "scope": "reports:read"})
case("bot exchanges a token Meera gave another bot", st, 400)

# 6. The impersonation-style exchange (no act claim).
os.environ["OBO_IDP_NO_ACT"] = "1"
t_noact, _ = ex.token("reports:read")
os.environ.pop("OBO_IDP_NO_ACT")
case("exchange without act · token names the bot?", "act" in C.decode(t_noact), False, "the API can't see the agent")
C.set_revoked({"finance-bot"})
case("exchange without act · after revoke, token still works", C.http("GET", f"{C.API_URL}/reports/PUB-101", token=t_noact)[0], 200,
     "the API can't tell which tokens came from the bot")
C.set_revoked(set())

for s in servers:
    s.shutdown()

w = max(len(r[0]) for r in rows)
for name, status, flag, note in rows:
    print(f"{name:<{w}}  {status!s:>3}  {flag:<10} {note}")

log = (C.STATE / "api.log").read_text().splitlines()
ex_lines = [l for l in log if "API" in l and "who=rohan" in l and "via=agent:finance-bot" in l]
need = ["exchange · Rohan's bot reads FIN-7", "exchange · bot comments for Rohan",
        "revoked · bot reads PUB-101", "revoked · stolen exchanged token", "revoked · Rohan reads PUB-101 himself"]
met = all(ok[n] for n in need) and len(ex_lines) > 0
print()
print(f"API log lines naming both Rohan and the bot: {len(ex_lines)}")
print(f"PASS MARK: {'MET' if met else 'NOT MET'}  (exchange: never more than Rohan, never more than the bot, "
      f"switch off the bot alone, both names in the log)")
print(f"unexpected results: {sum(1 for v in ok.values() if not v)} of {len(ok)}")
sys.exit(0 if met and all(ok.values()) else 1)
