# {{project.name}} agent workflow

<!-- Written by `conductor init`; the agents read it. Yours to edit: `conductor sync` never overwrites it. -->

Roles build on the [superpowers](https://github.com/obra/superpowers) skills, enabled in `.claude/settings.json`. Superpowers supplies the *process*: brainstorm, plan, TDD, review, verify. The conductor adds three things on top:

- **Role boundaries:** who may edit what, in `{{project.policy}}`. Enforced by a hook (`conductor hook <role>`) and by CI (`conductor roles-ci`).
- **CI gates:** proof that does not rely on what an agent says about its own work. CI reports one check, `ci-ok`.
- **The conductor:** runs the whole cycle over a GitHub issue queue, in small PRs.

## Principles

1. **Small PRs, small blast radius.** A unit of work is a subtask the lead dev split, never a whole product-owner task. One behavior, a few files, one sitting to review.
2. **Roles share artifacts, never context.** Each role runs as its own Claude Code session and sees only its inputs. Under the conductor, every agent run is a fresh `claude -p` process with auto memory off, in a worktree reset to its last commit.
3. **Proof comes from CI.** A step is done when its gate is green.
4. **Nothing gets lost.** Anything outside a PR's scope becomes an inbox issue, not a bigger PR.
5. **Restrictions are mechanical.** Path rules live in `{{project.policy}}`, read by both the per-agent hook and the CI check.
6. **Agents never edit the rules.** The paths under `protected` in `{{project.policy}}` (`.github/`, `.claude/`, `.conductor/`, `conductor.toml`, `CLAUDE.md`, this file) are human-owned.

## Pipeline

| # | Step | Role | Input | Output | Gate |
|---|---|---|---|---|---|
| 1 | Triage | `product-owner` | Inbox issues, spec, references | Decisions; specs `{{project.tasks_dir}}/T-<issue>.toml` | Every criterion has a runnable `check`; scope traces to the spec |
| 2 | Split | `lead-dev` | Task, spec, architecture | One issue + spec per subtask; ADRs | Each subtask is small (see `lead-dev.md`) |
| 3 | Specify | `test-writer` | Task only | Failing tests | role paths; **red check** |
| 4 | Build | `builder` | Task + branch | Implementation commits | role paths; `ci-ok` |
| 5 | Review | `reviewer` | Task, diff, CI | Review comment; verdict | Comment-only; the conductor acts on the verdict |
| 6 | Merge | conductor | Approved, green PR | Squash-merge into `main` | `ci-ok`, not `high-risk`, at most {{budget.max_diff_lines}} counted lines |

{{#if version.file}}
**Versions.** Every PR with builder commits bumps the version in `{{version.file}}` once, semver style. The reviewer checks the class, and the conductor sends a PR without a bump back to the builder.

{{/if}}
**Rounds.** A PR is a sequence of rounds. Round 1 implements the task. When the reviewer asks for changes, each request goes to one owner: a missing or wrong test to the test writer (then the builder makes it pass), a code-only change straight to the builder. After **{{budget.max_change_rounds}}** change rounds the conductor stops and asks the human: "can not finish".

**Red check, before the builder.** Right after the test writer's first round, the conductor runs every test at the test writer's last commit (the new tests plus the code from before the task), as `[red_check]` in `conductor.toml` says. Every new test function must fail, except the tests of acceptance criteria the task marks `already_holds = true`: those pin behavior that exists already, so they must pass. A test belongs to a criterion by name (`ac17_` at the start or after `_`). Tests that do not compile count as red, but are not verified per test. If the check fails, the test writer gets the result table and {{budget.red_retries}} retry; if it still fails, the item goes to the human (`test-suspect`). A test writer that finds a criterion's behavior already exists, while the task does not mark it `already_holds`, stops with `spec-ambiguous`: only the spec may exempt a test. In later rounds the check only reports. Tasks without a builder (`kind = "tests"`) have no red check.

Task kinds decide the steps:

| `kind` | Steps | Gates |
|---|---|---|
| `feature` | test writer, builder, reviewer | red check before the builder |
| `refactor` | builder, reviewer | structural `check`; existing tests stay green |
| `tests` | test writer, reviewer | green |
| `docs` | lead dev, reviewer | green |

## The queue: GitHub issues

Every piece of work is a GitHub issue. Its **state** is its label; its **spec** is `{{project.tasks_dir}}/T-<issue>.toml` on `main` (field `issue = N` links the two).

| Label | Meaning | Set by |
|---|---|---|
| *(no state label)* | **Inbox**: new, unsorted | anyone; agents open these |
| `state:ready` | Spec on `main`, small, may be built | conductor, after triage or split |
| `state:needs-split` | Prioritized but too big | conductor, after triage or a `too-big` stop |
| `state:in-progress` | The conductor is on it | conductor |
| `state:needs-human` | Waiting for you. Answer in the issue, then **remove the label**: it goes back to triage | conductor |
| `state:epic` | Split into subtasks; closed automatically when they are all merged | conductor |
| `p0` / `p1` / `p2` | Priority: bugs and blockers first, then the current milestone, then improvements | conductor, from the product owner's decision |
| `high-risk` | Never auto-merged | you or the conductor (reviewer's call) |
| `po-clarified` | The product owner already tried to clarify it once; next time it goes to you | conductor |

**Only the conductor changes labels, closes issues and merges.** The hook blocks agents from doing any of it.

**A merged PR marks its issues done**, whoever merged it. After every merge into `main`, the `Issues on merge` workflow (running `conductor merged <PR>`) takes each issue the PR body closes (`Closes #N`, `Fixes #N`, `Resolves #N`), closes it, removes its `state:*` label, and closes its epic when that was the last open subtask. So a PR you merge by hand, such as a `high-risk` one or one over the size tripwire, ends the same way as one the conductor merged. Write `Closes #N` in your own PRs to get this.

Issues fit parallel work: each task runs on its own branch (`task/<id>`) in its own worktree, the claim is a label, and new spec files never collide because they are named after their issue number. Today the conductor runs one item at a time; running several conductors in parallel needs only an atomic claim (an assignee check), not a new design.

### Spin-off issues

Any role that notices something outside its task (a bug elsewhere, a refactor, a missing test, a wrong doc) files an inbox issue instead of widening its PR:

1. Search first: `gh issue list --state all --search "<keywords>"`. If it exists, add a comment there instead.
2. `gh issue create --title "<what is wrong, in one line>" --body "<where (file:line), evidence, why it matters>\n\nFiled-By: <role> (PR #N)"`. **No labels**: the product owner triages.
3. At most **3** new issues per run. Pick the ones that matter.


### Conductor protocol

When the prompt starts with `[conductor]`, a role ends its final message with one fenced block that the conductor parses. Its body is a single JSON object, not YAML or `key: value` lines. Without it, the conductor treats the run as `blocked` (`env-or-infra`).

````
```conductor
{"status": "done"}
```
````

| Role | `status: done` adds |
|---|---|
| test writer, builder | nothing |
| reviewer | `"verdict": "merge" \| "changes" \| "human"`, `"high_risk": bool`, `"changes": [{"owner": "test-writer" \| "builder" \| "lead-dev", "item": "..."}]`, `"details"` |
| product owner (triage) | `"decisions": [{"issue": N, "action": "ready" \| "needs-split" \| "close" \| "needs-human", "priority": "p0" \| "p1" \| "p2", "note": "..."}]` |
| lead dev (split) | `"subtasks": [N, ...]` in build order; empty when already small |

To stop: `{"status": "blocked", "reason": "<reason>", "details": "<what was tried, what is needed>"}` with a reason from the table below.

## Escape hatches (structured give-up)

Any role can stop with `status: blocked` and one of these reasons:

| Reason | Routed to |
|---|---|
| `spec-ambiguous` | Product owner (back to triage), then the human |
| `test-suspect` | The human, with the evidence. **The builder never edits a test.** |
| `too-big` | Lead dev, to split the task |
| `env-or-infra` | Human |
| `budget-exhausted` | Human, with the attempt log |

**Superpowers overrides.** `subagent-driven-development` tells its orchestrator to make "rulings, not stalls" on ambiguity. Here, spec ambiguity is never ruled on by a builder or test writer: it goes back through the routes above. The product owner may decide in triage, within the spec.


## Running a role by hand

Each role still works as a separate, fresh session from the repo root:

```bash
claude --agent product-owner                       # interview: shape a new task with you
claude --agent lead-dev "Split {{project.tasks_dir}}/T-001.toml"
claude --agent test-writer "RED for {{project.tasks_dir}}/T-007.toml"
claude --agent builder "Build {{project.tasks_dir}}/T-007.toml on PR #12"
claude --agent reviewer "Review PR #12"
```
