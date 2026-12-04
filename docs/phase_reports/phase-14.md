# Phase 14 medication reminders and episode closure

Prescription extraction produces a draft. Clinician approval activates recurring reminders for medications with an explicit schedule. The existing worker expands due occurrences and simulates delivery. Plans with an approved end date also queue one clinician review per medication schedule. Review completion resolves the case. Another reminder schedule requires approval of a care-plan version.

## API

These routes use the /api/v1 prefix.

| Route | Behavior |
|---|---|
| PUT /episodes/{id}/reminder-subscription | Set enabled to true to opt in or false to pause the feed. |
| GET /episodes/{id}/reminder-subscription/messages | Poll simulated medication reminders sent during the current subscription. Use limit and offset to paginate. A disabled or closed subscription returns an empty list. |
| GET /episodes/{id}/cases | Discover clinician review cases, including medication course reviews. |
| POST /cases/{id}/review-completion | Record the clinician reference and optional review notes. |
| POST /episodes/{id}/close | Record the clinician reference and outcome, close the episode, and cancel pending reminders. |

The feed records simulator delivery. Dose adherence remains unknown unless separately reported through an existing workflow. This phase adds no missed-dose tracking. The local demo uses supplied clinician references. Live notifications require a delivery integration.

Finite courses use the clinician-entered end date and time zone. The worker opens the review after the final local day. Indefinite schedules follow their approved plan version. Approving a replacement cuts off the prior version at the new version's effective time.

## Verification

The PostgreSQL integration exercises care-plan approval, automatic reminder expansion, subscription and unsubscribe, course-end dispatch and retry deduplication, clinician review completion, replacement approval, and episode closure with rejected observation/report writes. Migration d14c7f532a91 applied to the local database.

The full suite passed with PostgreSQL and local integrations enabled (74 tests). Ruff passed.
