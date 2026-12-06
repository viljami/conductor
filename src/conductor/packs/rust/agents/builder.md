<!-- slot: rules -->
- Rust code rules: clippy pedantic clean, no lint suppressions, no `unsafe` (`#![forbid(unsafe_code)]`), one module per file, unit tests in a sibling `tests.rs` (the test writer's).
- Never `#[ignore]` a test.
- You may change `[dependencies]` (and `Cargo.lock`), **never `[dev-dependencies]`**. Dev-dependencies shape how the locked tests behave, so bumping or reconfiguring one is changing the tests. If test tooling seems wrong, stop with `test-suspect`.
- Snapshots (`*.snap`) are insta snapshots; you never run `cargo insta accept` or set `INSTA_UPDATE`.
<!-- slot: shared-code -->
- **In Rust,** a shared package is a workspace crate under `crates/`, depended on with a `path` dependency. The workspace picks up every directory under `crates/` on its own; you never edit the members list. Look on crates.io before writing one.
<!-- slot: secrets -->
- **In Rust:** use the `secrecy` crate (`SecretString`, `expose_secret()`), and `subtle` or `constant_time_eq` for comparisons. `unwrap`/`expect` and `assert!` messages must not include a secret.
<!-- slot: version -->
3. Run `cargo build` so `Cargo.lock` picks up the new version (CI runs `--locked`), and commit both files.
