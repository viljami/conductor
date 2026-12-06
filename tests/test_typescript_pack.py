"""Tests for the TypeScript pack: the Vitest red-check runner, npm test-helper packages in CI, and rendering."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from conductor import config, red_gate, roles, scaffold  # noqa: E402

PACK = ROOT / "src" / "conductor" / "packs" / "typescript"
POLICY = json.loads((PACK / "roles.json").read_text())
VITEST = red_gate.RUNNERS["vitest"]

TAP = """TAP version 13
1..4
ok 1 - src/score.test.ts > old adds # time=2.22ms
not ok 2 - src/score.test.ts > scores > ac1_returns the top score # time=2.90ms
    ---
    error:
        message: "top is not a function"
    ...
ok 3 - apps/api/tests/scores.test.ts > GET /scores > ac2_lists > scores # time=0.35ms
ok 4 - src/score.test.ts > scores > ac3_skipped # SKIP
"""


def run_git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                          cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


def write(repo: Path, path: str, text: str) -> None:
    (repo / path).parent.mkdir(parents=True, exist_ok=True)
    (repo / path).write_text(text)


def commit(repo: Path, message: str) -> str:
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-q", "-m", message)
    return run_git(repo, "rev-parse", "HEAD")


class VitestRunnerTests(unittest.TestCase):
    def test_reads_tap_flat_results(self):
        self.assertEqual(VITEST.results(TAP), [
            ("src/score.test.ts > old adds", "ok"),
            ("src/score.test.ts > scores > ac1_returns the top score", "FAILED"),
            ("apps/api/tests/scores.test.ts > GET /scores > ac2_lists > scores", "ok"),
            ("src/score.test.ts > scores > ac3_skipped", "ignored"),
        ])

    def test_judges_titles_with_spaces_and_separators(self):
        problems, table = red_gate.judge({"ac1_returns the top score", "ac2_lists > scores"}, TAP, 1, ["ac2"], VITEST)
        self.assertEqual(problems, [])
        self.assertIn("| `ac2_lists > scores` | already holds | ok | ✅ |", table)

    def test_a_skipped_new_test_is_a_problem(self):
        problems, _ = red_gate.judge({"ac3_skipped"}, TAP, 1, [], VITEST)
        self.assertEqual(problems, ["`ac3_skipped` is skipped: every new test must run"])

    def test_a_title_matches_only_a_whole_name(self):
        problems, table = red_gate.judge({"adds"}, TAP, 1, [], VITEST)
        self.assertEqual(problems, [])
        self.assertNotIn("`adds`", table)

    def test_finds_tests_added_in_test_paths_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            run_git(repo, "init", "-q", "-b", "main")
            write(repo, "src/score.test.ts", 'it("old adds", () => {});\n')
            base = commit(repo, "base")
            write(repo, "src/score.test.ts", 'it("old adds", () => {});\n'
                  "describe(\"scores\", () => {\n"
                  '  it("ac1_returns the top score", () => {});\n'
                  "  test.concurrent('ac2_single quoted', async () => {});\n"
                  "  it.skip(`ac3_skipped`, () => {});\n"
                  '  it.each([1, 2])("ac4_case %s", () => {});\n'
                  "  // it(\"ac5_commented out\") is not a test\n"
                  "});\n")
            write(repo, "apps/api/tests/scores.test.ts", 'test("ac6_lists scores", async () => {});\n')
            write(repo, "src/score.ts", 'export const it = (name: string) => name;\nit("not a test");\n')
            commit(repo, "red")
            found = red_gate.new_test_functions(repo, base, "HEAD", POLICY["test_paths"], VITEST)
            self.assertEqual(found, {"ac1_returns the top score", "ac2_single quoted", "ac3_skipped", "ac6_lists scores"})


class PolicyTests(unittest.TestCase):
    def setUp(self):
        os.environ["ROLES_POLICY"] = str(PACK / "roles.json")
        roles.policy.cache_clear()

    def tearDown(self):
        os.environ.pop("ROLES_POLICY", None)
        roles.policy.cache_clear()

    def test_paths(self):
        cases = {
            ("builder", "apps/game/src/score.ts"): True,
            ("builder", "packages/schemas/src/index.ts"): True,
            ("builder", "apps/game/src/score.test.ts"): False,
            ("builder", "apps/api/tests/support/server.ts"): False,
            ("builder", "packages/testkit-http/src/index.ts"): False,
            ("builder", "apps/game/vitest.config.ts"): False,
            ("builder", "tsconfig.base.json"): False,
            ("builder", "apps/api/.env"): False,
            ("test-writer", "apps/game/src/score.test.ts"): True,
            ("test-writer", "e2e/play.spec.ts"): True,
            ("test-writer", "packages/testkit-http/package.json"): True,
            ("test-writer", "apps/game/src/score.ts"): False,
        }
        for (role, path), allowed in cases.items():
            self.assertEqual(roles.check_path(role, path)[0], allowed, (role, path))
        self.assertEqual(roles.check_path("builder", "apps/api/package.json"), (True, "no-dev-deps"))
        self.assertEqual(roles.check_path("test-writer", "apps/api/package.json"), (True, "dev-deps-only"))

    def test_only_the_test_writer_updates_snapshots(self):
        for command in ["npx vitest run -u", "npm test -- --update", "npx playwright test --update-snapshots"]:
            self.assertTrue(any(re.search(p, command) for p in POLICY["snapshot_write_patterns"]), command)
        for command in ["npx vitest run", "git add -u && npm test", "npm update"]:
            self.assertFalse(any(re.search(p, command) for p in POLICY["snapshot_write_patterns"]), command)
        self.assertTrue(POLICY["roles"]["test-writer"]["may_record_snapshots"])


def package(name: str, dependencies: dict | None = None, dev: dict | None = None) -> str:
    return json.dumps({"name": name, "dependencies": dependencies or {}, "devDependencies": dev or {}})


class TestPackageCiTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.repo = Path(self.dir.name)
        run_git(self.repo, "init", "-q", "-b", "main")
        write(self.repo, "package.json", json.dumps({"name": "game", "workspaces": ["apps/*", "packages/*"]}))
        write(self.repo, "apps/api/package.json", package("@game/api"))
        write(self.repo, "packages/testkit-http/package.json", package("@game/testkit-http"))
        self.base = commit(self.repo, "human: base")

    def tearDown(self):
        self.dir.cleanup()

    def ci(self) -> subprocess.CompletedProcess:
        env = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "ROLES_POLICY": str(PACK / "roles.json"),
               "ROLES_TARGET_REPO": str(self.repo)}
        return subprocess.run([sys.executable, "-m", "conductor", "roles-ci", self.base, "HEAD"],
                              env=env, capture_output=True, text=True)

    def test_test_writer_uses_a_testkit_package_from_dev_dependencies(self):
        write(self.repo, "apps/api/package.json", package("@game/api", dev={"@game/testkit-http": "*"}))
        write(self.repo, "apps/api/tests/scores.test.ts", "test('ac1_x', () => {});\n")
        commit(self.repo, "tests\n\nAgent-Role: test-writer")
        result = self.ci()
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_test_writer_may_not_add_shipped_dependencies(self):
        write(self.repo, "apps/api/package.json", package("@game/api", {"zod": "^4"}))
        commit(self.repo, "tests\n\nAgent-Role: test-writer")
        self.assertIn("may only change its test-only dependencies", self.ci().stdout)

    def test_builder_may_not_add_dev_dependencies(self):
        write(self.repo, "apps/api/package.json", package("@game/api", dev={"vitest": "^5"}))
        commit(self.repo, "feat\n\nAgent-Role: builder")
        self.assertIn("must not change its test-only dependencies", self.ci().stdout)

    def test_shipped_package_may_not_depend_on_a_testkit_package(self):
        for spec in ("*", "workspace:*", "file:../../packages/testkit-http"):
            with self.subTest(spec=spec):
                write(self.repo, "apps/api/package.json", package("@game/api", {"@game/testkit-http": spec}))
                commit(self.repo, f"feat {spec}\n\nAgent-Role: builder")
                result = self.ci()
                self.assertEqual(result.returncode, 1)
                self.assertIn("lists test helper '@game/testkit-http' as a shipped dependency", result.stdout)
                run_git(self.repo, "reset", "-q", "--hard", self.base)

    def test_testkit_package_may_have_dependencies_and_use_other_testkits(self):
        write(self.repo, "packages/testkit-db/package.json", package("@game/testkit-db", {"pg": "^8"}))
        write(self.repo, "packages/testkit-http/package.json",
              package("@game/testkit-http", {"undici": "^7", "@game/testkit-db": "*", "@game/api": "*"}))
        commit(self.repo, "tests\n\nAgent-Role: test-writer")
        result = self.ci()
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_shipped_package_may_not_reach_a_testkit_package_through_another_package(self):
        write(self.repo, "packages/schemas/package.json", package("@game/schemas", {"@game/testkit-http": "*"}))
        write(self.repo, "apps/api/package.json", package("@game/api", {"@game/schemas": "*"}))
        commit(self.repo, "human: wiring")
        result = self.ci()
        self.assertEqual(result.returncode, 1)
        self.assertIn("'packages/schemas/package.json' lists test helper '@game/testkit-http'", result.stdout)
        self.assertIn("'apps/api/package.json' would ship it too", result.stdout)

    def test_builder_may_create_a_shared_package(self):
        write(self.repo, "packages/schemas/package.json", package("@game/schemas", {"zod": "^4"}))
        write(self.repo, "packages/schemas/src/index.ts", "export const x = 1;\n")
        write(self.repo, "apps/api/package.json", package("@game/api", {"@game/schemas": "*"}))
        commit(self.repo, "feat\n\nAgent-Role: builder")
        result = self.ci()
        self.assertEqual(result.returncode, 0, result.stdout)


class RenderTests(unittest.TestCase):
    def test_every_role_renders_with_typescript_words_only(self):
        settings = config.Settings(root=Path("/nonexistent"), pack="typescript", version_file="package.json")
        pack = scaffold.load_pack("typescript")
        for role in scaffold.ROLES:
            text = scaffold.render_agent(settings, pack, role)
            self.assertNotRegex(text.lower(), r"edgewit|cargo|clippy|insta\b|crates?\b", role)
            self.assertNotIn("{{", text, role)
        builder = scaffold.render_agent(settings, pack, "builder")
        self.assertIn("skills:\n  - typescript-code\n", builder)
        self.assertIn("npm install --package-lock-only", builder)

    def test_init_and_sync(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            scaffold.init(config.load(root, environ={}), "typescript", human="someone")
            settings = config.load(root, environ={})
            self.assertEqual((settings.version_file, settings.red_check.runner), ("package.json", "vitest"))
            self.assertEqual(settings.red_check.setup, [["npm", "ci"]])
            self.assertEqual(settings.red_check.command, ["npx", "vitest", "run", "--reporter=tap-flat"])
            result = scaffold.sync(settings)
            self.assertIn(".claude/skills/typescript-testing/SKILL.md", result.written)
            self.assertIn(".claude/skills/typescript-code/SKILL.md", result.written)


if __name__ == "__main__":
    unittest.main()
