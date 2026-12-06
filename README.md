# conductor

`conductor` runs Claude Code agent roles over a GitHub issue queue and delivers the work as small pull requests. The roles are product owner, lead dev, test writer, builder and reviewer. Mechanical gates keep each role in line:

- a hook and a CI check enforce each role's file and command limits;
- a red check proves that new tests fail before the builder starts;
- only small, reviewed PRs with green CI are merged automatically.

The conductor itself does not depend on a language. Language packs supply the rest: test paths, manifest rules, prompt fragments and skills. There are two packs: `rust` and `typescript` (see [Packs](#packs)). The Rust pack was extracted from [Edgewit](https://github.com/viljami/edgewit), together with its history; Edgewit's full design notes are in [docs/edgewit-workflow.md](docs/edgewit-workflow.md).

## Prerequisites

On the machine that runs the conductor:

| Tool | Why |
| --- | --- |
| Python 3.11+ | `conductor` itself (standard library only) |
| `git` | worktrees for each task (`../<repo>-conductor/worktrees`) |
| [`gh`](https://cli.github.com), logged in | issues, labels, PRs, check runs and merges, through the REST API. The token needs read and write access to contents, issues and pull requests in the project repo |
| [`claude`](https://code.claude.com) (Claude Code), logged in | runs each role headless (`claude -p --agent <role>`) |
| [superpowers](https://github.com/obra/superpowers) plugin | the roles follow its skills; `conductor init` enables it in `.claude/settings.json` |
| The project's toolchain | whatever its tests and red check need, for example Rust and Docker |
| [`lean-ctx`](https://github.com/yvgude/lean-ctx) (optional) | compresses agents' shell output, which saves tokens |

Headless agents get shell access. Run the conductor in a container, VM or devcontainer that has a GitHub token for the project repo only.

## Install

```bash
uv tool install "git+https://github.com/viljami/conductor@v0.2.0"     # or: pipx install ...
conductor version
```

Use the same tag everywhere: on your machine, in `uses:` in CI and in `conductor-ref`. The repo is private, so `git` needs credentials for it (`gh auth setup-git` is enough locally), and CI needs a `CONDUCTOR_READ_TOKEN` secret. A public repo could use a reusable workflow from a private one only if that private repo allows access in its Actions settings.

## Set up a project

From the project's repository root:

```bash
conductor init --pack rust --human <your-github-login>        # or --pack typescript
```

`init` writes only the files that are missing, then runs `sync`:

| File | Owner | What |
| --- | --- | --- |
| `conductor.toml` | you | settings, seeded from the pack (see [Configuration](#configuration)) |
| `.github/roles.json` | you | role policy: protected paths, test paths, what each role may edit |
| `docs/workflow.md` | you | the workflow the agents read: pipeline, labels, protocol, escape hatches |
| `tasks/TEMPLATE.toml` | you | the task spec format |
| `.claude/settings.json` | you | enables superpowers |
| `.github/workflows/conductor.yml` | you | after any merge, closes the issues the PR closes (calls a reusable workflow) |
| `.claude/agents/*.md`, `.claude/skills/<pack skills>/` | `sync` | rendered; see [Agents and packs](#agents-and-packs) |
| `.conductor/lock.json` | `sync` | conductor version, pack, and a hash per rendered file |

Then do these by hand:

1. **Review** `conductor.toml` (the `check` command, `[version]`, `[red_check]`) and `.github/roles.json`. Keep `conductor.toml`, `.conductor/*`, `.github/*` and `.claude/*` in `protected`.
2. **CI.** Your CI must report one check named **`ci-ok`**, which fails if any gate failed. The conductor waits for it before review and before merge. Add the role check as a job, and list it in `ci-ok`'s `needs`:

   ```yaml
   roles:
     if: github.event_name == 'pull_request'
     uses: viljami/conductor/.github/workflows/roles.yml@v0.2.0
     with: { conductor-ref: v0.2.0 }
     secrets: inherit
   ```

   It checks the PR against the role policy of the base branch, so a PR cannot loosen its own rules. Rust projects can also call the pack's `check-snapshots.sh` (in `src/conductor/packs/rust/scripts/`) from their lint job; TypeScript projects can call `lint.sh` and `check-sources.sh` from `src/conductor/packs/typescript/scripts/`.
3. **Owner.** Add `.github/CODEOWNERS` with `* @<you>`.
4. **GitHub settings** for `main`: require a PR, require the `ci-ok` check, require review from code owners (with 0 required approvals), block force pushes, and allow squash merge only.
5. **Labels and issues:** `conductor setup` creates the state and priority labels and the "Conductor digest" issue, and opens an issue for every existing task. Use `--done T-002 ...` for tasks that are already merged. If tasks needed issues, merge the PR it opens before the first run.

## Use

Work enters as GitHub issues. Open an issue without labels to add it to the inbox. The product owner triages the inbox, the lead dev splits large tasks, and ready tasks are built, reviewed and merged.

```bash
conductor status                               # the queue and the next action; changes nothing
conductor run                                  # work the queue (defaults: 5 items, 50 USD)
conductor run --max-items 10 --max-usd 80
```

- **Progress** is printed to stderr, and the final digest to stdout. The digest is also posted to the "Conductor digest" issue, with a mention of you.
- **Logs** go to `../<repo>-conductor/logs/conductor.log`, which you can `tail -f`. Each agent run has its full transcript in `logs/<time>-<role>.jsonl`.
- **Stopping:** press Ctrl-C (or send SIGTERM) once to finish the current item and stop. Press it twice to stop now; the item goes back to `state:ready`. Press it three times to exit immediately. Never use `kill -9`, because the agents keep running.
- **Your turn:** issues labeled `state:needs-human` wait for you. Answer in the issue, then remove the label to send it back to triage. PRs that are `high-risk` or over the size tripwire wait for your merge.
- **One role by hand:** `claude --agent builder "Build tasks/T-7.toml on PR #12"`. The same hooks apply.

Other commands, which hooks and CI run for you:

```bash
conductor hook <role>              # PreToolUse hook in each agent file (exit 2 blocks the tool call)
conductor lean-ctx-hook            # PreToolUse hook; active only under `conductor run` with lean-ctx installed
conductor roles-ci <base> <head>   # role check over every agent commit in base..head
conductor merged <pr>              # mark the issues a merged PR closes as done
```

## Agents and packs

The agent files in `.claude/agents/` are rendered, so don't edit them. Each one is assembled from three parts:

1. a generic prompt per role ([`src/conductor/templates/agents/`](src/conductor/templates/agents/)), which works in any language;
2. the pack's fragments (`src/conductor/packs/<pack>/agents/<role>.md`), for example Cargo and insta rules;
3. your project's fragments, in `.conductor/agents/<role>.md`.

A fragment file fills named places in the template:

```markdown
<!-- slot: rules -->
- No jemalloc in any form.
<!-- slot: attack -->
- **Durability:** `kill -9` during writes, a restart during recovery.
```

Each template shows its slots as `{{> name}}` lines. A fragment for a slot the template doesn't have is an error. The renderer also adds each role's skills (from the pack, plus `[agents.<role>] skills` in `conductor.toml`) and the enforcing hooks to the front matter.

```bash
conductor sync            # re-render after changing fragments, conductor.toml or the conductor version
conductor sync --check    # in CI: exit 1 if the rendered files are out of date or edited by hand
conductor sync --force    # overwrite rendered files that were edited by hand
```

`sync` never overwrites a rendered file whose content no longer matches its hash in `.conductor/lock.json`. It reports the file instead.

A pack is a folder in `src/conductor/packs/<name>/`:

| File | What |
| --- | --- |
| `pack.toml` | skills per role, and the `conductor.toml` defaults `init` writes (check command, version file, red-check runner) |
| `roles.json` | the role policy `init` seeds: test paths, manifests, `declaration_lines`, `snapshot_write_patterns` |
| `agents/<role>.md` | prompt fragments |
| `skills/<skill>/` | skills copied into `.claude/skills/` |
| `scripts/` | CI helpers |

The role policy compares manifests by format: `Cargo.toml` (`[dev-dependencies]`), `package.json` (`devDependencies`) and `pyproject.toml` (dependency groups and `dev`/`test` extras). The red check reads test results through a runner: `cargo`, or `vitest` (run with `--reporter=tap-flat`; a test is a `it(...)`/`test(...)` call with a string literal title, and its title is its name).

### Packs

| Pack | For | Tests | Skills |
| --- | --- | --- | --- |
| `rust` | Cargo workspaces | rstest + insta, red check with `cargo` | `rust-testing` |
| `typescript` | npm workspaces: `apps/*` (backend, browser frontend such as a PlayCanvas game) and `packages/*` | Vitest (unit, integration, component, headless PlayCanvas) + Playwright (end to end), red check with `vitest` | `typescript-testing`, `typescript-code` |

Both packs carry the same pragmatic rules in their own language: DRY through small single-purpose shared packages (crates, or npm workspace packages), self-documenting code with comments that say why, test helpers in test-only packages that may have dependencies of their own (other test helpers included) but that no shipped package may depend on, not even through another package, and secrets wrapped in a redacting type so they never reach a log.

The TypeScript pack expects the root `package.json` to define `lint`, `typecheck` and `test` scripts (`conductor.toml`'s `check` runs them) and Vitest 4 or later. Playwright tests are not judged per test by the red check, so a criterion that only an end-to-end test covers is red-checked by hand. Community skills can sit next to the pack's: copy one into `.claude/skills/<name>/` and list it under `[agents.<role>] skills`. For example, [antfu/skills](https://github.com/antfu/skills)' `vitest` skill (MIT) is a good API reference for the test writer; the pack's own skills hold the rules.

## Configuration

`conductor.toml` sits at the project root. The project root is `CONDUCTOR_PROJECT` if set, otherwise the git top level of the current directory. Every key is optional. [examples/edgewit/](examples/edgewit/) has a full file, with Edgewit's fragments and its own skill.

| Key | Default | Meaning |
| --- | --- | --- |
| `[project] name` | the folder's name | the project's name in the prompts |
| `[project] pack` | none | the language pack `sync` renders with |
| `[project] human` | `*` owner in `.github/CODEOWNERS` | GitHub login the conductor mentions when it needs you |
| `[project] tasks_dir`, `workflow_doc`, `policy` | `tasks`, `docs/workflow.md`, `.github/roles.json` | where the specs, the workflow doc and the role policy live |
| `[project] home` | `../<repo>-conductor` | worktrees and logs |
| `[commands] check` | `make check` | what agents run before they finish |
| `[agents.<role>] skills` | none | extra skills for a role, from `.claude/skills/` or the pack |
| `[budget] max_items`, `max_usd` | `5`, `50` | run budget; the conductor stops between items |
| `[budget] max_change_rounds` | `2` | review rounds before "can not finish" |
| `[budget] max_diff_lines` | `300` | auto-merge size tripwire |
| `[budget] red_retries` | `1` | test-writer retries after a failed red check |
| `[size] not_counted` | `["tasks/*", "docs/*"]` | globs left out of the tripwire (tests, lockfiles, snapshots) |
| `[version] file`, `key`, `hint` | none | file and dotted key (TOML or JSON) the builder must bump; without `file`, no bump is required |
| `[red_check] runner` | `cargo` | how new tests and per-test results are read: `cargo` or `vitest` |
| `[red_check] cleanup`, `setup`, `command`, `env` | `cargo test --workspace --locked --no-fail-fast` | commands as strings or argument lists. `cleanup` runs before and after (errors ignored), `setup` stops at its first failure, and `command` runs every test |

These environment variables override the file: `CONDUCTOR_MAX_ITEMS`, `CONDUCTOR_MAX_USD`, `CONDUCTOR_MAX_CHANGE_ROUNDS`, `CONDUCTOR_MAX_DIFF_LINES`, `CONDUCTOR_RED_RETRIES` and `CONDUCTOR_HOME`. Further tuning: `CONDUCTOR_LEAN_CTX` (`auto` / `on` / `off`), `CONDUCTOR_CLAUDE_FLAGS`, and `CONDUCTOR_CI_TIMEOUT_SECONDS` / `CONDUCTOR_AGENT_TIMEOUT_SECONDS`. The role hook reads the policy of `CLAUDE_PROJECT_DIR`; `ROLES_POLICY_ROOT`, `ROLES_TARGET_REPO` and `ROLES_POLICY` override where it looks.

## Develop

```bash
python3 -m unittest discover -s tests          # unit tests (no network, no Claude)
pip install -e . && conductor version
```

| Path | What |
| --- | --- |
| `src/conductor/` | `engine.py` (pipeline), `adapters.py` (GitHub, git, Claude), `roles.py` (policy), `manifests.py`, `red_gate.py`, `config.py`, `scaffold.py` (init/sync), `cli.py` |
| `src/conductor/templates/` | generic role prompts, workflow doc, task template, Claude settings, workflow caller |
| `src/conductor/packs/` | language packs |
| `.github/workflows/roles.yml`, `issues-on-merge.yml` | reusable workflows that projects call |
| `examples/edgewit/` | Edgewit's `conductor.toml`, role policy, fragments and project skill |

## Roadmap

1. ✅ Package and `conductor.toml`.
2. ✅ Rust pack, generic prompts, `init` / `sync`, reusable workflows (v0.1.0).
3. Move Edgewit onto v0.1.0, run 3 to 5 items in shadow, then remove its in-repo copy.
4. ✅ A TypeScript pack for frontend and backend, PlayCanvas included (vitest runner, `package.json` rules) (v0.2.0). Next: try it on the next project.
5. A Python pack, so the conductor builds itself from a pinned release.
