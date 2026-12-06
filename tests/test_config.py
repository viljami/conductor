"""Tests for conductor.toml loading and the settings that replaced Edgewit's hard-coded values."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from conductor import config  # noqa: E402
from conductor.adapters import Git  # noqa: E402
from conductor.red_gate import run_suite  # noqa: E402


class LoadTests(unittest.TestCase):
    def test_a_project_without_conductor_toml_gets_the_defaults(self):
        with tempfile.TemporaryDirectory() as d:
            settings = config.load(Path(d), environ={})
        self.assertEqual((settings.max_diff_lines, settings.tasks_dir, settings.version_file), (300, "tasks", ""))
        self.assertEqual(settings.conductor_home, Path(d).resolve().parent / f"{Path(d).name}-conductor")

    def test_edgewit_example_carries_every_former_constant(self):
        settings = config.load(ROOT / "examples" / "edgewit", environ={})
        self.assertEqual(settings.human, "viljami")
        self.assertIn("crates/edgewit-e2e/*", settings.not_counted)
        self.assertEqual((settings.version_file, settings.version_key), ("Cargo.toml", "workspace.package.version"))
        self.assertEqual(settings.red_check.setup[0], ["docker", "build", "-t", "edgewit:red", "."])
        self.assertEqual(settings.red_check.env["EDGEWIT_URL"], "http://localhost:9200")

    def test_environment_overrides_the_file(self):
        settings = config.load(ROOT / "examples" / "edgewit",
                               environ={"CONDUCTOR_MAX_DIFF_LINES": "120", "CONDUCTOR_HOME": "/tmp/c"})
        self.assertEqual((settings.max_diff_lines, settings.home), (120, Path("/tmp/c")))


class VersionTests(unittest.TestCase):
    def test_reads_a_dotted_key_from_toml_and_json(self):
        cargo = Git(Path("."), Path("."), version_file="Cargo.toml", version_key="workspace.package.version")
        self.assertEqual(cargo.version('[workspace.package]\nversion = "2.0.0-alpha.3"\n'), "2.0.0-alpha.3")
        npm = Git(Path("."), Path("."), version_file="package.json")
        self.assertEqual(npm.version('{"name": "game", "version": "0.4.1"}'), "0.4.1")
        self.assertEqual(npm.version('{"name": "game"}'), "")

    def test_no_version_file_means_no_bump_is_required(self):
        self.assertTrue(Git(Path("."), Path(".")).version_bumped(Path(".")))


class RedSuiteTests(unittest.TestCase):
    def test_failed_setup_is_reported_and_the_tests_still_run(self):
        spec = config.RedCheck(command=["sh", "-c", "echo tests ran; exit 3"],
                               setup=[["sh", "-c", "echo boom >&2; exit 1"], ["sh", "-c", "echo never"]],
                               cleanup=[["true"]])
        with tempfile.TemporaryDirectory() as d:
            log, code = run_suite(Path(d), spec)
        self.assertEqual(code, 3)
        self.assertIn("failed:\nboom", log)
        self.assertIn("tests ran", log)
        self.assertNotIn("never", log)


class PolicyLocationTests(unittest.TestCase):
    def test_hook_reads_the_policy_that_conductor_toml_names(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "conductor.toml").write_text('[project]\npolicy = "rules/roles.json"\n')
            (root / "rules").mkdir()
            (root / "rules" / "roles.json").write_text((ROOT / "examples" / "edgewit" / "roles.json").read_text())
            env = {"PATH": "/usr/bin:/bin", "PYTHONPATH": str(ROOT / "src"), "CLAUDE_PROJECT_DIR": d}
            call = '{"tool_name": "Write", "tool_input": {"file_path": "crates/x/tests/a.rs"}}'
            result = subprocess.run([sys.executable, "-m", "conductor", "hook", "builder"], input=call,
                                    capture_output=True, text=True, env=env)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("BLOCKED", result.stderr)


if __name__ == "__main__":
    unittest.main()
