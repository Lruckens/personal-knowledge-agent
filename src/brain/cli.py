"""Command line for looking at the hub and for starting its MCP server. Standard library only.

Nothing here can share anything. Notes reach the hub only through the MCP server's tools,
driven from a Claude session by the /vault-share skill, where the person decides per nugget.

  brain status                   what is private / shared / still a draft
  brain audit [--tail N]         show the audit trail
  brain view [--no-open]         the knowledge hub as a read-only HTML page
  brain serve [--port N]         the hub as a local website with sign-in, to test who can read what
  brain mcp [--vault PATH]       run the knowledge-hub MCP server on stdin/stdout
"""

from __future__ import annotations

import argparse
import os
import sys
import webbrowser
from pathlib import Path

from . import server, viewer
from .mcp_server import Hub, serve
from .service import Brain

REPO = Path(__file__).resolve().parents[2]


def in_repo(path: str) -> Path:
    """Relative paths mean 'inside this project', wherever the command was started from."""
    p = Path(path).expanduser()
    return p if p.is_absolute() else REPO / p


def cmd_status(brain: Brain, args: argparse.Namespace) -> int:
    for scope, files in brain.store.wiki_index().items():
        print(f"{scope.label:<13} {len(files):>3}  " + ", ".join(f.stem for f in files[-3:]))
    print(f"{'DRAFTS':<13} {len(brain.store.draft_ids()):>3}  (private, awaiting a decision)")
    return 0


def cmd_audit(brain: Brain, args: argparse.Namespace) -> int:
    for e in brain.audit.entries()[-args.tail:]:
        extra = {k: v for k, v in e.items() if k not in {"ts", "event"}}
        print(f"{e['ts']}  {e['event']:<17} {extra}")
    return 0


def cmd_view(brain: Brain, args: argparse.Namespace) -> int:
    path = viewer.write(brain.store.home)
    print(f"Knowledge hub page written to {path}")
    if not args.no_open:
        webbrowser.open(path.resolve().as_uri())
    return 0


def cmd_serve(brain: Brain, args: argparse.Namespace) -> int:
    httpd = server.serve(server.App(brain.store.home, brain.examples_dir), args.port)
    url = f"http://localhost:{httpd.server_address[1]}/"
    print(f"Knowledge hub with sign-in at {url} (this machine only, Ctrl+C stops it)")
    if not args.no_open:
        webbrowser.open(url)
    try:
        httpd.serve_forever()
    finally:
        httpd.server_close()
    return 0


def cmd_mcp(brain: Brain, args: argparse.Namespace) -> int:
    vault = in_repo(args.vault)
    if not vault.is_dir():
        print(f"vault folder not found: {vault}", file=sys.stderr)
        return 2
    print(f"brain-hub MCP server: vault={vault} hub={brain.store.home}", file=sys.stderr)
    return serve(Hub(brain, vault))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="brain", description="Private-by-default knowledge hub for a second-brain vault")
    parser.add_argument("--home", default=os.environ.get("BRAIN_HOME", "brain-data"), help="hub data folder")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status", help="how many nuggets each audience holds")
    a = sub.add_parser("audit", help="the audit trail")
    a.add_argument("--tail", type=int, default=30)
    v = sub.add_parser("view", help="the knowledge hub as a read-only HTML page")
    v.add_argument("--no-open", action="store_true", help="write the page without opening a browser")
    s = sub.add_parser("serve", help="the hub as a local website with sign-in, to test who can read what")
    s.add_argument("--port", type=int, default=8765)
    s.add_argument("--no-open", action="store_true", help="start the server without opening a browser")
    m = sub.add_parser("mcp", help="run the knowledge-hub MCP server (stdio)")
    m.add_argument("--vault", default=os.environ.get("BRAIN_VAULT", "demo-vault"), help="the vault notes are read from")
    args = parser.parse_args(argv)

    brain = Brain(in_repo(args.home), REPO / "examples")
    handler = {"status": cmd_status, "audit": cmd_audit, "view": cmd_view, "serve": cmd_serve, "mcp": cmd_mcp}[args.cmd]
    try:
        return handler(brain, args)
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
