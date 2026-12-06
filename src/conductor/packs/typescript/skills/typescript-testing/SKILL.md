---
name: typescript-testing
description: TypeScript test conventions for frontend and backend — Vitest for unit, integration and component tests, Playwright for end to end, fixtures and case tables instead of copied setup, and where snapshot expectations may come from. Use whenever writing, reviewing or debugging TypeScript tests.
---

# TypeScript test conventions

Goal: **little boilerplate, strong assertions, fast feedback.** Vitest runs every test that does not need the whole system; Playwright runs the few that do. Snapshots are test expectations, so they follow the same locking rules as test code.

## Dependencies (test writer adds them as `devDependencies`)

- `vitest` (plus `@vitest/coverage-v8` where the project measures coverage);
- frontend: Vitest browser mode with its Playwright provider, or `happy-dom` where the project chose it;
- end to end: `@playwright/test`.

Take the current major from npm (`npm view vitest version`) and keep every Vitest package on the same version.

## Naming: tests are found by title

The red check reads test titles. Every acceptance test is a plain `it("ac1_...", ...)` or `test("ac1_...", ...)` with a **string literal** title that starts with the criterion id, then what it shows in words:

```ts
describe("GET /scores", () => {
  test("ac2_returns the top ten scores in descending order", async ({ server }) => { … });
});
```

- No template literals with `${}` and no `%s` in acceptance titles: the red check cannot see those names.
- `describe` blocks group; they do not carry the id.
- Never commit `.only`, `.skip` or `.todo`. A test that cannot pass yet is RED, not skipped.

## Structure: no copied setup

- **Case tables** for the documented examples and edge cases of one criterion. The red check sees only plain `it("ac…")` calls, so keep one per criterion and loop over the cases inside it, or add an `it.each` table *next to* it for the edge cases. Do not turn a single assertion into a table.
  ```ts
  it("ac3_rejects names that are empty or too long", () => {
    for (const name of ["", "x".repeat(65)]) expect(parseName(name).ok).toBe(false);
  });
  ```
- **Fixtures** with `test.extend` for setup: a running server, seeded data, a temporary directory, a stepped game app. Name them for what they give (`serverWithScores`), not how they build it. Fixtures clean up after themselves (`await use(x); await x.close()`).
- Where a fixture lives depends on who uses it:
  - one test file: in that file;
  - one app or package: its `tests/support/` folder;
  - **more than one app or package:** a test helper package (`packages/testkit-<purpose>/`), used from `devDependencies` only. A helper package may have its own `dependencies`, other helper packages included. Reuse or extend one before creating one; keep each small and single-purpose.
- **Builders for data** (`aScore({ points: 10 })`) with defaults, so a test names only the fields it cares about.
- **Mock at the boundary only:** the network (MSW, or a fake server on a free port), the clock (`vi.useFakeTimers()`), randomness (inject a seeded generator). Never mock the module under test or its own internals; if that seems needed, the design wants a seam: stop with `spec-ambiguous` and say which.
- Every test is independent: no shared mutable state between tests, no order dependence, `vi.restoreAllMocks()` in `afterEach` (or `restoreMocks: true` in config).

## Backend

- Test through the HTTP surface: start the app in-process on port 0 and use `fetch`, or the framework's `inject` (Fastify) / `supertest` (Express). Assert status, headers that matter, and the body.
- Validate the whole response shape with the app's own schema where one exists (`Schema.parse(body)`), then assert the criterion's values explicitly.
- Databases: a real one in a container or an in-memory equivalent the project chose, one fresh database or transaction per test. Never a mock of the query layer for behavior tests.
- Secrets in tests are obviously fake (`test-token`). Add one test per secret-bearing path that the secret does not appear in logs or error responses (capture the logger's output).

## Frontend and games

- **Logic first.** Game rules, state machines, input mapping and scoring are plain TypeScript modules: unit-test them in Node with no DOM and no engine. Most frontend tests should be here.
- **Components and DOM:** Vitest browser mode (real browser through Playwright) by default; `happy-dom` only where the project chose it. Query by role and label (`getByRole`), not by CSS class. Assert what the user sees and can do.
- **PlayCanvas scenes:** run the engine headless in Node: `new NullGraphicsDevice(canvas)` with a `{ width, height }` stand-in canvas, register only the component systems the test needs, `app.start()`, then drive time yourself with `app.update(1 / 60)` in a loop. Never rely on `requestAnimationFrame` or wall-clock time. Wrap this in one shared fixture (`steppedApp`), not per test.
- **Determinism:** inject the clock, the random seed and the frame time step. A test that is flaky is a failing test.
- **End to end (Playwright):** only for criteria that need the whole system (served build, browser, backend). Use `page.getByRole`, web-first assertions (`await expect(locator).toBeVisible()`), no fixed `waitForTimeout`. For canvas games, assert through state the game exposes for tests (a `data-` attribute or a test hook the task defines), not through pixels; screenshot comparisons only when the task asks for visuals.

## Snapshots

- **Assert the acceptance criterion explicitly, and snapshot the shape.** An explicit `expect(x).toBe(…)` covers the value the task's `then` names; `toMatchInlineSnapshot` pins the rest of a payload so unexpected fields or changed types are caught.
- Prefer **inline snapshots** for small payloads; file snapshots (`__snapshots__/`) only for large ones, under about 100 lines each. Use property matchers (`expect.any(String)`) for volatile fields (ids, timestamps, durations); never for a field the task asserts. Sort arrays whose order is not specified.

| Step | Expected values come from |
|---|---|
| **RED** (before implementation) | **Written by hand** from the spec or task, or recorded from a reference implementation the task names. **Never** recorded from the code under test: that tests nothing. |
| **HARDEN** (follow-up PR, code already green) | Recording from the code under test is allowed: these are characterization tests. Read each snapshot before committing it. |

- CI runs with `CI=true`, where Vitest writes no new snapshots and a missing one fails. Only the test writer runs with `-u`; for anyone else a failing snapshot is a failing test. Delete a snapshot's entry with its test.

## Project scripts

The root `package.json` provides `test` (`vitest run`), `typecheck` (`tsc -b` or `tsc --noEmit`), `lint` and `e2e` (`playwright test`). Run them through npm so everyone runs the same thing.

## Reviewer checklist

- Does every criterion have a plain `ac…` test whose title the red check can read, at the lowest layer that can show it?
- Is a criterion's value asserted explicitly, or hidden inside a large snapshot? Was every snapshot written from an allowed source?
- Is there setup that should be a fixture, or a fixture copied between apps or packages that belongs in a testkit package? Does any shipped `package.json` list a testkit package outside `devDependencies`, or reach one through another package?
- Mocks only at boundaries? Any dependence on wall-clock time, real randomness, test order or `waitForTimeout`?
- Any `.only`, `.skip`, `.todo`, or a loosened assertion in a later round?
