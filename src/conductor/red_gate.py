"""Red check: before the builder starts, the test writer's new tests must fail against the code they describe.

The conductor runs it after the first test-writer step of a feature (docs/workflow.md, "Red check"). At the test
writer's last commit (new tests + the code from before the task) it builds the image and runs every test, e2e
included, with --no-fail-fast. Each test function added since <base> must FAIL, except the tests of acceptance
criteria the task marks `already_holds = true`: those pin behavior that exists already, so they must PASS.
A test belongs to criterion AC17 when its name contains `ac17_` at the start or after `_` (`t001_ac17_...`).
Added functions that never show up in the results are helpers or fixtures and are ignored.
How the suite runs comes from `[red_check]` in conductor.toml; how new tests and results are read
comes from the runner (`cargo` or `vitest`).
"""

from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .config import RedCheck
from .roles import matches


@dataclass(frozen=True)
class Runner:
    """How to read one language's test runner: new test functions in a diff, and per-test results."""
    test_suffix: tuple[str, ...]
    function: re.Pattern  # matches an added line ("+...") that defines a test; group "name" = its name
    result: re.Pattern  # one result line; groups "name", "outcome" and optionally "skipped" (set: did not run)
    outcomes: dict[str, str]  # the runner's outcome words -> "ok", "FAILED" or "ignored"
    separator: str  # between the parts of a result's full name (module path, suite, test)

    def results(self, log: str) -> list[tuple[str, str]]:
        return [(m["name"].strip(), "ignored" if m.groupdict().get("skipped") else self.outcomes[m["outcome"]])
                for m in self.result.finditer(log)]


RUNNERS = {
    "cargo": Runner(
        test_suffix=(".rs",),
        function=re.compile(r"^\+\s*(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?fn\s+(?P<name>\w+)"),
        result=re.compile(r"^test (?P<name>\S+) \.\.\. (?P<outcome>ok|FAILED|ignored)", re.MULTILINE),
        outcomes={"ok": "ok", "FAILED": "FAILED", "ignored": "ignored"},
        separator="::",
    ),
    # Vitest with `--reporter=tap-flat`: one line per test, "ok 3 - src/a.test.ts > suite > ac1_title # time=1ms",
    # "not ok 4 - ..." for a failure, and a "# SKIP" or "# TODO" directive for a test that did not run.
    # A test is `it("title", ...)` or `test("title", ...)`, with modifiers such as `.concurrent`; its name is the title.
    "vitest": Runner(
        test_suffix=(".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs"),
        function=re.compile(r"^\+\s*(?:it|test)(?:\.(?:only|skip|todo|concurrent|sequential|fails))*\s*\(\s*"
                            r"(?P<q>[\"'`])(?P<name>(?:(?!(?P=q)).)+)(?P=q)"),
        result=re.compile(r"^(?P<outcome>not ok|ok) \d+ - (?P<name>.+?)"
                          r"(?: # (?P<skipped>SKIP|TODO)\b.*| # time=\S+)?$", re.MULTILINE),
        outcomes={"ok": "ok", "not ok": "FAILED"},
        separator=" > ",
    ),
}

# Kept for callers of the in-repo version.
FN, RESULT = RUNNERS["cargo"].function, RUNNERS["cargo"].result


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


def new_test_functions(cwd: Path, base: str, red: str, test_paths: list[str], runner: Runner = RUNNERS["cargo"]) -> set[str]:
    names: set[str] = set()
    for path in git(cwd, "diff", "--name-only", base, red).split():
        if matches(path, test_paths) and path.endswith(runner.test_suffix):
            diff = git(cwd, "diff", "-U0", base, red, "--", path)
            names.update(m.group("name") for line in diff.splitlines() if (m := runner.function.match(line)))
    return names


def already_holds(task: dict) -> list[str]:
    """Lower-case ids of the criteria whose behavior exists before the task is built."""
    return [a["id"].lower() for a in task.get("acceptance", []) if a.get("already_holds")]


def judge(new: set[str], log: str, exit_code: int, held: list[str],
          runner: Runner = RUNNERS["cargo"]) -> tuple[list[str], str]:
    """Problems (empty when every new test behaves as required) and a Markdown table of the new tests."""
    results = runner.results(log)
    sep = re.escape(runner.separator)
    rows, problems = [], []
    for name in sorted(new):
        outcomes = {outcome for test, outcome in results if re.search(rf"(^|{sep}){re.escape(name)}($|{sep})", test)}
        if not outcomes:
            continue
        pins = any(re.search(rf"(^|_){re.escape(ac)}_", name) for ac in held)
        good = outcomes == {"ok" if pins else "FAILED"}
        if not good:
            problems.append(f"`{name}` is skipped: every new test must run" if "ignored" in outcomes
                            else f"`{name}` must pass: its criterion is marked `already_holds`" if pins
                            else f"`{name}` passes before the implementation, so it catches nothing")
        rows.append(f"| `{name}` | {'already holds' if pins else 'new'} | {', '.join(sorted(outcomes))} | {'✅' if good else '❌'} |")
    lines = ["| new test | behavior | result | as required |", "|---|---|---|---|", *rows]
    if not results:
        if exit_code == 0:
            problems.append("no test ran")
        lines.append("\nNo test results: the tests do not compile against the code before the task "
                     "(normal when the API is new). Red, but not verified per test.")
    elif not rows and exit_code == 0:
        problems.append("no new test found, and every test passes")
    return problems, "\n".join(lines)


def run_suite(cwd: Path, spec: RedCheck) -> tuple[str, int]:
    """Runs `cleanup`, `setup`, the test command and `cleanup` again. Returns the log and the tests' exit code."""
    def sh(cmd: list[str], env: dict | None = None) -> subprocess.CompletedProcess:
        return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, env=env)

    for cmd in spec.cleanup:
        sh(cmd)
    note = ""
    for cmd in spec.setup:
        step = sh(cmd)
        if step.returncode != 0:
            note = f"`{' '.join(cmd)}` failed:\n{step.stderr[-2000:]}\n"
            break
    try:
        tests = sh(spec.command, env={**os.environ, **spec.env})
    finally:
        for cmd in spec.cleanup:
            sh(cmd)
    return note + tests.stdout + tests.stderr, tests.returncode


def check(cwd: Path, base: str, task: dict, spec: RedCheck, test_paths: list[str]) -> tuple[list[str], str]:
    """Runs the red check on the worktree's HEAD against the tests added since `base`."""
    runner = RUNNERS[spec.runner]
    red = git(cwd, "rev-parse", "HEAD").strip()
    log, exit_code = run_suite(cwd, spec)
    return judge(new_test_functions(cwd, base, red, test_paths, runner), log, exit_code, already_holds(task), runner)
