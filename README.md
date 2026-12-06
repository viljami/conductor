# conductor

Runs Claude Code agent roles (product owner, lead dev, test writer, builder, reviewer) over a GitHub issue
queue, in small PRs, behind mechanical gates: per-role path rules enforced by a hook and by CI, a red check
that new tests fail before the build, and auto-merge only for small, reviewed, green PRs.

Extracted from [Edgewit](https://github.com/viljami/edgewit) with its history. The full design is in
[docs/workflow.md](docs/workflow.md), still written for Edgewit while the language packs are split out.

## Status

Phase 1 of the extraction: the engine is a package with a `conductor` CLI, and every Edgewit-specific
constant is a setting in `conductor.toml`. `conductor status` against Edgewit prints the same queue as
Edgewit's in-repo `make conductor-status`. Edgewit itself is unchanged and still runs its own copy.

| Phase | What | State |
| --- | --- | --- |
| 1 | Package + CLI; Edgewit constants into `conductor.toml` | this PR |
| 2 | Rust pack split out of `roles.py` and the agent prompts; `conductor init` / `sync`; reusable workflows; tag v0.1.0 | next |
| 3 | Edgewit on the pinned tool, in shadow, for 3 to 5 items; then remove its copy | |
| 4 | TypeScript + PlayCanvas pack, with the next project | |
| 5 | Python pack; the conductor builds itself from a pinned release | |

## Install

```bash
uv tool install "git+https://github.com/viljami/conductor@<tag>"   # or: pipx install ...
conductor version
```

It needs Python 3.11+, `git`, `gh` (authenticated) and `claude`, plus whatever the project's red check runs
(Edgewit: Rust and Docker). Run it in a container or VM with a token for the one repository; see
"Where to run it" in docs/workflow.md.

## Commands

Run from the project's checkout (or set `CONDUCTOR_PROJECT`):

```bash
conductor status                       # the queue and the next action; changes nothing
conductor run --max-items 10 --max-usd 80
conductor setup [--done T-002 ...]     # one time: labels, digest issue, issues for existing tasks
conductor merged <PR>                  # run by CI after any merge
conductor hook <role>                  # PreToolUse hook in each agent file
conductor lean-ctx-hook                # PreToolUse hook: compress agents' shell output under the conductor
conductor roles-ci <base> <head>       # CI role-boundary check
```

## Configuration

`conductor.toml` at the project root. Every key has a default; see
[examples/edgewit/conductor.toml](examples/edgewit/conductor.toml) for a full file. `CONDUCTOR_*` environment
variables (`CONDUCTOR_MAX_ITEMS`, `CONDUCTOR_MAX_USD`, `CONDUCTOR_MAX_CHANGE_ROUNDS`, `CONDUCTOR_MAX_DIFF_LINES`,
`CONDUCTOR_RED_RETRIES`, `CONDUCTOR_HOME`) override it.

| Section | Keys |
| --- | --- |
| `[project]` | `human` (default: `*` owner in `.github/CODEOWNERS`), `tasks_dir`, `workflow_doc`, `policy` (the role policy, default `.github/roles.json`), `home` |
| `[budget]` | `max_items`, `max_usd`, `max_change_rounds`, `max_diff_lines`, `red_retries` |
| `[size]` | `not_counted`: globs left out of the auto-merge size tripwire |
| `[version]` | `file`, `key` (dotted, TOML or JSON), `hint`; no `file` means no version bump is required |
| `[red_check]` | `runner` (`cargo` today), `cleanup`, `setup`, `command`, `env` |

List `conductor.toml` under `protected` in the role policy: it decides where that policy lives.

The role hook reads the policy from `CLAUDE_PROJECT_DIR`. In CI, set `ROLES_POLICY_ROOT` to a checkout of the
base branch and `ROLES_TARGET_REPO` to the PR checkout, so a PR cannot loosen its own rules.

## Layout

| Path | What |
| --- | --- |
| `src/conductor/` | Engine (`engine.py`), GitHub/git/Claude adapters, role policy (`roles.py`), red check, settings, CLI |
| `packs/rust/` | Rust tooling (lint, snapshot and source checks) and the `rust-testing` skill |
| `templates/` | Agent prompts, task template, workflows and Claude settings, still Edgewit-flavored until phase 2 |
| `examples/edgewit/` | Edgewit's `conductor.toml` and role policy |
| `tests/` | Unit tests: `python3 -m unittest discover -s tests` |
