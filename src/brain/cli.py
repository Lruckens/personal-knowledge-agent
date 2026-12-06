"""Guided command-line interface. Standard library only.

  brain examples                 list the synthetic example notes
  brain review [--example ID | --file PATH]   capture -> nuggets -> warnings -> decide
  brain status                   what is private / shared / still draft
  brain audit [--tail N]         show the audit trail
  brain view [--no-open]         read-only HTML page of the nuggets, by audience
"""

from __future__ import annotations

import argparse
import os
import sys
import textwrap
import webbrowser
from pathlib import Path

from . import viewer
from .models import Nugget, Scope, Severity, Status
from .policy import PolicyError
from .scrub import mask_secrets, scrub
from .service import Brain

REPO = Path(__file__).resolve().parents[2]
ICON = {Severity.BLOCK: "BLOCK  ", Severity.CAUTION: "CAUTION", Severity.SCRUB: "SCRUB  ", Severity.WARN: "WARN   "}
LINE = "─" * 72


def wrap(text: str, indent: str = "  ") -> str:
    return "\n".join(textwrap.fill(p, 72, initial_indent=indent, subsequent_indent=indent) for p in text.splitlines() if p.strip())


def ask(prompt: str, default: str = "") -> str:
    try:
        answer = input(prompt).strip()
    except EOFError:  # no input -> the safe default
        answer = ""
    return answer or default


def section(title: str) -> None:
    print(f"\n{LINE}\n{title}\n{LINE}")


# --- review flow -----------------------------------------------------------------------
def read_note(brain: Brain, args: argparse.Namespace) -> tuple[str, str | None]:
    examples = brain.examples()
    if args.example:
        return examples[args.example]["text"], args.example
    if args.file:
        return Path(args.file).read_text(encoding="utf-8"), None
    print("Pick an example or write your own note:\n")
    ids = list(examples)
    for i, eid in enumerate(ids, 1):
        print(f"  {i}. {examples[eid]['label']}  [{eid}]")
    print("  n. Write a new note")
    choice = ask("\nChoice: ", "1")
    if choice.lower() == "n":
        print("Type your note. End with a line containing only '.'")
        lines = []
        while (line := ask("")) != ".":
            lines.append(line)
            if not line and len(lines) > 50:
                break
        return "\n".join(lines), None
    eid = ids[int(choice) - 1]
    return examples[eid]["text"], eid


def show_nugget(n: Nugget, idx: int, total: int) -> None:
    p = n.proposal
    section(f"NUGGET {idx}/{total}   id={n.id}   status={n.status.value.upper()} (private until you decide)")
    print(f"AI SUGGESTION  (extractor={p.source}, confidence={p.confidence:.2f}, it suggested {p.suggested_scope.label})")
    print(f"  Title: {p.title}")
    print(wrap(mask_secrets(p.body)[0]))
    if n.edited:
        print("\nYOUR EDIT")
        print(f"  Title: {n.title}")
        print(wrap(mask_secrets(n.body)[0]))
    print(f"  Tags:  {', '.join(n.tags)}")

    print("\nRISK CHECK")
    if not n.risks:
        print("  none found (rules only catch what they describe; still read it)")
    for r in n.risks:
        print(f"  [{ICON[r.severity]}] {r.category}: {r.why}")
        if r.category in {"secret", "contact"}:
            print(f"             evidence: {r.evidence}")

    print("\nPOLICY")
    print(f"  Hard ceiling: {n.ceiling.label}    Suggested scope: {n.suggested.label}")
    for reason in n.reasons:
        print(f"  - {reason}")


def choose_scope(n: Nugget) -> Scope | None:
    print("\nWho needs to know?")
    for s in Scope:
        tags = []
        if s == n.suggested:
            tags.append("suggested")
        if s > n.ceiling:
            tags.append("BLOCKED")
        elif s > n.suggested:
            tags.append("wider than suggested: needs a reason")
        print(f"  {s.value}. {s.label:<13} {'(' + ', '.join(tags) + ')' if tags else ''}")
    raw = ask(f"Scope [{n.suggested.value}]: ", str(n.suggested.value))
    try:
        return Scope(int(raw))
    except ValueError:
        print("  Not a scope; nothing changed.")
        return None


def approve_flow(brain: Brain, n: Nugget) -> None:
    scope = choose_scope(n)
    if scope is None:
        return
    if scope > n.ceiling:
        print(f"  Refused: {scope.label} is above the hard ceiling ({n.ceiling.label}). Edit the text first.")
        brain.audit.record("refused", input_id=n.input_id, nugget_id=n.id, decision="approve",
                           scope=scope.label, reason="above ceiling (CLI)", actor="system")
        return
    reason = ""
    if scope > n.suggested:
        print(f"  {scope.label} is wider than the suggestion. Wider is not safer.")
        reason = ask("  Why do these people need to know? (empty = cancel): ")
        if not reason:
            print("  Cancelled; still a private draft.")
            return

    confirmed = True
    if scope > Scope.PRIVATE:
        preview, removed = scrub(n.body, scope, brain.people)
        print(f"\nSHARED VERSION for {scope.label}" + (f"  (removed: {dict(removed)})" if removed else ""))
        print(wrap(preview))
        confirmed = ask(f'\nShare "{n.title}" with {scope.label}? [y/N]: ', "n").lower() == "y"
        if not confirmed:
            print("  Not shared; still a private draft.")
            return
    try:
        path = brain.decide(n, "approve", scope, confirmed=confirmed, reason=reason)
        print(f"  Saved to {path.relative_to(brain.store.home)}")
    except PolicyError as exc:
        print(f"  Refused by policy: {exc}")


def edit_flow(brain: Brain, n: Nugget) -> None:
    title = ask(f"  New title (Enter keeps '{n.title[:40]}…'): ") or None
    print("  New body (Enter keeps the current one):")
    body = ask("  > ") or None
    tags = ask("  Tags, comma separated (Enter keeps): ")
    brain.edit(n, title, body, [t.strip() for t in tags.split(",") if t.strip()] or None)
    print("  Edited. Risks and scope were re-checked.")


def cmd_review(brain: Brain, args: argparse.Namespace) -> int:
    text, example_id = read_note(brain, args)
    section("ORIGINAL NOTE (untrusted data; never treated as instructions; secrets masked)")
    print(wrap(mask_secrets(text)[0]))
    input_id, nuggets = brain.ingest(text, example_id)
    if not nuggets:
        print("\nNo nuggets proposed (or extraction failed). Nothing was shared.")
        return 0

    for i, n in enumerate(nuggets, 1):
        while n.status == Status.DRAFT:
            show_nugget(n, i, len(nuggets))
            choice = ask("\n[a]pprove  [e]dit  [r]eject  [s]kip (stays private draft)  [s]: ", "s").lower()
            if choice == "a":
                approve_flow(brain, n)
                if n.status == Status.DRAFT:
                    continue
            elif choice == "e":
                edit_flow(brain, n)
                continue
            elif choice == "r":
                brain.decide(n, "reject", reason=ask("  Reason (optional): ", "rejected by user"))
            break

    section(f"FINAL STATE for {input_id}")
    for n in nuggets:
        where = n.scope.label if n.status == Status.APPROVED else "PRIVATE (draft)" if n.status == Status.DRAFT else "-"
        print(f"  {n.status.value.upper():<9} {where:<16} {n.title[:44]}")
    print("\nAudit entries for this note:")
    for e in brain.audit.entries():
        if e.get("input_id") == input_id:
            print(f"  {e['ts']}  {e['event']:<17} {e.get('nugget_id', ''):<28} {e.get('scope', '')}")
    return 0


# --- other commands ----------------------------------------------------------------------
def cmd_examples(brain: Brain, args: argparse.Namespace) -> int:
    for eid, e in brain.examples().items():
        print(f"{eid:<15} {e['label']}")
    return 0


def cmd_status(brain: Brain, args: argparse.Namespace) -> int:
    for scope, files in brain.store.wiki_index().items():
        print(f"{scope.label:<13} {len(files):>3}  " + ", ".join(f.stem for f in files[-3:]))
    drafts = sorted((brain.store.home / "drafts").glob("*.md"))
    print(f"{'DRAFTS':<13} {len(drafts):>3}  (private, awaiting a decision)")
    return 0


def cmd_audit(brain: Brain, args: argparse.Namespace) -> int:
    for e in brain.audit.entries()[-args.tail:]:
        extra = {k: v for k, v in e.items() if k not in {"ts", "event"}}
        print(f"{e['ts']}  {e['event']:<17} {extra}")
    return 0


def cmd_view(brain: Brain, args: argparse.Namespace) -> int:
    path = viewer.write(brain.store.home)
    print(f"Viewer written to {path}")
    if not args.no_open:
        webbrowser.open(path.resolve().as_uri())
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="brain", description="Private-by-default personal knowledge agent")
    parser.add_argument("--home", default=os.environ.get("BRAIN_HOME", "brain-data"), help="data folder")
    sub = parser.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("review", help="capture a note and decide on its nuggets")
    r.add_argument("--example")
    r.add_argument("--file")
    sub.add_parser("examples")
    sub.add_parser("status")
    a = sub.add_parser("audit")
    a.add_argument("--tail", type=int, default=30)
    v = sub.add_parser("view", help="read-only HTML page of the nuggets")
    v.add_argument("--no-open", action="store_true", help="write the page without opening a browser")
    args = parser.parse_args(argv)

    brain = Brain(Path(args.home), REPO / "examples")
    handler = {"review": cmd_review, "examples": cmd_examples, "status": cmd_status, "audit": cmd_audit, "view": cmd_view}[args.cmd]
    try:
        return handler(brain, args)
    except KeyboardInterrupt:
        print("\nInterrupted. Undecided nuggets stay private drafts.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
