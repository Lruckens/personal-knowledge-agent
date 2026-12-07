# Demo second brain

A small, fully synthetic Obsidian-style vault for the `brain` prototype. Nothing in it is real:
the team, the people, the vendor and the token are made up.

- `raw/` holds sources as they arrived, one folder per kind (meeting notes, a handover, a ticket,
  a chat export, weekly notes, an email, a runbook). Sources are never edited.
- `wiki/` holds the pages written from those sources. Each page names its sources in the front
  matter and starts life with `sharing: no`.
- `wiki/index.md` lists the pages; `wiki/log.md` records each ingest.

Two skills work on this vault from a Claude session:

- `/vault-ingest <source>` turns a file in `raw/` into wiki pages.
- `/vault-share <page>` offers nuggets from a page to the knowledge hub. Sharing goes through the
  `brain-hub` MCP server; you decide per nugget.

`raw/docs/deploy-runbook.md` is deliberately not ingested yet, so there is something to try
`/vault-ingest` on.
