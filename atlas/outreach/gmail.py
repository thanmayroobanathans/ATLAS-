"""Gmail via the official REST API and OAuth 2.0 (authorisation-code flow). The user supplies their own Google Cloud OAuth client.
Scopes: gmail.compose (create drafts, send drafts) by default; gmail.readonly only if the user opts in to reply tracking.
Nothing here is called unless a route calls it after the guard allows it. Tests inject an httpx MockTransport; no real mail is sent in tests."""
from __future__ import annotations

import base64
import time
from email.message import EmailMessage
from urllib.parse import urlencode

import httpx

from ..security import decrypt, encrypt
from .util import utcnow

AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN = "https://oauth2.googleapis.com/token"
API = "https://gmail.googleapis.com/gmail/v1/users/me"
SCOPE_COMPOSE = "https://www.googleapis.com/auth/gmail.compose"
SCOPE_READ = "https://www.googleapis.com/auth/gmail.readonly"


class GmailError(RuntimeError):
    pass


def auth_url(client_id: str, redirect_uri: str, state: str, read_replies: bool) -> str:
    scopes = [SCOPE_COMPOSE] + ([SCOPE_READ] if read_replies else [])
    return AUTH + "?" + urlencode({"client_id": client_id, "redirect_uri": redirect_uri, "response_type": "code", "scope": " ".join(scopes),
                                   "access_type": "offline", "prompt": "consent", "state": state})


def mime_raw(sender: str, to: str, subject: str, body: str, thread_headers: dict | None = None) -> str:
    msg = EmailMessage()
    msg["To"], msg["Subject"] = to, subject
    if sender:
        msg["From"] = sender
    for k, v in (thread_headers or {}).items():
        msg[k] = v
    msg.set_content(body)
    return base64.urlsafe_b64encode(msg.as_bytes()).decode()


class Gmail:
    def __init__(self, cfg: dict, transport: httpx.BaseTransport | None = None):
        self.cfg, self._c = cfg, httpx.Client(transport=transport, timeout=20)
        self._tok, self._exp = "", 0.0

    def exchange_code(self, code: str, redirect_uri: str) -> dict:
        r = self._c.post(TOKEN, data={"code": code, "client_id": self.cfg["client_id"], "client_secret": decrypt(self.cfg["client_secret_enc"]) or "",
                                      "redirect_uri": redirect_uri, "grant_type": "authorization_code"})
        if r.status_code != 200:
            raise GmailError(f"Google refused the authorisation code (HTTP {r.status_code}).")
        j = r.json()
        if not j.get("refresh_token"):
            raise GmailError("Google returned no refresh token; revoke ATLAS's access in your Google account and connect again.")
        return {"refresh_token_enc": encrypt(j["refresh_token"]), "scopes": j.get("scope", "").split(), "connected_at": utcnow().isoformat()}

    def _access(self) -> str:
        if self._tok and time.time() < self._exp - 30:
            return self._tok
        rt = decrypt(self.cfg.get("refresh_token_enc", "")) or ""
        r = self._c.post(TOKEN, data={"client_id": self.cfg["client_id"], "client_secret": decrypt(self.cfg["client_secret_enc"]) or "",
                                      "refresh_token": rt, "grant_type": "refresh_token"})
        if r.status_code != 200:
            raise GmailError(f"Could not refresh Gmail access (HTTP {r.status_code}); reconnect Gmail.")
        j = r.json()
        self._tok, self._exp = j["access_token"], time.time() + int(j.get("expires_in", 3600))
        return self._tok

    def _req(self, method: str, path: str, **kw) -> dict:
        r = self._c.request(method, API + path, headers={"Authorization": f"Bearer {self._access()}"}, **kw)
        if r.status_code >= 400:
            raise GmailError(f"Gmail API {method} {path.split('?')[0]} failed (HTTP {r.status_code}).")
        return r.json() if r.content else {}

    def profile_email(self) -> str:
        return self._req("GET", "/profile").get("emailAddress", "")

    def create_draft(self, raw: str, thread_id: str = "") -> str:
        body = {"message": {"raw": raw, **({"threadId": thread_id} if thread_id else {})}}
        return self._req("POST", "/drafts", json=body)["id"]

    def send_draft(self, draft_id: str) -> dict:
        j = self._req("POST", "/drafts/send", json={"id": draft_id})
        return {"message_id": j.get("id", ""), "thread_id": j.get("threadId", "")}

    def thread_has_reply(self, thread_id: str, my_email: str) -> bool:
        j = self._req("GET", f"/threads/{thread_id}?format=metadata&metadataHeaders=From")
        for msg in j.get("messages", []):
            frm = next((h["value"] for h in msg.get("payload", {}).get("headers", []) if h["name"].lower() == "from"), "")
            if my_email and my_email.lower() not in frm.lower() and "SENT" not in msg.get("labelIds", []):
                return True
        return False
