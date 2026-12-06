"""Tests for the manifest formats behind the dev-dependency rules of the role policy."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from conductor import manifests  # noqa: E402


class SplitTests(unittest.TestCase):
    def test_cargo_dev_tables_include_target_specific_ones(self):
        dev, rest = manifests.split("crates/a/Cargo.toml", {
            "package": {"name": "a"}, "dependencies": {"x": "1"}, "dev-dependencies": {"y": "1"},
            "target": {"cfg(unix)": {"dev-dependencies": {"z": "1"}, "dependencies": {"w": "1"}}}})
        self.assertEqual(dev, {"dev-dependencies": {"y": "1"}, "target.cfg(unix)": {"dev-dependencies": {"z": "1"}}})
        self.assertEqual(rest["dependencies"], {"x": "1"})

    def test_npm_dev_dependencies(self):
        dev, rest = manifests.split("package.json", {"name": "g", "dependencies": {"playcanvas": "^2"},
                                                     "devDependencies": {"vitest": "^3"}})
        self.assertEqual(dev, {"devDependencies": {"vitest": "^3"}})
        self.assertEqual(rest, {"name": "g", "dependencies": {"playcanvas": "^2"}})

    def test_pyproject_groups_and_dev_extras_are_test_only(self):
        dev, rest = manifests.split("pyproject.toml", {
            "project": {"name": "p", "dependencies": ["a"], "optional-dependencies": {"dev": ["pytest"], "cli": ["b"]}},
            "dependency-groups": {"test": ["hypothesis"]}})
        self.assertEqual(dev, {"dependency-groups": {"test": ["hypothesis"]}, "extra.dev": ["pytest"]})
        self.assertEqual(rest["project"]["optional-dependencies"], {"cli": ["b"]})

    def test_empty_test_tables_are_no_change(self):
        self.assertEqual(manifests.split("package.json", {"devDependencies": {}})[0], {})

    def test_unknown_format(self):
        self.assertFalse(manifests.supported("build.gradle"))
        with self.assertRaises(ValueError):
            manifests.split("build.gradle", {})


if __name__ == "__main__":
    unittest.main()
