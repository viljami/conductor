<!-- slot: paths -->
- Test files: `*/tests/*` and `*/tests.rs` (and any other test paths in the role policy).
- Test helper crates (`crates/*-testkit-*`), whole, manifest included: a helper crate's own `[dependencies]` are yours (crates.io only, versions inline).
- In `src/*.rs` files, nothing but adding or removing the two lines `#[cfg(test)]` and `mod tests;`.
- The `[dev-dependencies]` tables of `crates/*/Cargo.toml`, plus `Cargo.lock`. Add the test tooling you need, from crates.io only, with versions inline (never `{ workspace = true }`). **Never `[dependencies]` of a shipped crate**: production crates are the builder's choice. CI compares `Cargo.toml` table by table.
<!-- slot: helpers -->
- **In Rust,** a helper shared by more than one crate goes in a test helper crate (the role policy names its path pattern), used from `[dev-dependencies]` only. A helper crate may list other helper crates, shipped crates and libraries under its own `[dependencies]`; no shipped crate may reach it outside `[dev-dependencies]`, directly or through another crate. The workspace picks up every directory under `crates/` on its own; you never edit the root manifest.
<!-- slot: red-conventions -->
0. Follow the `rust-testing` skill: rstest for cases and fixtures, insta for payloads, and the rules for where snapshots may come from.
<!-- slot: layers -->
   - **Library behavior:** unit tests in `<module>/tests.rs`, integration tests in `crates/<crate>/tests/`.
<!-- slot: red-before-commit -->
4. When you rename or remove a test, rename or delete its `.snap` files with it. Before committing, run the pack's `check-snapshots.sh`: it lists snapshots whose test is gone without running any test, which matters in RED, where `cargo insta test --unreferenced=reject` never gets to check (it only checks after every test passes).
