"""The hub as a small local website with sign-in, to test who can read what. Standard library only.

  GET  /        the hub as the signed-in account may read it, or the sign-in page
  POST /login   handle=<account>  starts a session
  POST /logout  ends it

The page is rendered for the account on every request, on the server; text the account may
not read is never sent. This is a test harness for the audience rules, not authentication:
the demo accounts have no passwords and the server listens on this machine only. It is
read-only like the viewer: nothing here can share, edit or decide anything.
"""

from __future__ import annotations

import secrets
from html import escape
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

from . import viewer
from .access import DRAFTS, Account, allowed_groups, load_accounts
from .models import Scope

COOKIE = "brain_session"
MAX_BODY = 2048


class App:
    """Routing and sessions, separate from the socket so the tests can call it directly."""

    def __init__(self, home: Path, examples_dir: Path):
        self.home = home
        self.examples_dir = examples_dir
        self.sessions: dict[str, str] = {}  # token -> handle, in memory only

    def accounts(self) -> list[Account]:
        return load_accounts(self.examples_dir, self.home)  # re-read, so an edit shows on reload

    def account_for(self, cookie_header: str) -> Account | None:
        try:
            morsel = SimpleCookie(cookie_header).get(COOKIE)
        except Exception:  # a malformed cookie is simply no session
            return None
        handle = self.sessions.get(morsel.value) if morsel else None
        return next((a for a in self.accounts() if a.handle == handle), None)

    def respond(self, method: str, path: str, cookie_header: str = "", body: str = "") -> tuple[int, dict, str]:
        """(status, headers, html) for one request."""
        path = path.split("?", 1)[0]
        if method == "GET" and path == "/":
            account = self.account_for(cookie_header)
            if account is None:
                return 200, {}, self.login_page()
            return 200, {}, viewer.render(self.home, account, allowed_groups(account, self.accounts()))
        if method == "POST" and path == "/login":
            handle = parse_qs(body).get("handle", [""])[0]
            if not any(a.handle == handle for a in self.accounts()):
                return 303, {"Location": "/"}, ""
            token = secrets.token_urlsafe(32)
            self.sessions[token] = handle
            return 303, {"Location": "/", "Set-Cookie": f"{COOKIE}={token}; HttpOnly; SameSite=Strict; Path=/"}, ""
        if method == "POST" and path == "/logout":
            try:
                morsel = SimpleCookie(cookie_header).get(COOKIE)
            except Exception:
                morsel = None
            if morsel:
                self.sessions.pop(morsel.value, None)
            return 303, {"Location": "/", "Set-Cookie": f"{COOKIE}=; Max-Age=0; HttpOnly; SameSite=Strict; Path=/"}, ""
        return 404, {}, "<!doctype html><title>Not found</title><p>Not found.</p>"

    def login_page(self) -> str:
        accounts = self.accounts()
        order = [*(s.label for s in Scope), DRAFTS]
        buttons = ""
        for a in accounts:
            allowed = allowed_groups(a, accounts)
            sees = ", ".join(g.title() for g in order if g in allowed) or "nothing"
            role = " (vault owner)" if a.owner else ""
            buttons += (
                f'<button class="account" name="handle" value="{escape(a.handle)}">'
                f"<strong>{escape(a.name)}{role}</strong>"
                f"<span>Team {escape(a.team)} · department {escape(a.department)}</span>"
                f"<span>Can read: {escape(sees)}</span></button>"
            )
        if not accounts:
            buttons = '<p class="empty">No accounts found. Add examples/accounts.json or accounts.json in the hub folder.</p>'
        return (
            f"{viewer.HEAD}<body><main><h1>Knowledge hub</h1>"
            '<p class="lede">Sign in to see the hub as that person would. These are demo accounts without '
            "passwords: this tests who can read which audience, it is not real authentication.</p>"
            f'<form method="post" action="/login">{buttons}</form></main></body></html>'
        )


def serve(app: App, port: int) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def _send(self, method: str) -> None:
            length = min(int(self.headers.get("Content-Length") or 0), MAX_BODY)
            body = self.rfile.read(length).decode("utf-8", "replace") if length else ""
            status, headers, html = app.respond(method, self.path, self.headers.get("Cookie", ""), body)
            data = html.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")  # a page for one account must not be reused for another
            for key, value in headers.items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:  # noqa: N802
            self._send("GET")

        def do_POST(self) -> None:  # noqa: N802
            self._send("POST")

        def log_message(self, fmt: str, *args) -> None:  # keep the terminal quiet
            pass

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)  # this machine only
