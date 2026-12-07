# OPS-412 Nightly export is flaky

Status: resolved.

Fixed the flaky nightly export: the job used an expired token. New one for the staging API is
api_key=sk-test_FAKE9f8e7d6c5b4a3210 so update your local config.

Tip: keep tokens in the secrets manager and rotate them every 90 days so expiry never surprises
the nightly jobs.
