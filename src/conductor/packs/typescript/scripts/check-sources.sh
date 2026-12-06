#!/usr/bin/env bash
# Every package in package-lock.json, dev dependencies included, must come from the npm registry (or be a
# workspace package of this repo). Test code is never released, but it runs in CI and on developer machines
# (supply chain). Human-owned.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
node -e '
const lock = require("./package-lock.json");
const bad = Object.entries(lock.packages ?? {})
  .filter(([path, p]) => path && !p.link && p.resolved && !p.resolved.startsWith("https://registry.npmjs.org/"))
  .map(([path, p]) => `${path}: ${p.resolved}`);
if (bad.length) {
  console.log(bad.join("\n"));
  console.log("::error::package-lock.json has packages from sources other than registry.npmjs.org (above).");
  process.exit(1);
}
console.log("All packages come from registry.npmjs.org.");
'
