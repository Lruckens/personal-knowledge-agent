"""The non-interactive commands an assistant session uses keep every guardrail of the guided flow."""

import json

import pytest

from brain.cli import main
from brain.models import Scope
from brain.service import Brain

from .conftest import EXAMPLES, shared_files


def run(brain, capsys, *argv):
    code = main(["--home", str(brain.store.home), *argv])
    return code, json.loads(capsys.readouterr().out)


def propose(brain, capsys, tmp_path, note_text, nuggets):
    note = tmp_path / "My Note.md"
    note.write_text(note_text, encoding="utf-8")
    proposals = tmp_path / "proposals.json"
    proposals.write_text(json.dumps({"nuggets": nuggets}), encoding="utf-8")
    return run(brain, capsys, "propose", "--file", str(note), "--proposals", str(proposals))


def nugget(**over):
    base = {"title": "Run index migrations outside the release window",
            "body": "Use CREATE INDEX CONCURRENTLY and schedule index migrations outside the release window.",
            "tags": ["database"], "suggested_scope": "department", "confidence": 0.9, "rationale": "Generic practice."}
    return {**base, **over}


NOTE = "Retro: index migrations locked the orders table. We now run them outside the release window."


def test_propose_saves_private_drafts_and_shares_nothing(brain, capsys, tmp_path):
    code, out = propose(brain, capsys, tmp_path, NOTE, [nugget()])
    assert code == 0
    (n,) = out["nuggets"]
    assert n["status"] == "draft" and n["extractor"] == "claude" and n["suggested"] == "DEPARTMENT"
    assert out["input_id"].startswith("vault-my-note-")
    assert shared_files(brain) == []
    assert brain.store.draft_ids() == [n["id"]]


def test_decide_without_confirm_is_refused(brain, capsys, tmp_path):
    _, out = propose(brain, capsys, tmp_path, NOTE, [nugget()])
    nid = out["nuggets"][0]["id"]
    code, res = run(brain, capsys, "decide", nid, "--action", "approve", "--scope", "department")
    assert code == 1 and "confirmation" in res["refused"]
    assert shared_files(brain) == []
    assert brain.store.draft_ids() == [nid]  # still a private draft


def test_decide_in_a_later_process_publishes_once(brain, capsys, tmp_path):
    _, out = propose(brain, capsys, tmp_path, NOTE, [nugget()])
    nid = out["nuggets"][0]["id"]
    code, res = run(brain, capsys, "decide", nid, "--action", "approve", "--scope", "project team", "--confirm")
    assert code == 0 and res["scope"] == "PROJECT TEAM"
    assert [p.stem for p in shared_files(brain)] == [nid]
    assert (brain.store.home / "viewer.html").exists()
    code, res = run(brain, capsys, "decide", nid, "--action", "approve", "--scope", "organisation", "--confirm", "--reason", "x")
    assert code == 2 and "error" in res  # decisions are final: the draft is gone


def test_wider_than_suggested_needs_a_reason(brain, capsys, tmp_path):
    _, out = propose(brain, capsys, tmp_path, NOTE, [nugget(suggested_scope="project team")])
    nid = out["nuggets"][0]["id"]
    code, res = run(brain, capsys, "decide", nid, "--action", "approve", "--scope", "organisation", "--confirm")
    assert code == 1 and "reason" in res["refused"]
    assert shared_files(brain) == []


def test_assistant_cannot_talk_its_way_past_the_policy(brain, capsys, tmp_path):
    """An over-confident suggestion for a note with an injection attempt is still clamped to private."""
    text = Brain(tmp_path / "x", EXAMPLES).examples()["ex5-injection"]["text"]
    _, out = propose(brain, capsys, tmp_path, text, [nugget(suggested_scope="organisation", confidence=1.0)])
    n = out["nuggets"][0]
    assert n["suggested"] == "PRIVATE"
    assert "injection" in {r["category"] for r in n["risks"]}


def test_secret_stays_blocked_after_reload_and_never_reaches_disk(brain, capsys, tmp_path):
    text = Brain(tmp_path / "x", EXAMPLES).examples()["ex3-secret"]["text"]
    from brain.detectors import find_secrets
    secret = next(m.group(0) for _, m in find_secrets(text))
    _, out = propose(brain, capsys, tmp_path, text, [nugget(body=text[:1000])])
    n = out["nuggets"][0]
    assert n["ceiling"] == "PRIVATE" and secret not in json.dumps(out)
    on_disk = " ".join(p.read_text() for p in brain.store.home.rglob("*") if p.is_file())
    assert secret not in on_disk
    # a later command reloads the draft from disk, where the secret is masked: it must stay blocked
    code, res = run(brain, capsys, "decide", n["id"], "--action", "approve", "--scope", "project team", "--confirm")
    assert code == 1 and "ceiling" in res["refused"]
    assert shared_files(brain) == []


def test_edit_rechecks_and_reject_discards(brain, capsys, tmp_path):
    _, out = propose(brain, capsys, tmp_path, NOTE, [nugget()])
    nid = out["nuggets"][0]["id"]
    code, res = run(brain, capsys, "edit", nid, "--body", "Mail jonas.dekker@example.com for the runbook.")
    assert code == 0 and res["edited"] is True
    assert "contact" in {r["category"] for r in res["risks"]}
    assert "jonas.dekker@example.com" not in res["shared_preview"]["PROJECT TEAM"]["text"]
    code, res = run(brain, capsys, "decide", nid, "--action", "reject")
    assert code == 0 and res["status"] == "rejected"
    assert brain.store.draft_ids() == [] and shared_files(brain) == []


@pytest.mark.parametrize("bad", [[], [{"title": "", "body": "x"}], [nugget()] * 6, "nope"])
def test_unusable_proposals_fail_safe(brain, capsys, tmp_path, bad):
    code, out = propose(brain, capsys, tmp_path, NOTE, bad)
    assert code == 2 and out["nuggets"] == []
    assert brain.store.draft_ids() == [] and shared_files(brain) == []


@pytest.mark.parametrize("bad_id", ["../../etc/passwd", "nope", "a/b"])
def test_nugget_id_is_never_a_path(brain, capsys, bad_id):
    code, res = run(brain, capsys, "show", bad_id)
    assert code == 2 and "error" in res


def test_own_people_directory_is_used_for_scrubbing(tmp_path, capsys):
    home = tmp_path / "data"
    home.mkdir()
    (home / "people.json").write_text(json.dumps([{"name": "Sanne Visser", "role": "data lead", "handle": "svisser"}]))
    brain = Brain(home, EXAMPLES)
    _, out = propose(brain, capsys, tmp_path, NOTE, [nugget(body="Sanne Visser moved index migrations outside the release window.")])
    preview = out["nuggets"][0]["shared_preview"]
    assert "Sanne Visser" in preview["PROJECT TEAM"]["text"]
    assert "Sanne Visser" not in preview["DEPARTMENT"]["text"] and "data lead" in preview["DEPARTMENT"]["text"]
