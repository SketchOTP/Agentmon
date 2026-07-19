# Pixel World — empty / sparse panel findings

Append-only. Do not fix backend here.

| Date | Route | Panel / testid | Request | Observed | Suspected cause |
| --- | --- | --- | --- | --- | --- |
| 2026-07-19 | /moves | moves deck (apiEmpty) | GET /api/moves | 200 with `skills: []` and `slot_capacity: 0` after onboarding | Origin Sequence may not seed starter moves or slot capacity; backend shape mismatch |
| 2026-07-19 | /brain-map | view selector | GET /api/brain-map?view=unknown-graph | Stub views listed but inactive; empty graph possible | Backend view stubs not implemented; UI correctly labels "(stub)" |
