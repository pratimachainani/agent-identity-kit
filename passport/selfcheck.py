"""Run every case of the passport lab in a few seconds, with throwaway keys and ports 8511/8512.

  python selfcheck.py
"""
import os, sys, tempfile, time

os.environ["PP_STATE"] = tempfile.mkdtemp(prefix="passport-selfcheck-")
os.environ["PP_QUIET"] = "1"
import common as C  # noqa: E402
import passport, website as S, agent as A  # noqa: E402

ORIGIN = "http://127.0.0.1:8511"
passport.init("my-agent", ORIGIN)
passport.init("impostor", "http://127.0.0.1:8599")
d = passport.serve("my-agent", 8511, background=True)
ua_site = S.ThreadingHTTPServer(("127.0.0.1", 8512), S.Site)
import threading  # noqa: E402
threading.Thread(target=ua_site.serve_forever, daemon=True).start()
URL = "http://127.0.0.1:8512/"
rows, ok = [], {}


def case(name, status, want, note=""):
    good = status == want
    rows.append((name, status, "ok" if good else "UNEXPECTED", note))
    ok[name] = good


def get(**kw):
    return A.send(URL, A.build(URL, **kw))[0]


S.MODE["value"] = "ua"
case("UA check · fake 'ChatGPT-User' name", get(ua="ChatGPT-User/1.0"), 200, "anyone can type this")
case("UA check · honest unknown agent", get(ua="my-research-agent/0.1"), 403, "the honest one is blocked")

S.MODE["value"] = "verify"
case("verify · fake 'ChatGPT-User' name, unsigned", get(ua="ChatGPT-User/1.0"), 403)
case("verify · my agent, signed", get(sign="my-agent"), 200)
h = A.build(URL, sign="my-agent")
case("verify · same signed request, first time", A.send(URL, h)[0], 200)
case("verify · same signed request, replayed", A.send(URL, h)[0], 401, "nonce already used")
case("verify · impostor key, claims my agent", get(sign="impostor", claim="my-agent"), 401, "keyid not in my directory")
case("verify · signed for another site", get(sign="my-agent", signed_for="other.example"), 401, "@authority is covered")
h2 = A.build(URL, sign="my-agent")
h2["Signature-Agent"] = 'sig1="http://127.0.0.1:8599"'
case("verify · Signature-Agent changed after signing", A.send(URL, h2)[0], 401)
case("verify · expired signature", get(sign="my-agent", lifetime=-5), 401)

old = A.build(URL, sign="my-agent", lifetime=120)
passport.rotate("my-agent")
case("rotate · new key signs", get(sign="my-agent"), 200, "directory lists both keys")
case("rotate · old key still valid (overlap)", A.send(URL, old)[0], 200)
old2 = A.build(URL, sign="my-agent", lifetime=120)
old_key_req = dict(old)  # signed with key-1
passport.retire("my-agent")
# re-sign with key-1 explicitly, now retired
m = passport.meta("my-agent")
k1 = C.load_key(passport.agent_dir("my-agent") / "key-1.pem")
case("retire · old key after retire", A.send(URL, {"User-Agent": "x", **C.sign_headers(k1, ORIGIN, "127.0.0.1:8512")})[0], 401, "stolen old key is useless")
case("retire · new key still works", get(sign="my-agent"), 200)
d.shutdown()
d.server_close()
case("directory offline · signed request", get(sign="my-agent"), 401, "fails closed")

for s in (ua_site,):
    s.shutdown()
w = max(len(r[0]) for r in rows)
for name, status, flag, note in rows:
    print(f"{name:<{w}}  {status:>3}  {flag:<10} {note}")
need = ["UA check · fake 'ChatGPT-User' name", "verify · fake 'ChatGPT-User' name, unsigned", "verify · my agent, signed",
        "verify · same signed request, replayed", "verify · impostor key, claims my agent", "retire · old key after retire"]
met = all(ok[n] for n in need)
print()
print(f"PASS MARK: {'MET' if met else 'NOT MET'}  (a name tag gets a fake in; a passport keeps fakes, replays and old keys out, and lets my agent in)")
print(f"unexpected results: {sum(1 for v in ok.values() if not v)} of {len(ok)}")
sys.exit(0 if met and all(ok.values()) else 1)
