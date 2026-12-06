# Who verifies a community report

Short answer: a moderator, and now there is one — the owner account — plus anyone they promote.

## The lifecycle of a submission

1. **Submitted** (`POST /community/reports`). Stored with `status = "unverified"`. It is *not* on
   the public map. Duplicate detection flags same-category reports within 400 m / 48 h.
2. **Queued** (`GET /community/moderation/queue`, admin only). Oldest first, with the photo, the
   coordinates, the observed-at time and an `age_hours` so a stale backlog is visible.
3. **Reviewed** (`POST /community/reports/{id}/review`). One of:
   - `verified` — requires a **method** (`satellite_check`, `photo`, `field_visit`,
     `cross_reference`, `other`) *and* a rationale. Only now does it appear in the default
     public feed, labelled `VERIFIED`.
   - `rejected` — requires a reason, so the reporter can be told why.
   - `duplicate` — may point at an existing report.
4. **Recorded**. Every decision writes a `report_reviews` row (reviewer, decision, rationale,
   structured detail), sets `reviewed_by` / `reviewed_at` / `verification_method` on the report,
   and appends an audit entry `community.report.{decision}`.

## Rules that exist on purpose

- **No rubber stamps.** `verified` without a method is a 422. A verdict with no stated basis is
  indistinguishable from a click-through.
- **No self-review.** A moderator adjudicating their own submission is a 409.
- **Photos are moderator-only.** `GET /community/reports/{id}/photo` is admin-only: a geotagged
  photo of someone's street is personal data.
- **Moderators cannot mint moderators.** Only `super_admin` can change roles (`/admin/users`),
  and even the owner cannot change their own role or hand out `super_admin` through the API.
- **One owner.** The `super_admin` role is set from `TERP_SUPER_ADMIN_EMAIL` /
  `TERP_SUPER_ADMIN_PASSWORD` at seed time, so a fresh database always has exactly one
  accountable owner, and a redeploy repairs the role if it was edited by hand.

## Roles

| role | may |
|---|---|
| `public` / `farmer` / `business` | submit reports, use the app |
| `admin` | work the review queue, see report photos, see reviewers' ledger |
| `super_admin` | everything above + grant/revoke `admin`, enable/disable accounts, read the audit log |

`GET /admin/me` returns `can_moderate` and `can_manage_users`; the UI uses it to decide what to
render, and the server independently enforces every rule.

## Public transparency

`GET /community/moderation/reviewers` lists each reviewer with their verified / rejected /
duplicate counts. A "verified" badge is only worth something if you can see who said so.
