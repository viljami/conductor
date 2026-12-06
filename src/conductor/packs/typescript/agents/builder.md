<!-- slot: rules -->
- TypeScript code rules: follow the `typescript-code` skill. In short: strict types with no `any`, no `@ts-ignore`/`@ts-expect-error`/`@ts-nocheck` and no `eslint-disable`; untrusted input is parsed with a schema at the edge; one concern per file, under 400 lines; named exports; a package's public API is its `index.ts`.
- Tests sit next to the code (`*.test.ts`) and in `tests/` and `e2e/` folders: they are the test writer's, and so is test runner config (`vitest.config.*`, `playwright.config.*`). Never `.skip`, `.only` or `.todo` a test.
- You may change `dependencies` (and `package-lock.json`), **never `devDependencies`**. Dev dependencies shape how the locked tests behave, so bumping or reconfiguring one is changing the tests. If test tooling seems wrong, stop with `test-suspect`. If shipped code needs a new dev-only tool (an `@types/*` package, a bundler plugin), stop with `env-or-infra` and name it: a human adds it.
- Root `tsconfig.json`, `tsconfig.base.json` and the lint config are human-owned. A new package's own `tsconfig.json` extends the base and changes nothing that loosens it.
- Snapshots (`__snapshots__/*`, inline `toMatchInlineSnapshot` arguments) are tests. You never run Vitest or Playwright with `-u`/`--update`/`--update-snapshots`.
<!-- slot: before-finish -->
- Run `npm ci` when `package-lock.json` changed, so you test what CI will install.
<!-- slot: shared-code -->
- **In TypeScript,** a shared package is an npm workspace under `packages/<name>/` (`"name": "@<scope>/<name>"`, an `exports` map pointing at its `src/index.ts`), depended on as `"@<scope>/<name>": "*"`. The root `workspaces` globs pick it up; you never edit them. Import a package only through its name and its `exports`, never by a relative path into its `src/`. Look on npm before writing one; prefer small, maintained, typed packages with few dependencies of their own.
- Frontend and backend share code the same way: domain types, schemas and pure logic go in a package both import, so a shape is defined once.
<!-- slot: secrets -->
- **In TypeScript:** hold secrets in the project's `Secret` type (a shared package; create it if missing, see the `typescript-code` skill, "Secrets"): a class with a private `#value`, whose `toString`, `toJSON` and `util.inspect` all return `[REDACTED]`, and an explicit `expose()`. Compare with `crypto.timingSafeEqual` over SHA-256 digests of both values, so length does not leak either. Configure the logger's redaction (for pino: `redact` paths for `authorization`, `cookie` and `set-cookie` headers) and never log a raw request, `process.env` or a config object.
- **Browser code holds no secrets at all.** Everything in a bundle is public. Only `VITE_`-prefixed (or the bundler's equivalent) variables reach the client, so never give a secret such a name; a client gets short-lived, scoped tokens from the backend instead.
<!-- slot: version -->
3. Run `npm install --package-lock-only` so `package-lock.json` picks up the new version (CI runs `npm ci`), and commit both files.
