---
name: rust-testing
description: Rust test conventions — rstest for cases and fixtures, insta snapshots for payloads, and where snapshot expectations may come from. Use whenever writing, reviewing or debugging Rust tests.
---

# Rust test conventions

Goal: **little boilerplate, strong assertions.** Use `rstest` for structure and `insta` for payload shape. Snapshots are test expectations, so they follow the same locking rules as test code.

## Dependencies (test writer adds them as `[dev-dependencies]`, versions inline)

```toml
rstest = "0.26"
insta = { version = "1", features = ["json", "redactions"] }
```

## rstest

- **Table-driven cases:** one `#[case]` per documented example or edge case. Name the cases after acceptance ids where they map:
  ```rust
  #[rstest]
  #[case::ac2_gt("gt", 10, 4)]
  #[case::ac2_lte("lte", 10, 6)]
  #[tokio::test]
  async fn ac2_range_bounds(#[case] op: &str, #[case] bound: i64, #[case] hits: u64) { … }
  ```
- **Fixtures** for setup: a running target, seeded data, a temporary data dir. Fixtures are named for what they give you (`store_with_numbers`), not how they build it. Where a fixture lives depends on who uses it:
  - one test file: in that file;
  - one crate's integration tests: a `tests/common/` module;
  - **more than one crate:** a test helper crate (`crates/<name>-testkit-<purpose>/`), used from `[dev-dependencies]` only. A helper crate may have its own `[dependencies]`, other helper crates included. Reuse or extend an existing helper crate before creating one; keep each one small and single-purpose. You may create these crates: see "Shared test helpers" in the test writer's instructions.
- Do not repeat a setup in several tests; turn it into a fixture. Do not copy a fixture or helper into a second crate; move it into a helper crate. Do not turn a single assertion into a case table.

## insta

- **Assert the acceptance criterion explicitly, and snapshot the shape.** An explicit `assert_eq!` covers the value that the task's `then` names. `assert_json_snapshot!` pins the rest of the payload, so unexpected fields or changed types are caught.
- **Redact volatile fields** (durations, generated ids, timestamps, host names) with one shared insta settings helper. Never redact a field the task asserts.
- **One snapshot per acceptance criterion**, named after it (`ac3_update_merges_doc`). Keep each under about 100 lines. Sort arrays whose order is not specified before snapshotting.
- **Inline snapshots** (`@r#"…"#`) for small payloads in unit and integration tests. File snapshots (`snapshots/*.snap`) for e2e payloads.

## Where an expected snapshot may come from

| Step | Expected values come from |
|---|---|
| **RED** (before implementation) | **Written by hand** from the spec or task (inline snapshot or explicit asserts), or recorded from a reference implementation the task names. **Never** recorded from the code under test: that tests nothing. |
| **HARDEN** (follow-up PR, code already green) | Recording from the code under test is allowed: these are characterization tests. Read each snapshot before committing it. |

The project may add rules here (its own testing skill), for example which tests are recorded from a reference.

- Commit only `.snap` files. Pending `.snap.new` or `.pending-snap` files fail CI (`lint` job). So does a `.snap` file that no test uses any more: delete or rename it with its test. The pack's `check-snapshots.sh` (run it in CI's lint job) finds those without running tests, so run it before committing, also in RED; `cargo insta test --unreferenced=reject` checks again after green runs.
- CI runs with `INSTA_UPDATE=no`: it never writes or accepts snapshots.
- Only the test writer may record or accept snapshots. For anyone else, a failing snapshot is a test failure like any other. The builder treats a wrong-looking snapshot as `test-suspect` and never edits it.

## Reviewer checklist

- Every snapshot diff is a test change. Is it explained by the task, and was it recorded from an allowed source?
- Is a criterion's value asserted explicitly, or does it hide inside a large snapshot?
- Is there boilerplate that should be a fixture or a `#[case]` table?
- Is a helper copied between crates where a shared helper crate (new or existing) would do? Does a shipped crate depend on a helper crate outside `[dev-dependencies]`, directly or through another crate?
