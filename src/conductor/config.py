"""Per-project settings: `conductor.toml` at the project root, then CONDUCTOR_* environment variables.

Every value has a default, so a project without `conductor.toml` still runs; anything language- or
project-specific (the version file, the red check, size-tripwire globs) is set there. See
examples/edgewit/conductor.toml for a full file.
"""

from __future__ import annotations

import os
import shlex
import subprocess
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

CONFIG_FILE = "conductor.toml"


def project_root(start: Path | None = None) -> Path:
    """CONDUCTOR_PROJECT, else the git top level of the current directory."""
    if env := os.environ.get("CONDUCTOR_PROJECT"):
        return Path(env).resolve()
    start = start or Path.cwd()
    try:
        out = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=start, check=True,
                             capture_output=True, text=True).stdout.strip()
        return Path(out).resolve()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return start.resolve()


def _commands(value: list | None) -> list[list[str]]:
    """Commands as lists of arguments; a string is split like a shell would (no shell runs)."""
    return [shlex.split(c) if isinstance(c, str) else list(c) for c in (value or [])]


@dataclass
class RedCheck:
    """How to run every test, e2e included, at the test writer's last commit (docs/workflow.md, "Red check").

    `cleanup` runs before `setup` and after the tests (errors ignored); `setup` stops at its first failure,
    and the failure is reported with the test output. `runner` says how to read new tests and results.
    """
    runner: str = "cargo"
    command: list[str] = field(default_factory=lambda: ["cargo", "test", "--workspace", "--locked", "--no-fail-fast"])
    setup: list[list[str]] = field(default_factory=list)
    cleanup: list[list[str]] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)


@dataclass
class Settings:
    root: Path = field(default_factory=Path.cwd)
    name: str = ""  # the project's name in the agents' prompts; default: the root folder's name
    pack: str = ""  # the language pack `conductor sync` renders with (packs/<pack>/)
    check_command: str = "make check"  # what agents run before they finish (lint + unit tests)
    skills: dict[str, list[str]] = field(default_factory=dict)  # extra skills per role, beyond the pack's
    human: str = ""  # who the digest mentions; default: the owner of `*` in .github/CODEOWNERS
    tasks_dir: str = "tasks"
    workflow_doc: str = "docs/workflow.md"
    policy: str = ".github/roles.json"
    home: Path | None = None  # worktrees and logs; default: ../<repo>-conductor
    max_items: int = 5
    max_usd: float = 50.0
    max_change_rounds: int = 2
    max_diff_lines: int = 300
    red_retries: int = 1
    # Lines that do not count towards the size tripwire: tests, specs, docs, lockfiles.
    not_counted: list[str] = field(default_factory=lambda: ["tasks/*", "docs/*"])
    version_file: str = ""  # empty: no version bump is required
    version_key: str = "version"  # dotted path inside the version file, e.g. workspace.package.version
    version_hint: str = "Bump the version (\"Version bump\" in builder.md)."
    red_check: RedCheck = field(default_factory=RedCheck)

    @property
    def project_name(self) -> str:
        return self.name or self.root.name

    @property
    def conductor_home(self) -> Path:
        return self.home or self.root.parent / f"{self.root.name}-conductor"


ENV_OVERRIDES = {  # environment variable -> (setting, type); kept from the in-repo conductor
    "CONDUCTOR_MAX_ITEMS": ("max_items", int),
    "CONDUCTOR_MAX_USD": ("max_usd", float),
    "CONDUCTOR_MAX_CHANGE_ROUNDS": ("max_change_rounds", int),
    "CONDUCTOR_MAX_DIFF_LINES": ("max_diff_lines", int),
    "CONDUCTOR_RED_RETRIES": ("red_retries", int),
}


def load(root: Path | None = None, environ: dict[str, str] | None = None) -> Settings:
    root = (root or project_root()).resolve()
    environ = os.environ if environ is None else environ
    path = root / CONFIG_FILE
    data = tomllib.loads(path.read_text()) if path.exists() else {}
    project, budget, size = data.get("project", {}), data.get("budget", {}), data.get("size", {})
    version, red = data.get("version", {}), data.get("red_check", {})
    commands, agents = data.get("commands", {}), data.get("agents", {})
    defaults = Settings()
    settings = Settings(
        root=root,
        name=project.get("name", ""),
        pack=project.get("pack", ""),
        check_command=commands.get("check", defaults.check_command),
        skills={role: list(v.get("skills", [])) for role, v in agents.items() if isinstance(v, dict)},
        human=project.get("human", ""),
        tasks_dir=project.get("tasks_dir", defaults.tasks_dir).rstrip("/"),
        workflow_doc=project.get("workflow_doc", defaults.workflow_doc),
        policy=project.get("policy", defaults.policy),
        home=(root / project["home"]).resolve() if "home" in project else None,
        max_items=budget.get("max_items", defaults.max_items),
        max_usd=budget.get("max_usd", defaults.max_usd),
        max_change_rounds=budget.get("max_change_rounds", defaults.max_change_rounds),
        max_diff_lines=budget.get("max_diff_lines", defaults.max_diff_lines),
        red_retries=budget.get("red_retries", defaults.red_retries),
        not_counted=size.get("not_counted", defaults.not_counted),
        version_file=version.get("file", ""),
        version_key=version.get("key", defaults.version_key),
        version_hint=version.get("hint", defaults.version_hint),
        red_check=RedCheck(
            runner=red.get("runner", "cargo"),
            command=_commands([red["command"]])[0] if "command" in red else RedCheck().command,
            setup=_commands(red.get("setup")),
            cleanup=_commands(red.get("cleanup")),
            env=dict(red.get("env", {})),
        ),
    )
    for name, (attr, kind) in ENV_OVERRIDES.items():
        if name in environ:
            setattr(settings, attr, kind(environ[name]))
    if "CONDUCTOR_HOME" in environ:
        settings.home = Path(environ["CONDUCTOR_HOME"]).resolve()
    return settings
