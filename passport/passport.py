"""Give your agent a passport: its own signing key, and a public key directory.

  python passport.py init my-agent                   new key + key directory (origin http://127.0.0.1:8501)
  python passport.py init my-agent --origin https://you.example
  python passport.py serve my-agent                  serve the directory at the agent's origin (port 8501)
  python passport.py show my-agent                   keyid(s) and the directory
  python passport.py rotate my-agent                 add a new key; both keys stay published
  python passport.py retire my-agent                 publish only the newest key (old signatures stop working)
"""
import json, os, sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

import common as C


def agent_dir(name):
    return C.STATE / name


def meta(name) -> dict:
    p = agent_dir(name) / "agent.json"
    if not p.exists():
        sys.exit(f"no agent '{name}'. Run: python passport.py init {name}")
    return json.loads(p.read_text())


def save_meta(name, m):
    (agent_dir(name) / "agent.json").write_text(json.dumps(m, indent=1))


def publish(name):
    m = meta(name)
    keys = [C.load_key(agent_dir(name) / f) for f in m["published"]]
    out = C.STATE / "public" / name / ".well-known" / "http-message-signatures-directory"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(C.directory_json(keys))
    return out


def keyid(name, f):
    return C.thumbprint(C.public_jwk(C.load_key(agent_dir(name) / f).public_key()))


def init(name, origin="http://127.0.0.1:8501"):
    agent_dir(name).mkdir(parents=True, exist_ok=True)
    C.new_key(agent_dir(name) / "key-1.pem")
    save_meta(name, {"origin": origin.rstrip("/"), "active": "key-1.pem", "published": ["key-1.pem"]})
    publish(name)
    return keyid(name, "key-1.pem")


def rotate(name):
    m = meta(name)
    n = max(int(f.split("-")[1].split(".")[0]) for f in m["published"] + [m["active"]]) + 1
    f = f"key-{n}.pem"
    C.new_key(agent_dir(name) / f)
    m["active"] = f
    m["published"].append(f)
    save_meta(name, m)
    publish(name)
    return keyid(name, f)


def retire(name):
    m = meta(name)
    m["published"] = [m["active"]]
    save_meta(name, m)
    publish(name)


class DirHandler(SimpleHTTPRequestHandler):
    def log_message(self, fmt, *a):
        if os.environ.get("PP_QUIET") == "1":
            return
        print(f"directory  {self.command} {self.path} -> {a[1] if len(a) > 1 else ''}", flush=True)

    def guess_type(self, path):
        return C.DIR_TYPE if str(path).endswith("http-message-signatures-directory") else super().guess_type(path)


def serve(name, port=None, background=False):
    m = meta(name)
    port = port or urlparse(m["origin"]).port or 8501
    root = C.STATE / "public" / name
    srv = ThreadingHTTPServer(("127.0.0.1", port), partial(DirHandler, directory=str(root)))
    if background:
        import threading
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        return srv
    print(f"Key directory for {name}: {m['origin']}{C.DIR_PATH}\nCtrl+C to stop.\n", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")


def main(a):
    if not a or a[0] in ("-h", "--help"):
        return print(__doc__)
    cmd, name = a[0], (a[1] if len(a) > 1 else "my-agent")
    if cmd == "init":
        origin = a[a.index("--origin") + 1] if "--origin" in a else "http://127.0.0.1:8501"
        k = init(name, origin)
        print(f"{name} has a passport.\n  keyid   {k}\n  origin  {origin}\n  publish {origin.rstrip('/')}{C.DIR_PATH}")
        print(f"  file    {publish(name).relative_to(C.HERE) if C.STATE.is_relative_to(C.HERE) else publish(name)}")
    elif cmd == "serve":
        serve(name)
    elif cmd == "show":
        m = meta(name)
        print(f"origin  {m['origin']}\nactive  {m['active']}  keyid {keyid(name, m['active'])}")
        print((C.STATE / "public" / name / ".well-known" / "http-message-signatures-directory").read_text())
    elif cmd == "rotate":
        print(f"new active key, keyid {rotate(name)}. The directory now lists {len(meta(name)['published'])} keys.")
    elif cmd == "retire":
        retire(name)
        print(f"Only the newest key is published now. Requests signed with older keys will fail.")
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
