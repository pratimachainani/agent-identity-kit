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
C.agent_secret("team-bot")
lab.login("alice")
lab.login("alice", direct=True)
time.sleep(0.2)

rows, ok = [], {}


def case(name, status, want, note=""):
    good = status == want
    shown = {True: "yes", False: "no"}.get(status, status) if isinstance(status, bool) else status
    rows.append((name, shown, "ok" if good else "UNEXPECTED", note))
    ok[name] = good
    return status


def api_as_alice_direct(path):
    tok = (C.STATE / "token-alice-direct.jwt").read_text()
    return C.http("GET", f"{C.API_URL}{path}", token=tok)[0]


# 1. Service account: the bot's own key, used for whoever asks.
svc = Bot("service", "alice")
case("service · Alice lists the board", svc.list_tickets()[0], 200)
s, data, _ = svc.list_tickets()
case("service · Alice sees HR tickets on the board?", any(t["id"].startswith("HR") for t in data), True, "the leak")
case("service · Alice's bot reads HR-7", svc.read_ticket("HR-7")[0], 200, "the leak")

# 2. Passthrough: the bot forwards Alice's token (issued to the bot, not to the API).
pt = Bot("passthrough", "alice")
case("passthrough · Alice's bot reads ENG-101", pt.read_ticket("ENG-101")[0], 401, "API checks aud: safe but broken")
os.environ["OBO_API_SKIP_AUD"] = "1"
case("passthrough + lazy API · reads ENG-101", pt.read_ticket("ENG-101")[0], 200, "works only because the API skipped aud")
os.environ.pop("OBO_API_SKIP_AUD")

# 3. Exchange: new token names Alice (sub) and the bot (act); scope = Alice AND bot.
ex = Bot("exchange", "alice")
case("exchange · Alice's bot reads ENG-101", ex.read_ticket("ENG-101")[0], 200)
s, data, _ = ex.list_tickets()
case("exchange · Alice sees HR tickets on the board?", s == 200 and any(t["id"].startswith("HR") for t in data), False)
case("exchange · Alice's bot reads HR-7", ex.read_ticket("HR-7")[0], 403, "never more than Alice")
case("exchange · bot comments for Alice", ex.add_comment("ENG-101", "on it")[0], 403, "never more than the bot")
case("direct · Alice comments herself", C.http("POST", f"{C.API_URL}/tickets/ENG-101/comments",
     token=(C.STATE / "token-alice-direct.jwt").read_text(), body={"text": "on it"})[0], 201)

# 4. Switch off the agent: the bot stops, Alice does not.
stolen, _ = ex.token("tickets:read")
C.set_revoked({"team-bot"})
case("revoked · bot reads ENG-101", ex.read_ticket("ENG-101")[0], 401)
case("revoked · stolen exchanged token", C.http("GET", f"{C.API_URL}/tickets/ENG-101", token=stolen)[0], 401)
case("revoked · Alice reads ENG-101 herself", api_as_alice_direct("/tickets/ENG-101"), 200)
C.set_revoked(set())

# 5. Tokens that should never work.
expired = C.sign(dict(C.decode(stolen), exp=int(time.time()) - 5))
case("expired exchanged token", C.http("GET", f"{C.API_URL}/tickets/ENG-101", token=expired)[0], 401)
other = C.sign(dict(C.decode(stolen), aud="payroll-api"))
case("token for another API", C.http("GET", f"{C.API_URL}/tickets/ENG-101", token=other)[0], 401)
bob_tok = C.sign(C.new_claims("bob", "some-other-bot", C.USERS["bob"]["scopes"]))
st, _ = C.http("POST", f"{C.IDP_URL}/token", form={
    "client_id": "team-bot", "client_secret": C.agent_secret("team-bot"),
    "grant_type": "urn:ietf:params:oauth:grant-type:token-exchange",
    "subject_token": bob_tok, "audience": "tickets-api", "scope": "tickets:read"})
case("bot exchanges a token Bob gave another bot", st, 400)

# 6. The impersonation-style exchange (no act claim).
os.environ["OBO_IDP_NO_ACT"] = "1"
t_noact, _ = ex.token("tickets:read")
os.environ.pop("OBO_IDP_NO_ACT")
case("exchange without act · token names the bot?", "act" in C.decode(t_noact), False, "the API can't see the agent")
C.set_revoked({"team-bot"})
case("exchange without act · after revoke, token still works", C.http("GET", f"{C.API_URL}/tickets/ENG-101", token=t_noact)[0], 200,
     "the API can't tell which tokens came from the bot")
C.set_revoked(set())

for s in servers:
    s.shutdown()

w = max(len(r[0]) for r in rows)
for name, status, flag, note in rows:
    print(f"{name:<{w}}  {status!s:>3}  {flag:<10} {note}")

log = (C.STATE / "api.log").read_text().splitlines()
ex_lines = [l for l in log if "API" in l and "who=alice" in l and "via=agent:team-bot" in l]
need = ["exchange · Alice's bot reads HR-7", "exchange · bot comments for Alice",
        "revoked · bot reads ENG-101", "revoked · stolen exchanged token", "revoked · Alice reads ENG-101 herself"]
met = all(ok[n] for n in need) and len(ex_lines) > 0
print()
print(f"API log lines naming both Alice and the bot: {len(ex_lines)}")
print(f"PASS MARK: {'MET' if met else 'NOT MET'}  (exchange: never more than Alice, never more than the bot, "
      f"switch off the bot alone, both names in the log)")
print(f"unexpected results: {sum(1 for v in ok.values() if not v)} of {len(ok)}")
sys.exit(0 if met and all(ok.values()) else 1)
