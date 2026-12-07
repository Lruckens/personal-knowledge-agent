# Deploy runbook (payments service)

1. Announce the release window in the team channel one working day ahead.
2. Run schema migrations that only add columns inside the window; they are fast and safe.
3. Run index migrations outside the window, with CREATE INDEX CONCURRENTLY.
4. Deploy to staging, run the smoke tests, then deploy to production one region at a time.
5. Roll back by redeploying the previous image tag; never by reverting migrations by hand.
6. After the release, check the error-rate dashboard for 30 minutes before closing the window.

Known gap: the smoke tests do not cover refunds yet.
