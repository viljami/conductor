---
name: edgewit-testing
description: Edgewit's own test rules on top of rust-testing — the e2e layers, the OpenSearch oracle, where compat snapshots come from, and the shared redaction helper. Use whenever writing, reviewing or debugging Edgewit tests.
---

# Edgewit test rules

These add to the `rust-testing` skill.

- **Fixtures for e2e only** live in `crates/edgewit-e2e/src/`. Helper crates are `crates/edgewit-testkit-<purpose>/`.
- **Redact volatile fields** with the shared settings helper in `edgewit-e2e`. It covers `took`, generated `_id`s, `cluster_uuid`, node names, `version.build_*` and timestamps.
- **Cases:** one `#[case]` per OpenSearch doc example or edge case. Sort arrays whose order OpenSearch does not specify before snapshotting.
- **File snapshots** (`snapshots/*.snap`) for e2e payloads.

## Where an expected snapshot may come from

| Step | Compat tests (`edgewit-e2e/tests/compat`) | Everything else |
|---|---|---|
| **RED** (before implementation) | **Recorded from real OpenSearch:** `INSTA_UPDATE=always make oracle`, then read every new `.snap` and commit it. The same snapshot must then match Edgewit: that *is* the compatibility proof. | **Written by hand** from the spec or task (inline snapshot or explicit asserts). **Never** recorded from Edgewit's output: that tests nothing. |
| **HARDEN** (follow-up PR, code already green) | Same as RED. | Recording from Edgewit is allowed: these are characterization tests. Read each snapshot before committing it. |

- `.github/scripts/check-snapshots.sh` runs in the `lint` job; `cargo insta test --unreferenced=reject` runs in the `test` and `image` jobs.

## Reviewer checklist

- For compat tests, was every snapshot recorded from the oracle?
