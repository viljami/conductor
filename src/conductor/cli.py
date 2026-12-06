"""The `conductor` command.

Usage:
  conductor run [--max-items N] [--max-usd X]   work the queue
  conductor status                              show the queue and the next action (read-only)
  conductor setup [--done T-002 ...]            one time: labels, digest issue, issues for existing tasks
  conductor merged PR                           mark the issues a merged PR closes as done (run by CI)
  conductor hook ROLE                           Claude Code PreToolUse hook for an agent role
  conductor lean-ctx-hook                       Claude Code PreToolUse hook: compress agents' shell output
  conductor roles-ci BASE HEAD                  CI check of role boundaries over BASE..HEAD
  conductor init --pack PACK [--human LOGIN]    write a project's starting files, then sync
  conductor sync [--check] [--force]            render the agents and skills from the pack and .conductor/
  conductor version                             print the installed version

Settings come from conductor.toml at the project root (CONDUCTOR_PROJECT, else the git top level of the
current directory), then CONDUCTOR_* environment variables. See docs/workflow.md.
"""

from __future__ import annotations

import argparse
import os
import shutil
import signal
import sys

from . import __version__, adapters, config, roles, scaffold
from .adapters import Claude, Git, GitHub, log
from .engine import Budget, Conductor, human_from_codeowners, merged, repo_slug, setup, status


def lean_ctx_hook() -> None:
    """Hand the Bash call to `lean-ctx hook rewrite` under the conductor only; anywhere else do nothing.

    lean-ctx wraps the command in `lean-ctx -c` so its output reaches the agent compressed, and never rewrites
    past a deny or ask rule. The role hook runs alongside and still checks the original command.
    """
    if os.environ.get("CONDUCTOR_LEAN_CTX") != "1" or shutil.which("lean-ctx") is None:
        return
    os.execvp("lean-ctx", ["lean-ctx", "hook", "rewrite"])


def run_scaffold(args: argparse.Namespace) -> None:
    if args.command == "init":
        created, existing = scaffold.init(config.load(), args.pack, args.human)
        for rel in created:
            print(f"created  {rel}")
        for rel in existing:
            print(f"kept     {rel} (already there)")
    settings = config.load()  # init may just have written conductor.toml
    if args.command == "init" and not settings.pack:
        sys.exit("conductor.toml has no [project] pack; set it, then run `conductor sync`")
    result = scaffold.sync(settings, force=getattr(args, "force", False), check=getattr(args, "check", False))
    verb = "would write" if getattr(args, "check", False) else "wrote"
    for rel in result.written:
        print(f"{verb:<12} {rel}")
    for rel in result.kept:
        print(f"edited by hand, left alone (use --force to overwrite): {rel}")
    for rel in result.stale:
        print(f"no longer rendered, remove it if unused: {rel}")
    print(f"{len(result.unchanged)} file(s) already up to date.")
    if getattr(args, "check", False) and (result.written or result.kept):
        sys.exit(1)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="conductor", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    run_cmd = sub.add_parser("run")
    run_cmd.add_argument("--max-items", type=int)
    run_cmd.add_argument("--max-usd", type=float)
    sub.add_parser("status")
    setup_cmd = sub.add_parser("setup")
    setup_cmd.add_argument("--done", nargs="*", default=[], help="task ids that are already merged")
    merged_cmd = sub.add_parser("merged")
    merged_cmd.add_argument("pr", type=int, help="number of the merged pull request")
    hook_cmd = sub.add_parser("hook")
    hook_cmd.add_argument("role")
    sub.add_parser("lean-ctx-hook")
    ci_cmd = sub.add_parser("roles-ci")
    ci_cmd.add_argument("base")
    ci_cmd.add_argument("head")
    sub.add_parser("version")
    init_cmd = sub.add_parser("init")
    init_cmd.add_argument("--pack", required=True, help="language pack: " + ", ".join(scaffold.packs()))
    init_cmd.add_argument("--human", default="", help="GitHub login the conductor mentions when it needs you")
    sync_cmd = sub.add_parser("sync")
    sync_cmd.add_argument("--check", action="store_true", help="write nothing; exit 1 if anything would change")
    sync_cmd.add_argument("--force", action="store_true", help="also overwrite rendered files edited by hand")
    args = parser.parse_args(argv)

    # Hooks and CI checks need no GitHub, git worktrees or Claude: keep them fast and dependency-free.
    if args.command == "hook":
        return roles.hook(args.role)
    if args.command == "lean-ctx-hook":
        return lean_ctx_hook()
    if args.command == "roles-ci":
        return roles.ci(args.base, args.head)
    if args.command == "version":
        return print(__version__)
    if args.command in ("init", "sync"):
        try:
            return run_scaffold(args)
        except scaffold.ScaffoldError as err:
            sys.exit(f"conductor {args.command}: {err}")

    settings = config.load()
    home = settings.conductor_home
    adapters.LOG_FILE = home / "logs" / "conductor.log"
    git = Git(settings.root, home / "worktrees", settings.tasks_dir, settings.version_file, settings.version_key)
    budget = Budget(args.max_items if getattr(args, "max_items", None) is not None else settings.max_items,
                    args.max_usd if getattr(args, "max_usd", None) is not None else settings.max_usd)
    lean_ctx = adapters.lean_ctx_enabled(os.environ.get("CONDUCTOR_LEAN_CTX", "auto"), shutil.which("lean-ctx"))
    agent = Claude(home / "logs", lean_ctx=lean_ctx)
    human = settings.human or human_from_codeowners(settings.root)
    if not human:
        sys.exit("set [project] human in conductor.toml, or a `*` owner in .github/CODEOWNERS")
    conductor = Conductor(GitHub(repo_slug(git)), git, agent, budget, human, settings=settings)
    if args.command == "run":
        log(f"conductor {__version__} on {settings.root}")
        log("lean-ctx: on, agents' shell output is compressed" if lean_ctx
            else f"lean-ctx: off (install it to compress agents' shell output, see {settings.workflow_doc})")
        signal.signal(signal.SIGINT, conductor.request_stop)
        signal.signal(signal.SIGTERM, conductor.request_stop)
        conductor.run()
        print(conductor.digest)
    elif args.command == "status":
        status(conductor)
    elif args.command == "merged":
        merged(conductor, args.pr)
    else:
        setup(conductor, args.done)
