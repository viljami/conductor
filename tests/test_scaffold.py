"""Tests for `conductor init` and `conductor sync`: rendering agents from templates, packs and project fragments."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from conductor import config, scaffold  # noqa: E402


class RenderTests(unittest.TestCase):
    VALUES = {"project.name": "Game", "version.file": "", "commands.check": "npm test"}

    def test_variables_conditionals_and_slots(self):
        template = ("You are {{project.name}}.\n{{#if version.file}}\nBump {{version.file}}.\n{{/if}}\n"
                    "- rule\n{{> rules}}\nRefs (`refs`{{> refs}}).\n{{> empty}}\nRun `{{commands.check}}`.\n")
        out = scaffold.render(template, self.VALUES, {"rules": "- pack rule\n- project rule", "refs": "; docs"}, "t")
        self.assertEqual(out, "You are Game.\n- rule\n- pack rule\n- project rule\nRefs (`refs`; docs).\nRun `npm test`.\n")

    def test_a_kept_conditional_keeps_its_lines(self):
        out = scaffold.render("{{#if version.file}}\nBump {{version.file}}.\n{{/if}}\n", {"version.file": "package.json"}, {}, "t")
        self.assertEqual(out, "Bump package.json.\n")

    def test_unknown_names_are_errors(self):
        with self.assertRaises(scaffold.ScaffoldError):
            scaffold.render("{{project.nmae}}", self.VALUES, {}, "t")
        with self.assertRaises(scaffold.ScaffoldError):
            scaffold.render("{{> rules}}", self.VALUES, {"ruels": "x"}, "t")

    def test_fragments_split_by_slot_markers(self):
        text = "<!-- slot: a -->\n- one\n\n<!-- slot: b -->\ntwo\n"
        self.assertEqual(scaffold.parse_fragments(text, "f"), {"a": "- one", "b": "two"})
        with self.assertRaises(scaffold.ScaffoldError):
            scaffold.parse_fragments("stray\n<!-- slot: a -->\nx\n", "f")


class PackTests(unittest.TestCase):
    def test_rust_pack_renders_every_role_without_edgewit_words(self):
        with tempfile.TemporaryDirectory() as d:
            settings = config.Settings(root=Path(d), pack="rust", version_file="Cargo.toml")
            for role in scaffold.ROLES:
                text = scaffold.render_agent(settings, scaffold.load_pack("rust"), role)
                self.assertNotRegex(text.lower(), r"edgewit|opensearch|tantivy|jemalloc", role)
                self.assertNotIn("{{", text, role)

    def test_edgewit_fragments_fill_known_slots(self):
        settings = config.load(ROOT / "examples" / "edgewit", environ={})
        for role in scaffold.ROLES:
            text = scaffold.render_agent(settings, scaffold.load_pack("rust"), role)
            self.assertTrue(text.startswith("---\nname: "), role)
        tw = scaffold.render_agent(settings, scaffold.load_pack("rust"), "test-writer")
        self.assertIn("crates/edgewit-testkit-*", tw)
        self.assertIn("  - edgewit-testing\n", tw)

    def test_rendered_skills_and_hooks_are_in_the_front_matter(self):
        settings = config.Settings(root=Path("/nonexistent"), pack="rust")
        text = scaffold.render_agent(settings, scaffold.load_pack("rust"), "test-writer")
        front = text.split("\n---\n", 1)[0]
        self.assertIn("skills:\n  - rust-testing\n", front)
        self.assertIn("command: conductor hook test-writer", front)

    def test_unknown_pack(self):
        with self.assertRaises(scaffold.ScaffoldError):
            scaffold.load_pack("cobol")


class InitSyncTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.root = Path(self.dir.name)

    def tearDown(self):
        self.dir.cleanup()

    def settings(self) -> config.Settings:
        return config.load(self.root, environ={})

    def test_init_writes_starting_files_and_never_overwrites(self):
        (self.root / "docs").mkdir()
        (self.root / "docs" / "workflow.md").write_text("mine\n")
        created, existing = scaffold.init(self.settings(), "rust", human="someone")
        self.assertIn("conductor.toml", created)
        self.assertIn(".github/roles.json", created)
        self.assertEqual(existing, ["docs/workflow.md"])
        self.assertEqual((self.root / "docs" / "workflow.md").read_text(), "mine\n")
        settings = self.settings()
        self.assertEqual((settings.pack, settings.human, settings.version_file), ("rust", "someone", "Cargo.toml"))
        workflow = (self.root / ".github" / "workflows" / "conductor.yml").read_text()
        self.assertIn("issues-on-merge.yml@v", workflow)
        self.assertNotIn("CONDUCTOR_REF", workflow)
        policy = json.loads((self.root / ".github" / "roles.json").read_text())
        self.assertIn("conductor.toml", policy["protected"])

    def test_sync_writes_agents_skills_and_lock_then_is_idempotent(self):
        scaffold.init(self.settings(), "rust")
        first = scaffold.sync(self.settings())
        self.assertIn(".claude/agents/builder.md", first.written)
        self.assertIn(".claude/skills/rust-testing/SKILL.md", first.written)
        lock = json.loads((self.root / scaffold.LOCK).read_text())
        self.assertEqual(lock["pack"], "rust")
        self.assertEqual(set(lock["files"]), set(first.written))
        second = scaffold.sync(self.settings())
        self.assertEqual((second.written, second.kept), ([], []))

    def test_hand_edits_are_kept_unless_forced_and_check_reports_them(self):
        scaffold.init(self.settings(), "rust")
        scaffold.sync(self.settings())
        agent = self.root / ".claude" / "agents" / "builder.md"
        agent.write_text(agent.read_text() + "my note\n")
        kept = scaffold.sync(self.settings())
        self.assertEqual(kept.kept, [".claude/agents/builder.md"])
        self.assertIn("my note", agent.read_text())
        self.assertEqual(scaffold.sync(self.settings(), check=True).kept, [".claude/agents/builder.md"])
        forced = scaffold.sync(self.settings(), force=True)
        self.assertEqual(forced.written, [".claude/agents/builder.md"])
        self.assertNotIn("my note", agent.read_text())

    def test_project_fragments_change_the_render(self):
        scaffold.init(self.settings(), "rust")
        scaffold.sync(self.settings())
        fragments = self.root / ".conductor" / "agents"
        fragments.mkdir(parents=True)
        (fragments / "builder.md").write_text("<!-- slot: rules -->\n- Never use println! for logs.\n")
        result = scaffold.sync(self.settings())
        self.assertEqual(result.written, [".claude/agents/builder.md"])
        self.assertIn("- Never use println! for logs.", (self.root / ".claude" / "agents" / "builder.md").read_text())

    def test_check_writes_nothing(self):
        scaffold.init(self.settings(), "rust")
        result = scaffold.sync(self.settings(), check=True)
        self.assertTrue(result.written)
        self.assertFalse((self.root / ".claude" / "agents").exists())

    def test_sync_needs_a_pack(self):
        with self.assertRaises(scaffold.ScaffoldError):
            scaffold.sync(self.settings())


if __name__ == "__main__":
    unittest.main()
