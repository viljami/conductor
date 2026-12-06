<!-- slot: dependencies -->
   Test-writer commits must not move the versions of shipped packages in `package-lock.json` (a dev dependency can move a shared package's version). New shipped packages: check weekly downloads, maintenance, install scripts and their own dependency count (`npm view <pkg>`).
<!-- slot: review -->
- **TypeScript code:** check the `typescript-code` skill's "Reviewer checklist" (types at the edges, module boundaries, DRY across frontend and backend, secrets).
- **TypeScript tests:** check the snapshot, fixture and layer rules in the `typescript-testing` skill (its "Reviewer checklist").
<!-- slot: attack -->
- **Weak tests:** StrykerJS on the changed files (`npx stryker run --mutate <files>` with the Vitest runner); list surviving mutants.
- **Untrusted input:** payloads that pass TypeScript's types but not reality: extra fields, wrong types, `__proto__` keys, huge numbers, `NaN`.
- **Frontend:** a slow or failing backend, a resized or hidden window, a dropped frame budget in a hot loop.
<!-- slot: human -->
For a dependency or size question, post `npm ls --omit=dev` for the new package and the bundle size before and after (the build's size report) first.
