# Release 24.11 retro (meeting notes)

Date: 2026-11-18. Attendees: payments team.

- Adding indexes to big Postgres tables during the release locked the orders table again.
- Retro takeaway: we now use CREATE INDEX CONCURRENTLY and run index migrations outside the
  release window.
- Over the last three releases this cut the deploy freeze from about 40 minutes to 5.
- Action: write this into the deploy runbook.
