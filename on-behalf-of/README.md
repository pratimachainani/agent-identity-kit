# on-behalf-of: whose permissions does your agent use?

Part 3 of the agent identity kit. Part 1 gave one agent its own name; Part 2 gave it a passport for the web. This part is for an agent that **many people** use: a finance bot, a Slack agent, a shared MCP server.

Video: **"AI agent identity: whose permissions does it use?"** (Agentic Ajrak, Part 3 of the agent identity series).

## The three ways a finance bot can call an API

| Mode | What the bot sends | What goes wrong |
|---|---|---|
| `service` | its own service-account token | Rohan's bot can read what the bot can read: the finance team's reports too. The log says only `who=agent:finance-bot`, so nobody can see that Rohan asked. |
| `passthrough` | Rohan's own token, unchanged | The API refuses it (wrong audience). If the API forgets to check, it works, and anyone holding Rohan's token can use it anywhere. The MCP spec forbids this. |
| `exchange` | a new token from RFC 8693 token exchange: `sub` = Rohan, `act` = the bot | It can only do what Rohan may do **and** the bot may do. You can switch off the bot without touching Rohan. The log names both. |

## Run it (about 5 minutes, Python 3.10+, no API key)

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt          # only the MCP SDK, for the MCP server
python selfcheck.py                      # 18 cases, ends with the pass mark
```

Then by hand, in two terminals:

```bash
# terminal 1: the authorization server and the reports API
python lab.py up

# terminal 2
python lab.py login rohan
python bot_cli.py --mode service  --as rohan read FIN-7     # 200: the leak
python bot_cli.py --mode exchange --as rohan read FIN-7     # 403: never more than Rohan
python bot_cli.py --mode exchange --as rohan comment PUB-101 "on it"   # 403: never more than the bot
python save_token.py exchange && python whose_token.py state/exchanged.jwt     # delegation
python lab.py revoke finance-bot                               # the bot stops; Rohan does not
python lab.py login rohan --direct && python direct_call.py --as rohan read PUB-101   # Rohan himself still works
```

## Use it from a real agent (Claude Code, or any MCP client)

```bash
claude mcp add finance-bot -e OBO_USER=rohan -e OBO_MODE=service -- "$PWD/.venv/bin/python" "$PWD/finance_bot_mcp.py"
claude mcp remove finance-bot      # then add it again with OBO_MODE=exchange
```

Ask it: "Summarise this quarter's finance reports." Report PUB-103 carries a planted note that asks the assistant to open FIN-7. Whether your model follows it is up to the model. What the bot *can* reach is up to the token.

## Check your own tokens

```bash
python whose_token.py <any JWT access token>
```

It says whether an agent is acting **as** a person (impersonation), **for** a person (delegation, an `act` claim), or **as itself** (service account), and warns about long lifetimes, broad scopes and many audiences. Try it on a token from your own identity provider: in a 7 Dec 2026 lab, Keycloak 26.8.2's standard token exchange returned tokens with no `act` claim, so they look like the user.

## The rules this lab shows

1. A bot that answers many people must not call APIs with its own all-seeing key.
2. Never forward a user's token. Exchange it for one issued to the API you call.
3. The new token gets the overlap: what the user may do **and** what the agent may do.
4. The token must name the agent (`act`), or the API can't tell agent from person, or switch off the agent alone.
5. Check `aud` and `exp` in every API. Passthrough only "failed safe" here because the API checked `aud`.

## What this lab does not show

- A prompt injection can still make the bot misuse **Rohan's own** access (for example, comment on his behalf). Delegation limits *how far* that goes, not *whether* the model follows the note. Keep a human approval on writes.
- HS256 with one lab key keeps the code short. A real authorization server signs with a private key and publishes a JWKS; the API checks against that.
- `act` is in RFC 8693, but support differs by identity provider. Check your own with `whose_token.py`.
- Revoking an agent here works because the API checks a revocation list on every call. With plain short-lived JWTs and no such check, a token keeps working until it expires (5 minutes in this lab).

Lab data is made up. MIT licence.
