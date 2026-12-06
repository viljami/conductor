#!/usr/bin/env bash
# Static quality gate for TypeScript projects. Used by CI and by `npm run lint`. Human-owned.
# ESLint runs with the project's own config (the type check is `npm run typecheck`); this script adds the rules that no
# config file may weaken: a file size limit, no suppression comments, no focused or skipped tests.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"

MAX_LINES=400
status=0

npx --no-install eslint . --max-warnings 0

sources=(':(glob)**/*.ts' ':(glob)**/*.tsx' ':(glob)**/*.mts' ':(exclude)**/*.d.ts')

while IFS= read -r file; do
  lines=$(wc -l <"$file")
  if [ "$lines" -gt "$MAX_LINES" ]; then
    echo "::error file=$file::$lines lines (max $MAX_LINES). Split the module by concern."
    status=1
  fi
done < <(git ls-files -- "${sources[@]}")

# Suppressions need a human decision, not an agent's.
if git grep -nE '@ts-(ignore|expect-error|nocheck)|eslint-disable' -- "${sources[@]}"; then
  echo "::error::Type or lint suppressions found (above). Fix the code instead, or ask a human to change the policy."
  status=1
fi

# A focused or skipped test silently drops the rest of the suite or itself.
if git grep -nE '\b(describe|it|test)\.(only|skip|todo)\b' -- "${sources[@]}"; then
  echo "::error::Focused or skipped tests found (above). Remove .only/.skip/.todo."
  status=1
fi

exit "$status"
