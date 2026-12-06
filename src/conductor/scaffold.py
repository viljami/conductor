"""`conductor init` and `conductor sync`: put the agents, skills and starting files into a project.

Agent prompts are rendered, not copied: a generic template per role (templates/agents/<role>.md), with
`{{> slot}}` places filled first from the language pack (packs/<pack>/agents/<role>.md) and then from the
project (.conductor/agents/<role>.md). Fragment files are split into slots by `<!-- slot: name -->` lines.
`{{a.b}}` inserts a setting; `{{#if a.b}} ... {{/if}}` keeps its lines only when the setting is non-empty.
The front matter gets the role's skills and the hooks that enforce the role, so they cannot be left out.

`sync` records what it wrote in .conductor/lock.json (conductor version, pack, and a hash per file). A file
whose content no longer matches its recorded hash was edited by hand: `sync` leaves it and says so, unless
--force. Edit the fragments in .conductor/agents/ instead, then sync again.
"""

from __future__ import annotations

import hashlib
import json
import re
import tomllib
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path

from . import __version__
from .config import Settings

ROLES = ["product-owner", "lead-dev", "test-writer", "builder", "reviewer"]
LOCK = ".conductor/lock.json"
SLOT_MARK = re.compile(r"^<!-- slot: ([\w-]+) -->\s*$", re.MULTILINE)
SLOT = re.compile(r"\{\{> ([\w-]+)\}\}")
VAR = re.compile(r"\{\{([\w.]+)\}\}")
IF_BLOCK = re.compile(r"^\{\{#if ([\w.]+)\}\}\n(.*?)^\{\{/if\}\}\n", re.MULTILINE | re.DOTALL)
HOOKS = """hooks:
  PreToolUse:
    - matcher: "Write|Edit|MultiEdit|NotebookEdit|Bash"
      hooks:
        - type: command
          command: conductor hook {role}
    - matcher: "Bash"
      hooks:
        - type: command
          command: conductor lean-ctx-hook
"""


class ScaffoldError(Exception):
    pass


def package_dir(*parts: str) -> Path:
    return Path(str(resources.files("conductor").joinpath(*parts)))


def packs() -> list[str]:
    return sorted(p.name for p in package_dir("packs").iterdir() if (p / "pack.toml").exists())


def load_pack(name: str) -> dict:
    path = package_dir("packs", name, "pack.toml")
    if not path.exists():
        raise ScaffoldError(f"unknown pack {name!r} (known: {', '.join(packs())})")
    return tomllib.loads(path.read_text())


def parse_fragments(text: str, source: str) -> dict[str, str]:
    """Slot name -> text, from a fragment file of `<!-- slot: name -->` sections."""
    parts = SLOT_MARK.split(text)
    if parts[0].strip():
        raise ScaffoldError(f"{source}: text before the first `<!-- slot: name -->` line")
    return {parts[i]: parts[i + 1].strip("\n") for i in range(1, len(parts), 2)}


def variables(settings: Settings) -> dict[str, str]:
    return {
        "project.name": settings.project_name,
        "project.human": settings.human,
        "project.tasks_dir": settings.tasks_dir,
        "project.workflow_doc": settings.workflow_doc,
        "project.policy": settings.policy,
        "commands.check": settings.check_command,
        "version.file": settings.version_file,
        "version.key": settings.version_key,
        "budget.max_diff_lines": str(settings.max_diff_lines),
        "budget.max_change_rounds": str(settings.max_change_rounds),
        "budget.red_retries": str(settings.red_retries),
    }


def render(template: str, values: dict[str, str], slots: dict[str, str], source: str) -> str:
    """Fill a template: conditionals, then slots, then variables. Unknown names are errors."""
    def condition(match: re.Match) -> str:
        if match.group(1) not in values:
            raise ScaffoldError(f"{source}: unknown setting {match.group(1)!r} in {{{{#if}}}}")
        return match.group(2) if values[match.group(1)] else ""

    unknown = set(slots) - set(SLOT.findall(template))  # a slot inside a dropped {{#if}} is still known
    text = IF_BLOCK.sub(condition, template)
    if unknown:
        raise ScaffoldError(f"{source}: fragments for slots the template does not have: {', '.join(sorted(unknown))}")
    lines = []
    for line in text.split("\n"):
        whole = SLOT.fullmatch(line.strip())
        if whole:
            if slots.get(whole.group(1)):
                lines.append(slots[whole.group(1)])
            continue  # an empty slot on its own line leaves no blank line behind
        lines.append(SLOT.sub(lambda m: slots.get(m.group(1), ""), line))
    text = "\n".join(lines)

    def variable(match: re.Match) -> str:
        if match.group(1) not in values:
            raise ScaffoldError(f"{source}: unknown setting {{{{{match.group(1)}}}}}")
        return values[match.group(1)]

    return VAR.sub(variable, text)


@dataclass
class Plan:
    """What sync would write: path (relative to the project) -> content."""
    files: dict[str, bytes] = field(default_factory=dict)


def role_skills(settings: Settings, pack: dict, role: str) -> list[str]:
    return list(dict.fromkeys([*pack.get("agents", {}).get(role, []), *settings.skills.get(role, [])]))


def render_agent(settings: Settings, pack: dict, role: str) -> str:
    template = package_dir("templates", "agents", f"{role}.md").read_text()
    slots: dict[str, list[str]] = {}
    for source in (package_dir("packs", settings.pack, "agents", f"{role}.md"),
                   settings.root / ".conductor" / "agents" / f"{role}.md"):
        if source.exists():
            for name, text in parse_fragments(source.read_text(), str(source)).items():
                slots.setdefault(name, []).append(text)
    body = render(template, variables(settings), {k: "\n".join(v) for k, v in slots.items()}, f"agent {role}")
    if not body.startswith("---\n"):
        raise ScaffoldError(f"template for {role} has no front matter")
    front, rest = body[4:].split("\n---\n", 1)
    skills = role_skills(settings, pack, role)
    front += "\n" + ("skills:\n" + "".join(f"  - {s}\n" for s in skills) if skills else "") + HOOKS.format(role=role)
    notice = (f"<!-- Rendered by conductor {__version__} (pack: {settings.pack}). Do not edit: change "
              f".conductor/agents/{role}.md or conductor.toml, then run `conductor sync`. -->\n")
    return f"---\n{front.rstrip()}\n---\n{notice}{rest}"


def plan_sync(settings: Settings) -> Plan:
    if not settings.pack:
        raise ScaffoldError("set [project] pack in conductor.toml (or run `conductor init --pack <name>`)")
    pack = load_pack(settings.pack)
    plan = Plan()
    for role in ROLES:
        plan.files[f".claude/agents/{role}.md"] = render_agent(settings, pack, role).encode()
    wanted = {s for role in ROLES for s in role_skills(settings, pack, role)}
    for skill in sorted(wanted):
        src = package_dir("packs", settings.pack, "skills", skill)
        if not src.is_dir():
            if (settings.root / ".claude" / "skills" / skill).is_dir():
                continue  # the project's own skill
            raise ScaffoldError(f"skill {skill!r} is neither in pack {settings.pack!r} nor in .claude/skills/")
        for path in sorted(p for p in src.rglob("*") if p.is_file()):
            plan.files[f".claude/skills/{skill}/{path.relative_to(src).as_posix()}"] = path.read_bytes()
    return plan


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass
class SyncResult:
    written: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    kept: list[str] = field(default_factory=list)  # edited by hand, left alone
    stale: list[str] = field(default_factory=list)  # written by an earlier sync, no longer wanted


def sync(settings: Settings, force: bool = False, check: bool = False) -> SyncResult:
    """Write the planned files. With `check`, write nothing and report what would change."""
    plan = plan_sync(settings)
    lock_path = settings.root / LOCK
    lock = json.loads(lock_path.read_text()) if lock_path.exists() else {}
    recorded: dict[str, str] = lock.get("files", {})
    result = SyncResult()
    new_lock: dict[str, str] = {}
    for rel, data in plan.files.items():
        path = settings.root / rel
        current = path.read_bytes() if path.exists() else None
        if current == data:
            result.unchanged.append(rel)
            new_lock[rel] = digest(data)
            continue
        hand_edited = current is not None and recorded.get(rel) != digest(current)
        if hand_edited and not force:
            result.kept.append(rel)
            if rel in recorded:
                new_lock[rel] = recorded[rel]
            continue
        result.written.append(rel)
        new_lock[rel] = digest(data)
        if not check:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
    result.stale = sorted(set(recorded) - set(plan.files))
    lock_data = {"conductor": __version__, "pack": settings.pack, "files": dict(sorted(new_lock.items()))}
    if not check and (result.written or lock != lock_data):
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        lock_path.write_text(json.dumps(lock_data, indent=2) + "\n")
    return result


def conductor_toml(pack_name: str, pack: dict, name: str, human: str) -> str:
    d = pack.get("defaults", {})

    def toml_list(items: list[str]) -> str:
        return "[" + ", ".join(json.dumps(i) for i in items) + "]"

    lines = [
        "# conductor settings. See the conductor README (Configuration) for every key.",
        "# Human-owned: keep this file under `protected` in the role policy.",
        "",
        "[project]",
        f"name = {json.dumps(name)}",
        f"pack = {json.dumps(pack_name)}",
        f"human = {json.dumps(human)}" if human else '# human = "<github-login>"   # default: the `*` owner in .github/CODEOWNERS',
        "",
        "[commands]",
        f"check = {json.dumps(d.get('check', 'make check'))}   # what agents run before they finish",
        "",
        "[size]",
        f"not_counted = {toml_list(d.get('not_counted', ['tasks/*', 'docs/*']))}",
        "",
    ]
    if d.get("version_file"):
        lines += ["[version]", f"file = {json.dumps(d['version_file'])}", f"key = {json.dumps(d.get('version_key', 'version'))}",
                  f"hint = {json.dumps(d.get('version_hint', ''))}", ""]
    lines += [
        "[red_check]",
        f"runner = {json.dumps(d.get('red_runner', 'cargo'))}",
        "# cleanup = []   # run before and after the tests, errors ignored (e.g. remove a container)",
        (f"setup = {toml_list(d['red_setup'])}" if d.get("red_setup")
         else "# setup = []     # e.g. build and start the app the e2e tests talk to"),
        f"command = {json.dumps(d.get('red_command', ''))}",
        "",
    ]
    return "\n".join(lines)


def init_files(settings: Settings, pack_name: str, human: str) -> dict[str, bytes]:
    """Starting files `init` writes when they do not exist yet. Ours to seed, the project's to own."""
    pack = load_pack(pack_name)
    name = settings.project_name
    files = {
        "conductor.toml": conductor_toml(pack_name, pack, name, human).encode(),
        settings.policy: package_dir("packs", pack_name, "roles.json").read_bytes(),
        f"{settings.tasks_dir}/TEMPLATE.toml": package_dir("templates", "tasks", "TEMPLATE.toml").read_bytes(),
        ".claude/settings.json": package_dir("templates", "claude", "settings.json").read_bytes(),
        ".github/workflows/conductor.yml": package_dir("templates", "workflows", "conductor.yml").read_text()
        .replace("CONDUCTOR_REF", f"v{__version__}").encode(),
    }
    seeded = Settings(**{**settings.__dict__, "name": name, "pack": pack_name, "human": human})
    workflow = package_dir("templates", "workflow.md").read_text()
    files[settings.workflow_doc] = render(workflow, variables(seeded), {}, "workflow.md").encode()
    return files


def init(settings: Settings, pack_name: str, human: str = "") -> tuple[list[str], list[str]]:
    """Write the starting files that are missing, then sync. Returns (created, already there)."""
    created, existing = [], []
    for rel, data in init_files(settings, pack_name, human).items():
        path = settings.root / rel
        if path.exists():
            existing.append(rel)
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        created.append(rel)
    return created, existing
