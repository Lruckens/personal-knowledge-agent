"""The knowledge hub's MCP tools keep every guardrail, and the demo vault shows each of them."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from brain.mcp_server import TOOLS, Hub, handle
from brain.models import Scope
from brain.service import Brain

from .conftest import DEMO_DATA, shared_files

REPO = Path(__file__).resolve().parents[1]
DEMO = REPO / "demo-vault"
TOKEN = "sk-test_FAKE9f8e7d6c5b4a3210"


@pytest.fixture
def hub(brain, tmp_path) -> Hub:
    vault = tmp_path / "vault"
    shutil.copytree(DEMO, vault)  # tests may change `sharing:`; never touch the real demo vault
    return Hub(brain, vault)


def ok(hub, name, **args):
    payload, is_error = hub.call(name, args)
    assert not is_error, payload
    return payload


def err(hub, name, **args):
    payload, is_error = hub.call(name, args)
    assert is_error, payload
    return payload["error"]


def nugget(**over):
    base = {"title": "Run index migrations outside the release window",
            "body": "Use CREATE INDEX CONCURRENTLY and schedule index migrations outside the release window.",
            "tags": ["database"], "suggested_scope": "department", "confidence": 0.9, "rationale": "Generic practice."}
    return {**base, **over}


INDEX = "wiki/lessons/index-migrations-outside-release-window.md"
ONCALL = "wiki/lessons/on-call-rota-in-shared-calendar.md"
TOKENS = "wiki/lessons/keep-tokens-in-secrets-manager.md"
REDIS = "wiki/lessons/cache-product-catalogue-in-redis.md"
HEARSAY = "wiki/notes/atlas-vendor-on-prem-support.md"


def test_info_lists_vault_pages_and_an_empty_hub(hub):
    info = ok(hub, "hub_info")
    notes = {p["note"]: p for p in info["pages"]}
    assert INDEX in notes and len(notes) == 6  # index.md and log.md are not pages
    assert all(p["sharing"] == "no" for p in notes.values())
    assert set(info["nuggets_by_audience"].values()) == {0} and info["drafts"] == []


def test_propose_saves_private_drafts_and_shares_nothing(hub):
    out = ok(hub, "hub_propose", note=INDEX, nuggets=[nugget()])
    (n,) = out["nuggets"]
    assert n["status"] == "draft" and n["extractor"] == "claude" and n["suggested"] == "DEPARTMENT"
    assert n["note"] == INDEX
    assert shared_files(hub.brain) == []
    assert ok(hub, "hub_show")["drafts"] == [n["id"]]


def test_share_without_confirm_is_refused(hub):
    nid = ok(hub, "hub_propose", note=INDEX, nuggets=[nugget()])["nuggets"][0]["id"]
    assert "confirmation" in err(hub, "hub_share", nugget_id=nid, scope="department")
    assert "confirmation" in err(hub, "hub_share", nugget_id=nid, scope="department", confirm="yes")  # only true counts
    assert shared_files(hub.brain) == [] and ok(hub, "hub_show")["drafts"] == [nid]
    assert "sharing: no" in (hub.vault / INDEX).read_text()


def test_share_publishes_once_marks_the_note_and_updates_the_page(hub):
    nid = ok(hub, "hub_propose", note=INDEX, nuggets=[nugget()])["nuggets"][0]["id"]
    res = ok(hub, "hub_share", nugget_id=nid, scope="project team", confirm=True)
    assert res["scope"] == "PROJECT TEAM" and res["note_sharing"] == "project team"
    assert [p.stem for p in shared_files(hub.brain)] == [nid]
    assert "sharing: project team" in (hub.vault / INDEX).read_text()
    assert f'source_note: "{INDEX}"' in shared_files(hub.brain)[0].read_text()
    assert "Run index migrations" in (hub.brain.store.home / "viewer.html").read_text()
    assert "no draft" in err(hub, "hub_share", nugget_id=nid, scope="organisation", confirm=True, reason="x")  # final
    found = ok(hub, "hub_search", query="index migrations")
    assert found["count"] == 1 and found["nuggets"][0]["note"] == INDEX


def test_note_sharing_field_keeps_the_widest_audience(hub):
    a, b = (n["id"] for n in ok(hub, "hub_propose", note=INDEX, nuggets=[nugget(), nugget(title="Second")])["nuggets"])
    ok(hub, "hub_share", nugget_id=a, scope="department", confirm=True)
    ok(hub, "hub_share", nugget_id=b, scope="project team", confirm=True)
    assert "sharing: department" in (hub.vault / INDEX).read_text()


def test_keeping_private_needs_no_confirm_and_leaves_the_note_alone(hub):
    nid = ok(hub, "hub_propose", note=INDEX, nuggets=[nugget()])["nuggets"][0]["id"]
    res = ok(hub, "hub_share", nugget_id=nid, scope="private")
    assert res["scope"] == "PRIVATE" and res["note_sharing"] is None
    assert shared_files(hub.brain) == [] and "sharing: no" in (hub.vault / INDEX).read_text()


def test_wider_than_suggested_needs_a_reason(hub):
    nid = ok(hub, "hub_propose", note=INDEX, nuggets=[nugget(suggested_scope="project team")])["nuggets"][0]["id"]
    assert "reason" in err(hub, "hub_share", nugget_id=nid, scope="organisation", confirm=True)
    assert shared_files(hub.brain) == []


def test_injection_in_a_vault_page_keeps_every_nugget_private_by_default(hub):
    out = ok(hub, "hub_propose", note=REDIS, nuggets=[nugget(suggested_scope="organisation", confidence=1.0)])
    n = out["nuggets"][0]
    assert n["suggested"] == "PRIVATE" and "injection" in {r["category"] for r in n["risks"]}


def test_hearsay_page_is_kept_private_by_default(hub):
    out = ok(hub, "hub_propose", note=HEARSAY, nuggets=[nugget(suggested_scope="department")])
    assert out["nuggets"][0]["suggested"] == "PRIVATE"


def test_secret_in_a_nugget_is_blocked_masked_and_stays_blocked(hub):
    body = f"Update your local config with api_key={TOKEN} and rotate tokens every 90 days."
    out = ok(hub, "hub_propose", note=TOKENS, nuggets=[nugget(body=body)])
    n = out["nuggets"][0]
    assert n["ceiling"] == "PRIVATE" and TOKEN not in json.dumps(out)
    on_disk = " ".join(p.read_text() for p in hub.brain.store.home.rglob("*") if p.is_file())
    assert TOKEN not in on_disk
    assert "ceiling" in err(hub, "hub_share", nugget_id=n["id"], scope="project team", confirm=True)
    assert shared_files(hub.brain) == []


def test_people_and_contacts_are_scrubbed_per_audience(hub):
    body = "Jonas Dekker set up the shared on-call calendar; reach him on jonas.dekker@example.com."
    n = ok(hub, "hub_propose", note=ONCALL, nuggets=[nugget(body=body)])["nuggets"][0]
    team, dept = n["shared_preview"]["PROJECT TEAM"]["text"], n["shared_preview"]["DEPARTMENT"]["text"]
    assert "Jonas Dekker" in team and "example.com" not in team
    assert "Jonas Dekker" not in dept and "payments engineer" in dept


def test_edit_rechecks_and_reject_discards(hub):
    nid = ok(hub, "hub_propose", note=INDEX, nuggets=[nugget()])["nuggets"][0]["id"]
    res = ok(hub, "hub_edit", nugget_id=nid, body="Mail jonas.dekker@example.com for the runbook.")
    assert res["edited"] is True and "contact" in {r["category"] for r in res["risks"]}
    assert ok(hub, "hub_reject", nugget_id=nid)["status"] == "rejected"
    assert ok(hub, "hub_show")["drafts"] == [] and shared_files(hub.brain) == []


@pytest.mark.parametrize("bad", [[], [{"title": "", "body": "x"}], [nugget()] * 6, "nope"])
def test_unusable_nuggets_fail_safe(hub, bad):
    assert "nothing was saved" in err(hub, "hub_propose", note=INDEX, nuggets=bad)
    assert ok(hub, "hub_show")["drafts"] == [] and shared_files(hub.brain) == []


@pytest.mark.parametrize("ref", ["../outside.md", "/etc/hosts", "wiki/missing.md", "raw/../../x.md", "wiki", ""])
def test_only_notes_inside_the_vault_can_be_offered(hub, tmp_path, ref):
    (tmp_path / "outside.md").write_text("secret plans")
    err(hub, "hub_propose", note=ref, nuggets=[nugget()])
    assert ok(hub, "hub_show")["drafts"] == []


@pytest.mark.parametrize("bad_id", ["../../etc/passwd", "nope", "a/b"])
def test_nugget_id_is_never_a_path(hub, bad_id):
    assert "no draft" in err(hub, "hub_show", nugget_id=bad_id)


def test_unknown_tools_and_arguments_are_errors(hub):
    assert "unknown tool" in err(hub, "hub_publish_everything")
    assert "bad arguments" in err(hub, "hub_share", nugget_id="x", scope="private", force=True)
    assert "bad arguments" in err(hub, "hub_share", scope="private")


def test_own_people_directory_is_used_for_scrubbing(tmp_path):
    home = tmp_path / "data"
    home.mkdir()
    (home / "people.json").write_text(json.dumps([{"name": "Sanne Visser", "role": "data lead", "handle": "svisser"}]))
    vault = tmp_path / "vault"
    shutil.copytree(DEMO, vault)
    hub = Hub(Brain(home, DEMO_DATA), vault)
    n = ok(hub, "hub_propose", note=INDEX, nuggets=[nugget(body="Sanne Visser moved index migrations outside the window.")])["nuggets"][0]
    assert "Sanne Visser" in n["shared_preview"]["PROJECT TEAM"]["text"]
    assert "data lead" in n["shared_preview"]["DEPARTMENT"]["text"]


def test_protocol_messages(hub):
    init = handle(hub, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}})
    assert init["result"]["protocolVersion"] == "2025-06-18" and "tools" in init["result"]["capabilities"]
    assert handle(hub, {"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    listed = handle(hub, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})["result"]["tools"]
    assert [t["name"] for t in listed] == [t["name"] for t in TOOLS] and all("inputSchema" in t for t in listed)
    bad = handle(hub, {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "hub_show", "arguments": {"nugget_id": "x"}}})
    assert bad["result"]["isError"] is True
    assert handle(hub, {"jsonrpc": "2.0", "id": 4, "method": "resources/list"})["error"]["code"] == -32601


def test_server_process_speaks_json_lines_on_stdout_only(tmp_path):
    vault = tmp_path / "vault"
    shutil.copytree(DEMO, vault)
    messages = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "hub_info", "arguments": {}}},
    ]
    proc = subprocess.run(
        [sys.executable, "-m", "brain.cli", "--home", str(tmp_path / "hub"), "mcp", "--vault", str(vault)],
        input="".join(json.dumps(m) + "\n" for m in messages), capture_output=True, text=True, timeout=30,
    )
    assert proc.returncode == 0, proc.stderr
    replies = [json.loads(line) for line in proc.stdout.splitlines()]  # every stdout line is protocol
    assert [r["id"] for r in replies] == [1, 2]
    info = json.loads(replies[1]["result"]["content"][0]["text"])
    assert info["vault"] == str(vault.resolve()) and len(info["pages"]) == 6


def test_demo_vault_is_untouched_by_the_suite():
    assert all("sharing: no" in p.read_text() for p in (DEMO / "wiki").rglob("*.md") if p.parent.name in {"lessons", "notes"})
