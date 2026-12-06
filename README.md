# conductor

`conductor` runs Claude Code agent roles over a GitHub issue queue and delivers the work as small pull requests. The roles are product owner, lead dev, test writer, builder and reviewer. Mechanical gates keep each role in line:

- a hook and a CI check enforce each role's file and command limits;
- a red check proves that new tests fail before the builder starts;
- only small, reviewed PRs with green CI are merged automatically.

It was extracted from [Edgewit](https://github.com/viljami/edgewit), together with its history. [docs/workflow.md](docs/workflow.md) has the full design: roles, labels, gates and the agent protocol.

> **Status: phase 1.** The engine is a package with a `conductor` command, and project settings live in `conductor.toml`. The agent prompts and role policy are still Edgewit's (Rust). You copy them into a project by hand, and `conductor init` / `sync` will do it later. See [Roadmap](#roadmap).

## Prerequisites

On the machine that runs the conductor:

| Tool | Why |
| --- | --- |
| Python 3.11+ | `conductor` itself (standard library only) |
| `git` | worktrees for each task (`../<repo>-conductor/worktrees`) |
| [`gh`](https://cli.github.com), logged in | issues, labels, PRs, check runs and merges, through the REST API. The token needs read and write access to contents, issues and pull requests in the project repo |
| [`claude`](https://code.claude.com) (Claude Code), logged in | runs each role headless (`claude -p --agent <role>`) |
| [superpowers](https://github.com/obra/superpowers) plugin | the roles follow its skills; `templates/claude/settings.json` enables it |
| The project's own toolchain | whatever the red check and the agents build with. For Edgewit, Rust and Docker |
| [`lean-ctx`](https://github.com/yvgude/lean-ctx) (optional) | compresses agents' shell output, which saves tokens |

Headless agents get shell access. Run the conductor in a container, VM or devcontainer that has a GitHub token for the project repo only.

## Install

```bash
uv tool install "git+https://github.com/viljami/conductor@<tag-or-commit>"
# or: pipx install "git+https://github.com/viljami/conductor@<tag-or-commit>"
conductor version
```

Pin a tag or commit, and use the same pin wherever the project's CI installs it. The repo is private, so `git` needs credentials for it (`gh auth setup-git` is enough locally).

## Set up a project

Run these steps once, from the project's repository root.

1. **Settings.** Copy [`examples/edgewit/conductor.toml`](examples/edgewit/conductor.toml) to `conductor.toml` and edit it (see [Configuration](#configuration)). At minimum, set `human`, `[version]` and `[red_check]` for your stack.
2. **Role policy.** Copy [`examples/edgewit/roles.json`](examples/edgewit/roles.json) to `.github/roles.json`. Adapt `test_paths`, each role's `allow` / `deny`, and `protected`. Keep `conductor.toml`, `.github/*` and `.claude/*` in `protected`.
3. **Agents and Claude settings.** Copy `templates/agents/*.md` to `.claude/agents/` and `templates/claude/settings.json` to `.claude/settings.json`. Rewrite the project-specific parts of the prompts. Leave the `hooks:` blocks as they are: they call `conductor hook <role>` and `conductor lean-ctx-hook`.
4. **Skills.** For a Rust project, copy `packs/rust/skills/rust-testing` to `.claude/skills/`, and `packs/rust/scripts/*.sh` to wherever your CI calls them.
5. **Tasks.** Copy `templates/tasks/TEMPLATE.toml` to `tasks/`. Specs are named `tasks/T-<issue>.toml`.
6. **Owner.** Add `.github/CODEOWNERS` with `* @<you>`. The digest mentions this person unless `human` is set.
7. **CI.** Your CI must report one check run named **`ci-ok`**, which fails if any gate failed. The conductor waits for it before review and before merge. Also add the role check, which runs the policy from the base branch:

   ```yaml
   roles:
     if: github.event_name == 'pull_request'
     runs-on: ubuntu-latest
     steps:
       - uses: actions/checkout@v4
         with: { ref: "${{ github.base_ref }}", path: policy }
       - uses: actions/checkout@v4
         with: { ref: "${{ github.event.pull_request.head.sha }}", path: pr, fetch-depth: 0 }
       - run: pipx install "git+https://github.com/viljami/conductor@<tag-or-commit>"
       - env: { ROLES_POLICY_ROOT: policy, ROLES_TARGET_REPO: pr }
         run: conductor roles-ci "${{ github.event.pull_request.base.sha }}" "${{ github.event.pull_request.head.sha }}"
   ```

   Copy `templates/workflows/issues-on-merge.yml` too. After any merge, including a merge by hand, it closes the issues the PR body closes (`Closes #N`). While this repo is private, both installs need a read token (`CONDUCTOR_READ_TOKEN`).
8. **GitHub settings** for `main`: require a PR, require the `ci-ok` check, require review from code owners (with 0 required approvals), block force pushes, and allow squash merge only. See "GitHub settings" in docs/workflow.md.
9. **Labels and issues.** Run:

   ```bash
   conductor setup                 # state/priority labels, the "Conductor digest" issue, an issue per existing task
   conductor setup --done T-002    # same, marking tasks that are already merged
   ```

   If existing tasks have no issue yet, it opens a PR that links each spec to its issue. Merge that PR before the first run.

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

## Configuration

`conductor.toml` sits at the project root. The project root is `CONDUCTOR_PROJECT` if set, otherwise the git top level of the current directory. Every key is optional.

| Key | Default | Meaning |
| --- | --- | --- |
| `[project] human` | `*` owner in `.github/CODEOWNERS` | GitHub login the conductor mentions when it needs you |
| `[project] tasks_dir` | `tasks` | where `T-<issue>.toml` specs live |
| `[project] workflow_doc` | `docs/workflow.md` | the doc agents are pointed to for the protocol |
| `[project] policy` | `.github/roles.json` | the role policy |
| `[project] home` | `../<repo>-conductor` | worktrees and logs |
| `[budget] max_items`, `max_usd` | `5`, `50` | run budget; the conductor stops between items |
| `[budget] max_change_rounds` | `2` | review rounds before "can not finish" |
| `[budget] max_diff_lines` | `300` | auto-merge size tripwire |
| `[budget] red_retries` | `1` | test-writer retries after a failed red check |
| `[size] not_counted` | `["tasks/*", "docs/*"]` | globs left out of the tripwire (tests, lockfiles, snapshots) |
| `[version] file`, `key` | none | file and dotted key (TOML or JSON) the builder must bump; no `file` means no bump is required |
| `[version] hint` | generic | what the builder is told when the bump is missing |
| `[red_check] runner` | `cargo` | how new tests and per-test results are read |
| `[red_check] cleanup`, `setup`, `command`, `env` | `cargo test --workspace --locked --no-fail-fast` | commands as strings or argument lists. `cleanup` runs before and after (errors ignored), `setup` stops at its first failure, and `command` runs every test |

These environment variables override the file: `CONDUCTOR_MAX_ITEMS`, `CONDUCTOR_MAX_USD`, `CONDUCTOR_MAX_CHANGE_ROUNDS`, `CONDUCTOR_MAX_DIFF_LINES`, `CONDUCTOR_RED_RETRIES` and `CONDUCTOR_HOME`. Further tuning: `CONDUCTOR_LEAN_CTX` (`auto` / `on` / `off`), `CONDUCTOR_CLAUDE_FLAGS`, and `CONDUCTOR_CI_TIMEOUT_SECONDS` / `CONDUCTOR_AGENT_TIMEOUT_SECONDS`.

The role hook reads the policy of `CLAUDE_PROJECT_DIR`. `ROLES_POLICY_ROOT` and `ROLES_TARGET_REPO` let CI check a PR against the base branch's policy, and `ROLES_POLICY` points to a policy file directly.

## Develop

```bash
python3 -m unittest discover -s tests          # unit tests (no network, no Claude)
pip install -e . && conductor version
```

| Path | What |
| --- | --- |
| `src/conductor/` | `engine.py` (pipeline), `adapters.py` (GitHub, git, Claude), `roles.py` (policy), `red_gate.py`, `config.py`, `cli.py` |
| `packs/rust/` | Rust lint, snapshot and source checks, and the `rust-testing` skill |
| `templates/` | agent prompts, task template, workflows and Claude settings (Edgewit-flavored for now) |
| `examples/edgewit/` | Edgewit's `conductor.toml` and role policy |

## Roadmap

1. Package and `conductor.toml` (this version).
2. Move the Rust rules out of `roles.py` and the prompts into `packs/rust/`; add `conductor init --pack <lang>` and `conductor sync`; reusable workflows; tag v0.1.0.
3. Move Edgewit onto the pinned tool, then remove its in-repo copy.
4. A TypeScript + PlayCanvas pack.
5. A Python pack, so the conductor builds itself from a pinned release.
