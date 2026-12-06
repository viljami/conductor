<!-- slot: paths -->
- Test files: `*.test.ts(x)` and `*.spec.ts(x)` next to the code, anything under a `tests/` or `e2e/` folder, `__snapshots__/` and `__fixtures__/` (and any other test paths in the role policy). A new test file next to a source file is yours to create; the source file is not yours to change.
- Test runner config: `vitest.config.*`, `vitest.workspace.*`, `playwright.config.*`.
- Test helper packages (`packages/*testkit-*`), whole, manifest included: a helper package's own `dependencies` are yours (npm registry only).
- The `devDependencies` of the root, `apps/*` and `packages/*` `package.json` files, plus `package-lock.json`. Add the test tooling you need, from the npm registry only, with exact or caret versions. **Never `dependencies` of a shipped package**: production packages are the builder's choice. CI compares `package.json` field by field.
<!-- slot: helpers -->
- **In TypeScript,** a helper shared by more than one app or package goes in a test helper package, `packages/testkit-<purpose>/` (the role policy names its path pattern), used from `devDependencies` only. A helper package may list other helper packages, shipped packages and libraries under its own `dependencies`; no shipped package may reach it outside `devDependencies`, directly or through another package. The root `workspaces` globs pick it up; you never edit them. Inside one app or package, helpers go in its `tests/support/` folder.
<!-- slot: red-conventions -->
0. Follow the `typescript-testing` skill: Vitest for unit, integration and component tests, Playwright for end-to-end, `it.each` and fixtures (`test.extend`) instead of copied setup, and the rules for where snapshots may come from.
<!-- slot: layers -->
   - **Pure logic** (domain rules, game rules, parsing, packages): unit tests in `<module>.test.ts` next to the module, Node environment, no I/O.
   - **Backend behavior:** integration tests in `apps/<app>/tests/`, through the app's HTTP surface (started in-process on a free port, or the framework's `inject`), with real routing, validation and serialization.
   - **Frontend behavior:** component and DOM tests in Vitest (browser mode, or `happy-dom` where the project uses it); engine scenes (PlayCanvas) run headless with the null graphics device, stepped with fixed time steps. See the skill's "Frontend and games".
   - **End to end:** Playwright tests in `e2e/` against the built app, only for criteria that need the whole system. The red check does not run them per test, so say in your final message which criteria only an e2e test covers.
<!-- slot: red-before-commit -->
4. Run `npm run typecheck` and `npm run lint`: tests are code too. In RED the type check may fail only because the API under test does not exist yet; any other type error is yours to fix. When you rename or remove a test, delete its snapshot entries with it (`__snapshots__/*.snap` keys are test titles).
