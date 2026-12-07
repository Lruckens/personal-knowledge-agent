---
type: lesson
title: "Keep tokens in the secrets manager and rotate them"
tags: [security, ci-cd]
sources: ["raw/tickets/OPS-412-nightly-export-fix.md"]
last_updated: 2026-11-24
confidence: medium
sharing: no
---

# Keep tokens in the secrets manager and rotate them

The nightly export was flaky because the job used an expired token. Keep tokens in the secrets
manager and rotate them every 90 days so expiry never surprises the nightly jobs.

## What was done

New token for the staging API: api_key=sk-test_FAKE9f8e7d6c5b4a3210 (update your local config).
