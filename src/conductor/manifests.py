"""Package manifests by format: which part of a manifest is test-only (the test writer's) and which ships.

The role policy's `dev_dependencies_only` and `no_dev_dependencies` lists name manifest files; CI compares
the two parts of each changed manifest before and after every agent commit. The format comes from the
file name, so one policy can mix languages.
"""

from __future__ import annotations

import json
import posixpath
import tomllib

CARGO_DEV = ("dev-dependencies", "dev_dependencies")


def _cargo(manifest: dict) -> tuple[dict, dict]:
    rest = {k: v for k, v in manifest.items() if k not in (*CARGO_DEV, "target")}
    dev = {k: manifest.get(k) for k in CARGO_DEV}
    for cfg, table in manifest.get("target", {}).items():
        dev[f"target.{cfg}"] = {k: v for k, v in table.items() if k in CARGO_DEV}
        rest[f"target.{cfg}"] = {k: v for k, v in table.items() if k not in CARGO_DEV}
    return dev, rest


def _npm(manifest: dict) -> tuple[dict, dict]:
    dev = {"devDependencies": manifest.get("devDependencies")}
    return dev, {k: v for k, v in manifest.items() if k != "devDependencies"}


def _pyproject(manifest: dict) -> tuple[dict, dict]:
    """PEP 735 dependency groups and the `dev`/`test` optional extras are test-only; the rest ships."""
    groups = manifest.get("dependency-groups", {})
    extras = manifest.get("project", {}).get("optional-dependencies", {})
    dev = {"dependency-groups": groups, **{f"extra.{k}": v for k, v in extras.items() if k in ("dev", "test")}}
    rest = {k: v for k, v in manifest.items() if k != "dependency-groups"}
    if extras:
        project = dict(rest.get("project", {}))
        project["optional-dependencies"] = {k: v for k, v in extras.items() if k not in ("dev", "test")}
        rest["project"] = project
    return dev, rest


SPLITTERS = {"Cargo.toml": _cargo, "package.json": _npm, "pyproject.toml": _pyproject}


def supported(path: str) -> bool:
    return posixpath.basename(path) in SPLITTERS


def parse(path: str, text: str) -> dict:
    return json.loads(text) if path.endswith(".json") else tomllib.loads(text)


def split(path: str, manifest: dict) -> tuple[dict, dict]:
    """(test-only part, shipped part) of a manifest. An empty table is no change: a new package may carry one."""
    splitter = SPLITTERS.get(posixpath.basename(path))
    if splitter is None:
        raise ValueError(f"no manifest format for {path} (known: {', '.join(SPLITTERS)})")
    dev, rest = splitter(manifest)
    return {k: v for k, v in dev.items() if v}, rest


SHIPPED_CARGO_TABLES = ("dependencies", "build-dependencies", "build_dependencies")


def cargo_shipped_dependencies(manifest: dict) -> dict:
    """Every dependency built into the crate itself (not its tests), target tables included."""
    tables = [manifest] + list(manifest.get("target", {}).values())
    return {name: spec for table in tables for key in SHIPPED_CARGO_TABLES for name, spec in table.get(key, {}).items()}


SHIPPED_NPM_TABLES = ("dependencies", "peerDependencies", "optionalDependencies")


def npm_shipped_dependencies(manifest: dict) -> dict:
    """Every package a package.json ships with (not its devDependencies)."""
    return {name: spec for key in SHIPPED_NPM_TABLES for name, spec in (manifest.get(key) or {}).items()}
