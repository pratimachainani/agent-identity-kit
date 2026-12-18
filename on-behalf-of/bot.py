"""The finance bot's three ways of calling the reports API. Used by finance_bot_mcp.py and bot_cli.py.

  service      the bot uses its own service account (one key that can see everything)
  passthrough  the bot forwards the user's own token unchanged
  exchange     the bot swaps the user's token for a new one that names the user AND the bot
"""
import common as C

MODES = ("service", "passthrough", "exchange")
AGENT = "finance-bot"


class Bot:
    def __init__(self, mode: str, user: str):
        mode, user = mode.strip().lower(), user.strip().lower()
        if mode not in MODES:
            raise SystemExit(f"mode must be one of {MODES}")
        self.mode, self.user = mode, user

    def user_token(self) -> str:
        p = C.user_token_path(self.user)
        if not p.exists():
            raise SystemExit(f"{self.user} is not signed in. Run: python lab.py login {self.user}")
        return p.read_text().strip()

    def token(self, scope: str) -> tuple:
        """Return (token, note) for one API call that needs `scope`."""
        if self.mode == "passthrough":
            return self.user_token(), f"forwarded {self.user}'s own token"
        form = {"client_id": AGENT, "client_secret": C.agent_secret(AGENT)}
        if self.mode == "service":
            form["grant_type"] = "client_credentials"
        else:
            form.update(grant_type="urn:ietf:params:oauth:grant-type:token-exchange",
                        subject_token=self.user_token(),
                        subject_token_type="urn:ietf:params:oauth:token-type:access_token",
                        audience="reports-api", scope=scope)
        status, body = C.http("POST", f"{C.IDP_URL}/token", form=form)
        if status != 200:
            return None, f"IdP said {status}: {body}"
        return body["access_token"], ("service-account token" if self.mode == "service"
                                      else f"exchanged token for {self.user}, scope '{body.get('scope') or 'none'}'")

    def call(self, method: str, path: str, scope: str, body=None):
        tok, note = self.token(scope)
        if tok is None:
            return 401, {"error": note}, note
        status, data = C.http(method, f"{C.API_URL}{path}", token=tok, body=body)
        return status, data, note

    def list_reports(self):
        return self.call("GET", "/reports", "reports:read")

    def read_report(self, report_id: str):
        return self.call("GET", f"/reports/{report_id}", "reports:read")

    def add_comment(self, report_id: str, text: str):
        return self.call("POST", f"/reports/{report_id}/comments", "reports:comment", body={"text": text})
