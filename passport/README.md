# passport: give your agent a passport (Web Bot Auth)

Part of the agent identity kit. Part 1 gave your agent its own identity **inside** your systems. This folder gives it an identity **on the open web**: a website can check that a request really comes from your agent, not from anything that types its name.

Video: **"AI agent identity: give your agent a passport"** (Agentic Ajrak).

## Name tag vs passport

| | Name tag (User-Agent) | Passport (Web Bot Auth) |
|---|---|---|
| What the agent sends | `User-Agent: ChatGPT-User/1.0` | `Signature-Agent`, `Signature-Input`, `Signature` headers (HTTP Message Signatures, RFC 9421) |
| Can anyone copy it? | Yes, in one line | No: it needs the agent's private key |
| How a site checks it | It reads the text | It fetches the agent's public key directory and checks the signature |
| Replay, wrong site, old key | Not detected | Refused: nonce, `@authority` and key directory |

This follows **draft-ietf-webbotauth-httpsig-protocol-01** (IETF Web Bot Auth working group, 29 Oct 2026): dictionary-form `Signature-Agent`, coverage of `@authority` and the `signature-agent` member, `keyid` = JWK SHA-256 thumbprint, `tag="web-bot-auth"`, key directory at `/.well-known/http-message-signatures-directory`.

## Run it (Python 3.10+, under 5 minutes)

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt      # only `cryptography`, for Ed25519
python selfcheck.py                  # 15 cases, ends with the pass mark
```

By hand, in three terminals:

```bash
python passport.py init my-agent                  # a key and a key directory for your agent
python passport.py serve my-agent                 # terminal 1: your agent's "domain" (port 8501)
python website.py up --mode ua                    # terminal 2: a site that trusts names
python agent.py get http://127.0.0.1:8502/ --ua "ChatGPT-User/1.0"   # a fake gets in
# Ctrl+C terminal 2, then:
python website.py up --mode verify                # the site checks signatures
python agent.py get http://127.0.0.1:8502/ --ua "ChatGPT-User/1.0"   # 403
python agent.py get http://127.0.0.1:8502/ --sign my-agent --show    # 200, verified
```

Then the attacks: `--save` + `replay` (replay), `--sign impostor --claim my-agent` (stolen name, wrong key), `--signed-for shop.example` (a signature made for another site), and `passport.py rotate` / `retire` (key rotation).

## Use it for your real agent

1. `python passport.py init my-agent --origin https://your-domain.example`
2. Publish `state/public/my-agent/.well-known/http-message-signatures-directory` at that exact path on your domain, over HTTPS, with content type `application/http-message-signatures-directory+json`.
3. In your agent's HTTP client, add the three headers from `common.sign_headers()` to every request. Keep signatures short-lived (this kit: 60 s; the draft recommends at most 24 h).
4. Keep the private key out of the agent's reach (Part 1: a vault, not a file the model can read).
5. Big sites check signatures through their CDN or bot manager. Some ask operators to register first.

## What a passport does not prove

- It proves **which operator** sent the request. It does not prove the agent behaves well, or that a person approved the action.
- A site still decides its own policy. A valid signature can still get a "no".
- If your private key leaks, anyone can be your agent until you retire that key. Rotate, then retire.
- Lab shortcuts: plain `http` key directories are allowed only on 127.0.0.1; the directory response is not signed (the draft recommends it for redistributed keys); nonces are kept in memory.

MIT licence.
