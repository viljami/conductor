<!-- slot: dependencies -->
   Test-writer commits must not move the versions of shipped crates in `Cargo.lock` (a dev-dependency can move a shared crate's version).
<!-- slot: review -->
- **Rust tests:** check the snapshot and fixture rules in the `rust-testing` skill (its "Reviewer checklist").
<!-- slot: attack -->
- **Weak tests:** `cargo mutants --in-diff` on the changed files; list surviving mutants.
<!-- slot: human -->
For a dependency or size question, post a `cargo tree` diff and a `cargo bloat --release --crates` comparison first.
