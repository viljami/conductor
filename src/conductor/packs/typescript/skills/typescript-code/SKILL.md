---
name: typescript-code
description: Pragmatic TypeScript code rules for frontend and backend apps — strict types, schemas at the edges, small single-purpose modules and packages (DRY), self-documenting code, no secrets in logs or bundles. Use whenever writing, refactoring or reviewing TypeScript production code.
---

# TypeScript code rules

Goal: **code a reader understands from names and types alone, each fact defined once.** Simplest code that makes the locked tests pass; no speculative abstraction.

## Types

- `strict` is on (the human owns `tsconfig`). No `any`: use `unknown` and narrow. No `@ts-ignore`, `@ts-expect-error`, `@ts-nocheck` or `eslint-disable`; fix the code or stop and ask.
- No `as` casts except right after a runtime check that proves them, and no non-null `!`. Prefer types that make invalid states unrepresentable: discriminated unions over optional-field bags, `readonly` data, literal unions over `string`.
- **Parse at the edge, trust inside.** Untrusted input (HTTP bodies, query strings, env vars, files, messages from the network, `localStorage`) is parsed with a schema (the project's choice, such as zod or valibot) where it enters. The TypeScript type is inferred from the schema (`z.infer`), never written twice. Inside, functions take the parsed type.
- Shared shapes (API requests and responses, events, saved game state) live in one package that both frontend and backend import.

## Modules and packages

- **One concern per file**, under 400 lines; a file that grows past that is split by concern, not by size.
- **Named exports only**; no default exports, no `export *` from a package's index (list what is public).
- A package's public API is its `src/index.ts` and its `exports` map. Nothing imports another package's internals by path.
- **Reuse first.** Before writing a helper, search the repo; before writing a package, search npm. Prefer small, typed, maintained dependencies with few transitive ones; the platform (`fetch`, `URL`, `crypto`, `structuredClone`, `AbortController`) before a library.
- **Extract on the second real use**, into a small single-purpose package (`packages/<purpose>/`). Not before.
- **No I/O at import time** and no module-level singletons that hold connections. Create things in a composition root (`main.ts`, the app factory) and pass them in as parameters. That is also what makes the code testable without mocking modules.
- Functions are small and do one thing; a boolean parameter that switches behavior is two functions.

## Errors

- Expected failures (not found, invalid input, conflict) are values the caller must handle: a discriminated union result, or a typed error class the boundary maps to a response. Unexpected failures throw.
- Throw `Error` subclasses, with `{ cause }` when wrapping. Never throw strings, never swallow an error (`catch {}`), never log and rethrow the same error.
- Every promise is awaited or explicitly handled (`no-floating-promises`). Cancellation uses `AbortSignal`.

## Backend

- The HTTP layer is thin: parse, call the domain function, map the result. Domain logic does not import the framework.
- Configuration is read once, parsed with a schema at startup, and passed down. Fail fast at startup on invalid config, naming the key, not the value.
- Use the project's logger (structured, levels), never `console.log` in shipped code.

## Frontend and games

- Keep logic out of the view and the engine. Game rules, state and input mapping are plain modules; PlayCanvas scripts and UI components are thin adapters that read state and forward input. This is what keeps most tests fast and engine-free.
- No per-frame allocation in hot loops (`update`): reuse vectors and arrays.
- Inject time, randomness and the frame step, so a scene can be stepped deterministically.
- Everything shipped to the browser is public: no secrets, no internal URLs that grant access.

## Secrets

A secret is held in a `Secret` type from a small shared package (create it once if the project has none):

```ts
import { createHash, timingSafeEqual } from "node:crypto";
import { inspect } from "node:util";

/** A value that must never be printed; read it only through `expose()`, where it is used. */
export class Secret {
  readonly #value: string;
  constructor(value: string) { this.#value = value; }
  expose(): string { return this.#value; }
  equals(other: string): boolean {
    const digest = (s: string) => createHash("sha256").update(s).digest();
    return timingSafeEqual(digest(this.#value), digest(other));
  }
  toString(): string { return "[REDACTED]"; }
  toJSON(): string { return "[REDACTED]"; }
  [inspect.custom](): string { return "[REDACTED]"; }
}
```

Read a secret from the environment or a file straight into `Secret`. Configure the logger to redact `authorization`, `cookie` and `set-cookie`. Errors name the secret's key, never its value. Browser code never holds one.

## Comments

Names and types say what happens. A comment says **why**: a decision, a constraint, a link to the spec or an ADR. A short TSDoc line on each exported function or type of a shared package, saying what it is for. No commented-out code.

## Project scripts

The root `package.json` provides `lint` (ESLint with `typescript-eslint`'s strict, type-checked rules), `typecheck`, `test` and `build`. The conductor's `check` runs `lint`, `typecheck` and `test`.

## Reviewer checklist

- Any `any`, unchecked `as`, `!`, suppression comment, or type written by hand next to a schema that defines it?
- Is untrusted input parsed at the edge? Is a shape defined in two places (frontend and backend, or type and schema)?
- Is logic copied where a shared module or package would do, or extracted with only one user? Does any import reach into another package's internals?
- I/O at import time, or a hidden singleton? Logic inside a PlayCanvas script or a component that belongs in a plain module?
- Could any secret reach a log, error, response or the browser bundle?
