# Release notes

## 3.0.0 — 3 November 2026

- Generic customer-neutral naming, tenant/scope inputs and examples. No customer IDs, subscription lists or customer output paths included.
- Portable Python standard-library orchestration core with Bash and PowerShell launchers.
- Combines tenant-wide / file / single-subscription scope, optional resource-group / exact VM filters, audit / execute modes, YES bypass and up to ten VM workers.
- Retains named Managed Run Command resources and sequential per-VM section collection.
- Atomic pre-submit intent, planned-section checkpoints, local folder locking, saved payload/identity verification and raw-result validation on resume.
- Retrieval-only v3 run recovery from deterministic retained command names when local results are lost.
- Bounded read/discovery retries and explicit capped retries for verified terminal failures. No blind resubmission on missing resources, API errors or timeout.
- Retains the guest payload sections from the 15 October 2026 customer-specific package; no Blob output fallback added.
- New output schema; incompatible with resume/recovery of earlier customer or Azure Local packages.
- Includes matching customer execution guide, README and offline regression tests.
