"""Sign-in decides what the hub shows: text an account may not read never reaches its page."""

import json
import threading
import urllib.request

import pytest

from brain import viewer
from brain.access import DRAFTS, Account, allowed_groups, load_accounts
from brain.models import Scope
from brain.server import App, serve

from .conftest import DEMO_DATA

OWNER = Account("owner", "Vault owner", "Payments", "Engineering", owner=True)
TEAMMATE = Account("tm", "Team Mate", "Payments", "Engineering")
SAME_DEPT = Account("dept", "Dee Partment", "Catalogue", "Engineering")
OTHER_DEPT = Account("other", "Otto Other", "Key Accounts", "Sales")
ACCOUNTS = [OWNER, TEAMMATE, SAME_DEPT, OTHER_DEPT]

P, T, D, O = (s.label for s in Scope)
MARK = {P: "zzprivate", T: "zzteam", D: "zzdepartment", O: "zzorganisation", DRAFTS: "zzdraft"}


@pytest.mark.parametrize("account, expected", [
    (OWNER, {P, T, D, O, DRAFTS}),
    (TEAMMATE, {T, D, O}),
    (SAME_DEPT, {D, O}),
    (OTHER_DEPT, {O}),
])
def test_audience_is_relative_to_the_owner(account, expected):
    assert allowed_groups(account, ACCOUNTS) == expected


def test_same_team_name_in_another_department_is_not_the_team():
    lookalike = Account("x", "X", "Payments", "Sales")
    assert allowed_groups(lookalike, [*ACCOUNTS, lookalike]) == {O}


def test_unclear_cases_see_nothing():
    stranger = Account("s", "Stranger", "Payments", "Engineering")
    assert allowed_groups(stranger, ACCOUNTS) == frozenset()  # not in the list
    assert allowed_groups(TEAMMATE, [TEAMMATE, SAME_DEPT]) == frozenset()  # no owner
    two_owners = [OWNER, Account("o2", "Second", "Sales", "Sales", owner=True), TEAMMATE]
    assert allowed_groups(TEAMMATE, two_owners) == frozenset()
    blank = Account("b", "Blank", "", "")
    assert allowed_groups(blank, [Account("o", "O", "", "", owner=True), blank]) == {O}


def test_demo_accounts_cover_every_level(tmp_path):
    accounts = load_accounts(DEMO_DATA, tmp_path)
    seen = {a.handle: allowed_groups(a, accounts) for a in accounts}
    assert seen["owner"] == {P, T, D, O, DRAFTS}
    assert sorted(len(v) for v in seen.values()) == [1, 2, 3, 5]


@pytest.fixture
def hub(brain):
    """One nugget per audience and one draft, each with a word found nowhere else."""
    home = brain.store.home
    for scope in Scope:
        (home / "wiki" / scope.folder / "n.md").write_text(
            f'---\nid: "{scope.folder}"\n---\n\n# {MARK[scope.label]} title\n\n{MARK[scope.label]} body\n', encoding="utf-8")
    (home / "drafts" / "d.md").write_text(f"# {MARK[DRAFTS]} title\n\n{MARK[DRAFTS]} body\n", encoding="utf-8")
    (home / "accounts.json").write_text(json.dumps([vars(a) for a in ACCOUNTS]), encoding="utf-8")
    return App(home, DEMO_DATA)


def _login(app, handle):
    status, headers, _ = app.respond("POST", "/login", body=f"handle={handle}")
    assert status == 303
    return headers.get("Set-Cookie", "").split(";")[0]


@pytest.mark.parametrize("account", ACCOUNTS, ids=lambda a: a.handle)
def test_page_holds_only_what_the_account_may_read(hub, account):
    _, _, html = hub.respond("GET", "/", _login(hub, account.handle))
    allowed = allowed_groups(account, ACCOUNTS)
    assert account.name in html
    for group, mark in MARK.items():
        assert (mark in html) == (group in allowed), group


def test_static_owner_snapshot_still_holds_everything(hub):
    html = viewer.render(hub.home)
    assert all(mark in html for mark in MARK.values())


def test_without_a_session_nothing_is_shown(hub):
    for cookie in ("", "brain_session=made-up", "brain_session"):
        _, _, html = hub.respond("GET", "/", cookie)
        assert "Sign in" in html
        assert not any(mark in html for mark in MARK.values())


def test_unknown_handle_gets_no_session(hub):
    status, headers, _ = hub.respond("POST", "/login", body="handle=nobody")
    assert status == 303 and "Set-Cookie" not in headers and not hub.sessions


def test_logout_ends_the_session(hub):
    cookie = _login(hub, "owner")
    hub.respond("POST", "/logout", cookie)
    _, _, html = hub.respond("GET", "/", cookie)
    assert MARK[P] not in html and "Sign in" in html


def test_account_removed_from_the_list_loses_access(hub):
    cookie = _login(hub, "tm")
    (hub.home / "accounts.json").write_text(json.dumps([vars(OWNER)]), encoding="utf-8")
    _, _, html = hub.respond("GET", "/", cookie)
    assert MARK[T] not in html and "Sign in" in html


def test_account_names_are_escaped(hub):
    evil = Account("evil", "<script>alert(1)</script>", "<b>t</b>", "Engineering")
    (hub.home / "accounts.json").write_text(json.dumps([vars(OWNER), vars(evil)]), encoding="utf-8")
    _, _, login = hub.respond("GET", "/")
    _, _, page = hub.respond("GET", "/", _login(hub, "evil"))
    for html in (login, page):
        assert "<script>alert(1)</script>" not in html and "<b>t</b>" not in html


def test_other_paths_and_methods_are_not_found(hub):
    cookie = _login(hub, "owner")
    for method, path in [("GET", "/wiki/private/n.md"), ("GET", "/login"), ("POST", "/"), ("GET", "/../audit.jsonl")]:
        status, _, html = hub.respond(method, path, cookie)
        assert status == 404 and MARK[P] not in html


def test_over_http_on_localhost_only(hub):
    httpd = serve(hub, 0)
    host, port = httpd.server_address
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        assert host == "127.0.0.1"
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor())
        assert "Sign in" in opener.open(f"http://127.0.0.1:{port}/").read().decode()
        page = opener.open(f"http://127.0.0.1:{port}/login", data=b"handle=dept")
        html = page.read().decode()
        assert page.headers["Cache-Control"] == "no-store"
        assert MARK[D] in html and MARK[T] not in html and MARK[P] not in html
    finally:
        httpd.shutdown()
        httpd.server_close()
