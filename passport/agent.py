"""Your agent (or an impostor) visiting a site.

  python agent.py get http://127.0.0.1:8502/ --ua "ChatGPT-User/1.0"          unsigned, any name it likes
  python agent.py get http://127.0.0.1:8502/ --sign my-agent                  signed with my-agent's passport
  python agent.py get http://127.0.0.1:8502/ --sign my-agent --save last.json keep the exact headers
  python agent.py replay last.json                                            send the same signed headers again
  python agent.py get http://127.0.0.1:8502/ --sign my-agent --save old.json --lifetime 600 --no-send   sign now, send later
  python agent.py get http://127.0.0.1:8502/ --sign impostor --claim my-agent sign with the impostor's key, claim to be my-agent
  python agent.py get http://127.0.0.1:8502/ --sign my-agent --signed-for other.example   a signature made for another site
"""
import argparse, json, sys, urllib.error, urllib.request
from urllib.parse import urlparse

import common as C
import passport


def send(url, headers):
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.read().decode().strip()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode().strip()


def build(url, ua=None, sign=None, claim=None, signed_for=None, lifetime=None):
    h = {"User-Agent": ua or "my-research-agent/0.1"}
    if sign:
        m = passport.meta(sign)
        key = C.load_key(passport.agent_dir(sign) / m["active"])
        agent_url = passport.meta(claim)["origin"] if claim else m["origin"]
        h.update(C.sign_headers(key, agent_url, signed_for or urlparse(url).netloc, lifetime))
    return h


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "replay":
        saved = json.loads(open(sys.argv[2]).read())
        s, body = send(saved["url"], saved["headers"])
        return print(f"HTTP {s}  {body}")
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("cmd", choices=["get"])
    p.add_argument("url")
    p.add_argument("--ua")
    p.add_argument("--sign", help="agent name whose key signs the request")
    p.add_argument("--claim", help="agent name to claim in Signature-Agent (impostor test)")
    p.add_argument("--signed-for", help="authority to sign for, instead of the URL's host")
    p.add_argument("--lifetime", type=int, help="seconds until the signature expires")
    p.add_argument("--save")
    p.add_argument("--show", action="store_true", help="print the headers sent")
    p.add_argument("--no-send", action="store_true", help="only save the signed request (use with --save)")
    a = p.parse_args()
    h = build(a.url, a.ua, a.sign, a.claim, a.signed_for, a.lifetime)
    if a.show:
        for k, v in h.items():
            print(f"{k}: {v}")
        print()
    if a.save:
        open(a.save, "w").write(json.dumps({"url": a.url, "headers": h}, indent=1))
    if a.no_send:
        return print(f"saved to {a.save}, not sent")
    s, body = send(a.url, h)
    print(f"HTTP {s}  {body}")


if __name__ == "__main__":
    main()
