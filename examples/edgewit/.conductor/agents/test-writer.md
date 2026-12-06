<!-- slot: refs -->
; in Edgewit, the OpenSearch docs in `opensearch_refs`
<!-- slot: paths -->
- The e2e crate `crates/edgewit-e2e/*`.
- Test helper crates: anything under `crates/edgewit-testkit-*/`, including their whole `Cargo.toml` (see "Shared test helpers").
<!-- slot: helpers -->
- **Edgewit's helper crates** are `crates/edgewit-testkit-<purpose>/`, named for what they give (`edgewit-testkit-fixtures`, `edgewit-testkit-http`). Look in the existing ones first. Copy the manifest header from `crates/edgewit-e2e/Cargo.toml` (`*.workspace = true` fields, `publish = false`, `[lints] workspace = true`) with a one-line `description`. One module per file, 500 lines or fewer. Prefer two small crates over one grab bag. Moving a helper out of `tests/common/` or `crates/edgewit-e2e/src/` is fine when this task needs it in a second place.
<!-- slot: layers -->
   - **OpenSearch-compatible API behavior:** `crates/edgewit-e2e/tests/compat/`. Write these against the documented OpenSearch behavior. Assert on fields OpenSearch documents; never assert `took`, `_shards` or exact scores. Run them against real OpenSearch (`make oracle`); they must pass there before you commit.
   - **Edgewit-only behavior** (durability, auth, config): `crates/edgewit-e2e/tests/edgewit/`.
<!-- slot: red-before-commit -->
   In Edgewit the script is `.github/scripts/check-snapshots.sh`.
