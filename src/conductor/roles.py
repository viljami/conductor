"""Enforce agent role boundaries from the project's policy file (default .github/roles.json).

Usage:
  conductor hook <role>          Claude Code PreToolUse hook (reads tool call JSON on stdin; exit 2 blocks).
  conductor roles-ci <base> <head>  CI check over every commit in base..head that carries an Agent-Role trailer.

Agent commits carry the trailer `Agent-Role: <role>`. Commits without it are human commits.

Where the policy comes from:
  ROLES_POLICY         path of the policy file itself (tests, unusual layouts)
  ROLES_POLICY_ROOT    checkout whose policy applies (CI: the base branch, so a PR cannot loosen its own rules);
                       default: CLAUDE_PROJECT_DIR, else the project root. Its conductor.toml may move the file.
  ROLES_TARGET_REPO    checkout being checked (CI: the pull request); default: the policy root
"""

from __future__ import annotations

import fnmatch
import functools
import json
import os
import posixpath
import re
import subprocess
import sys
from pathlib import Path

from . import config as settings
from . import manifests


def _policy_root() -> Path:
    if env := os.environ.get("ROLES_POLICY_ROOT") or os.environ.get("CLAUDE_PROJECT_DIR"):
        return Path(env).resolve()
    return settings.project_root()


def _target_repo() -> Path:
    return Path(os.environ.get("ROLES_TARGET_REPO") or _policy_root()).resolve()


@functools.cache
def policy() -> dict:
    if env := os.environ.get("ROLES_POLICY"):
        return json.loads(Path(env).read_text())
    root = _policy_root()
    return json.loads((root / settings.load(root).policy).read_text())


EDIT_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}
# Shell commands no agent may run, whatever its role.
FORBIDDEN_COMMANDS = [
    (r"\bgit\s+push\b.*\s(--force|-f)\b", "force push"),
    (r"--no-verify\b", "skipping git hooks"),
    (r"\bgit\s+config\b", "changing git config"),
    (r"\bgh\s+pr\s+(merge|close|reopen|ready)\b", "merging, closing or readying pull requests (the conductor does)"),
    (r"\bgh\s+(label\b|pr\s+edit\b.*--(add|remove)-label|api\b.*/labels)", "changing labels"),
    # Agents may open inbox issues (`gh issue create` with a title and body) and comment, nothing more:
    # issue state, labels and priority belong to the conductor and the product owner's decisions.
    (r"\bgh\s+issue\s+(edit|close|reopen|delete|transfer|lock|unlock|pin|unpin|develop)\b", "changing issues (the conductor owns issue state)"),
    (r"\bgh\s+issue\s+create\b.*\s(--label|-l|--assignee|-a|--milestone|-m|--project|-p)\b", "labels or assignment on new issues (inbox issues are plain)"),
    (r"\bgh\s+api\b.*\s(-X|--method)[\s=]*(POST|PATCH|PUT|DELETE)\b", "writing through the GitHub API"),
    (r"\bgh\s+api\b.*\s(-f|-F|--field|--raw-field|--input)\b", "writing through the GitHub API"),
    (r"\bdocker\b.*--privileged", "privileged containers"),
    (r"\bdocker\b.*(-v|--volume)[\s=]+/:", "mounting the host root into a container"),
    (r"docker\.sock", "exposing the docker socket"),
    (r"\bdocker\b.*--(pid|ipc|uts|userns)[\s=]+host", "sharing host namespaces"),
    (r"\bdocker\b.*--(cap-add|device)\b", "extra container capabilities or devices"),
    (r"\bdocker\s+(push|login)\b", "pushing images or registry logins (CI publishes)"),
    (r"\bnc\b.*\s-[a-zA-Z]*[ec]\b", "nc with command execution"),
]
AGENT_ROLE_LINE = re.compile(r"^Agent-Role:\s*(\S+)\s*$", re.MULTILINE)
SHELL_SPLIT = re.compile(r"\s*(?:&&|\|\||;|\||\n)\s*")


def expand(patterns: list[str]) -> list[str]:
    out: list[str] = []
    for pattern in patterns:
        out.extend(policy()["test_paths"] if pattern == "@tests" else [pattern])
    return out


def matches(path: str, patterns: list[str]) -> bool:
    return any(fnmatch.fnmatchcase(path, p) for p in expand(patterns))


def check_path(role: str, path: str) -> tuple[bool, str]:
    """Return (allowed, how).

    `how` is 'full', 'declarations', 'dev-deps-only' or 'no-dev-deps' when allowed, else a reason.
    The last three are partial permissions that CI checks on the actual diff.
    """
    rules = policy()["roles"].get(role)
    if rules is None:
        return False, f"unknown role '{role}'"
    if matches(path, policy()["secret_paths"]):
        return False, f"'{path}' looks like a secret file; secrets never go into the repo"
    if matches(path, policy()["protected"]):
        return False, f"'{path}' is human-owned (protected)"
    if matches(path, rules.get("deny", [])):
        return False, f"role '{role}' may not modify '{path}'"
    if matches(path, rules.get("no_dev_dependencies", [])):
        return True, "no-dev-deps"
    if matches(path, rules.get("allow", [])):
        return True, "full"
    if matches(path, rules.get("declarations_only", [])):
        return True, "declarations"
    if matches(path, rules.get("dev_dependencies_only", [])):
        return True, "dev-deps-only"
    return False, f"role '{role}' may not modify '{path}'"


def block(message: str) -> None:
    print(f"BLOCKED by role policy: {message}. If this blocks the task, stop with status: blocked.", file=sys.stderr)
    sys.exit(2)


def hook(role: str) -> None:
    call = json.load(sys.stdin)
    repo = _target_repo()
    tool, args = call.get("tool_name", ""), call.get("tool_input", {})
    if tool in EDIT_TOOLS:
        raw = args.get("file_path") or args.get("notebook_path") or ""
        target = Path(raw if os.path.isabs(raw) else repo / raw).resolve()
        if not target.is_relative_to(repo):
            if target.is_relative_to(Path("/tmp")):
                return  # scratch files outside the repository are fine
            block(f"'{raw}' is outside the repository")
        allowed, reason = check_path(role, target.relative_to(repo).as_posix())
        if not allowed:
            block(reason)
    elif tool == "Bash":
        command = args.get("command", "")
        for pattern, what in FORBIDDEN_COMMANDS:
            if re.search(pattern, command):
                block(what)
        # Writing or force-passing snapshots changes test expectations: only roles with
        # "may_record_snapshots" (the test writer) may do it. The patterns come from the language pack.
        if (any(re.search(p, command) for p in policy().get("snapshot_write_patterns", []))
                and not policy()["roles"][role].get("may_record_snapshots")):
            block(f"role '{role}' may not write or accept snapshots (they are test expectations)")
        if re.search(r"\bgit\s+(commit|push)\b", command) and not policy()["roles"][role].get("allow"):
            block(f"role '{role}' does not commit; report through the PR instead")
        if re.search(r"\bgit\s+commit\b", command) and f"Agent-Role: {role}" not in command:
            block(f"commit message must include the trailer 'Agent-Role: {role}'")
        if auto_allowed(role, command):
            print(json.dumps({"hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "allow",
                "permissionDecisionReason": f"allowed for role '{role}' by the role policy",
            }}))


def auto_allowed(role: str, command: str) -> bool:
    """True if every segment of the command starts with one of the role's auto-allowed commands."""
    prefixes = policy()["roles"][role].get("auto_allow_commands", [])
    if not prefixes or "$(" in command or "`" in command:
        return False
    segments = [s for s in SHELL_SPLIT.split(command.strip()) if s]
    return all(any(s == p or s.startswith(p + " ") for p in prefixes) for s in segments)


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=_target_repo(), check=True, capture_output=True, text=True).stdout


def declaration_only_change(commit: str, path: str) -> bool:
    diff = git("diff", "-U0", f"{commit}^", commit, "--", path)
    changed = [line[1:].strip() for line in diff.splitlines()
               if line[:1] in "+-" and not line.startswith(("+++", "---"))]
    return all(line in {"", *policy().get("declaration_lines", [])} for line in changed)


def manifest_at(commit: str, path: str) -> dict:
    try:
        return manifests.parse(path, git("show", f"{commit}:{path}"))
    except subprocess.CalledProcessError:
        return {}  # file does not exist at that commit


def manifest_change_ok(commit: str, path: str, how: str) -> bool:
    before_dev, before_rest = manifests.split(path, manifest_at(f"{commit}^", path))
    after_dev, after_rest = manifests.split(path, manifest_at(commit, path))
    if how == "dev-deps-only":
        return before_rest == after_rest
    return before_dev == after_dev


def test_crates_in_shipped_dependencies(commit: str, path: str) -> list[str]:
    """Test-only crates (test paths such as <name>-testkit-*) that a Cargo.toml lists outside [dev-dependencies].

    Test crates skip the security gates for shipped code, so a regular dependency on one would ship
    unchecked code. `{ workspace = true }` is resolved through the root [workspace.dependencies].
    """
    if matches(path, policy()["test_paths"]):
        return []  # a test crate may depend on another test crate
    workspace = manifest_at(commit, "Cargo.toml").get("workspace", {}).get("dependencies", {})
    found = []
    for name, spec in manifests.cargo_shipped_dependencies(manifest_at(commit, path)).items():
        base = posixpath.dirname(path)
        if isinstance(spec, dict) and spec.get("workspace"):
            spec, base = workspace.get(name, {}), ""
        dep_path = spec.get("path") if isinstance(spec, dict) else None
        if dep_path and matches(posixpath.normpath(posixpath.join(base, dep_path, "Cargo.toml")), policy()["test_paths"]):
            found.append(name)
    return found


def test_packages_in_shipped_dependencies(commit: str, path: str) -> list[str]:
    """Test-only npm packages (a package.json under a test path, such as packages/testkit-*) that a package.json
    lists outside devDependencies. Matched by package name, which is how workspaces resolve `*`, `workspace:*`
    and plain versions alike, and by path for `file:` and `link:` specs."""
    if matches(path, policy()["test_paths"]):
        return []  # a test package may depend on another test package
    test_manifests = [p for p in git("ls-tree", "-r", "--name-only", commit).split()
                      if posixpath.basename(p) == "package.json" and matches(p, policy()["test_paths"])]
    test_names = {manifest_at(commit, p).get("name") for p in test_manifests}
    found = []
    for name, spec in manifests.npm_shipped_dependencies(manifest_at(commit, path)).items():
        local = spec.split(":", 1)[1] if isinstance(spec, str) and spec.startswith(("file:", "link:")) else None
        target = posixpath.normpath(posixpath.join(posixpath.dirname(path), local, "package.json")) if local else None
        if name in test_names or (target and matches(target, policy()["test_paths"])):
            found.append(name)
    return found


def ci(base: str, head: str) -> None:
    errors: list[str] = []
    for commit in git("rev-list", "--reverse", "--no-merges", f"{base}..{head}").split():
        short = commit[:8]
        # Read "Agent-Role:" from any line of the message, not only git's trailer block: a blank
        # line before other trailers would otherwise hide the role and make the commit look human.
        roles = set(AGENT_ROLE_LINE.findall(git("log", "-1", "--format=%B", commit)))
        if len(roles) > 1:
            errors.append(f"{short}: more than one Agent-Role ({', '.join(sorted(roles))})")
            continue
        if not roles:
            continue
        role = roles.pop()
        for path in git("diff", "--name-only", f"{commit}^", commit).split():
            allowed, how = check_path(role, path)
            if not allowed:
                errors.append(f"{short} ({role}): {how}")
            elif how == "declarations" and not declaration_only_change(commit, path):
                lines = ", ".join(f"'{line}'" for line in policy().get("declaration_lines", []))
                errors.append(f"{short} ({role}): '{path}' may only gain or lose the lines {lines}")
            elif how in ("dev-deps-only", "no-dev-deps") and not manifests.supported(path):
                errors.append(f"{short} ({role}): '{path}' is listed as a manifest, but its format is unknown")
            elif how == "dev-deps-only" and not manifest_change_ok(commit, path, how):
                errors.append(f"{short} ({role}): '{path}' may only change its test-only dependencies")
            elif how == "no-dev-deps" and not manifest_change_ok(commit, path, how):
                errors.append(f"{short} ({role}): '{path}' must not change its test-only dependencies (they shape the locked tests)")
            if allowed and posixpath.basename(path) == "Cargo.toml":
                for name in test_crates_in_shipped_dependencies(commit, path):
                    errors.append(f"{short} ({role}): '{path}' lists test-only crate '{name}' outside [dev-dependencies]")
            if allowed and posixpath.basename(path) == "package.json":
                for name in test_packages_in_shipped_dependencies(commit, path):
                    errors.append(f"{short} ({role}): '{path}' lists test-only package '{name}' outside devDependencies")
    for error in errors:
        print(f"::error::{error}")
    if errors:
        sys.exit(1)
    print("Role boundaries respected.")
