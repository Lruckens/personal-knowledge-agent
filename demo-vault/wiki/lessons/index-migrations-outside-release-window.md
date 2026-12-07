---
type: lesson
title: "Run index migrations outside the release window"
tags: [database, deployment, postgres]
sources: ["raw/meetings/2026-11-18-release-retro.md"]
last_updated: 2026-11-24
confidence: high
sharing: no
---

# Run index migrations outside the release window

Adding indexes to big Postgres tables during a release locked the orders table. The team now
uses CREATE INDEX CONCURRENTLY and runs index migrations outside the release window.

## Evidence

Over the last three releases this cut the deploy freeze from about 40 minutes to 5.

## Follow-up

- Write the rule into the deploy runbook.
