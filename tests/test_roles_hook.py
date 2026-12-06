"""Tests for the GitHub-related command rules of the role hook (`conductor hook`)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENV = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "ROLES_POLICY": str(ROOT / "examples" / "edgewit" / "roles.json")}


def hook(role: str, command: str) -> int:
    call = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}})
    return subprocess.run([sys.executable, "-m", "conductor", "hook", role], input=call, capture_output=True, text=True,
                          env=ENV).returncode


class GitHubCommandTests(unittest.TestCase):
    def test_any_role_may_open_a_plain_inbox_issue_and_read(self):
        for role in ("builder", "test-writer", "reviewer", "product-owner", "lead-dev"):
            self.assertEqual(hook(role, 'gh issue create --title "x" --body "Filed-By: builder"'), 0, role)
        self.assertEqual(hook("reviewer", "gh issue list --search 'wal torn tail' --state all"), 0)
        self.assertEqual(hook("reviewer", "gh api repos/o/r/pulls/3/files"), 0)

    def test_agents_cannot_change_issue_state_or_labels(self):
        for command in ("gh issue close 3", "gh issue edit 3 --add-label p0", "gh issue reopen 3",
                        'gh issue create --title x --body y --label p0', 'gh issue create -t x -b y -l bug',
                        "gh label create p0"):
            self.assertEqual(hook("product-owner", command), 2, command)

    def test_agents_cannot_merge_close_or_write_through_the_api(self):
        for command in ("gh pr merge 3 --squash", "gh pr close 3", "gh pr ready 3",
                        "gh api -X PATCH repos/o/r/issues/3 -f state=closed",
                        "gh api repos/o/r/issues/3/comments -f body=hi", "gh api --method DELETE repos/o/r/git/refs/heads/x"):
            self.assertEqual(hook("reviewer", command), 2, command)


class SnapshotPatternTests(unittest.TestCase):
    """The snapshot-writing commands come from the policy (the language pack), not from the code."""

    def test_only_the_test_writer_may_accept_snapshots_under_the_rust_policy(self):
        self.assertEqual(hook("builder", "cargo insta accept"), 2)
        self.assertEqual(hook("builder", "INSTA_UPDATE=always cargo test"), 2)
        self.assertEqual(hook("test-writer", "cargo insta accept"), 0)

    def test_a_policy_without_patterns_blocks_no_snapshot_command(self):
        import tempfile
        policy = json.loads((ROOT / "examples" / "edgewit" / "roles.json").read_text())
        policy.pop("snapshot_write_patterns")
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as handle:
            json.dump(policy, handle)
        call = json.dumps({"tool_name": "Bash", "tool_input": {"command": "cargo insta accept"}})
        result = subprocess.run([sys.executable, "-m", "conductor", "hook", "builder"], input=call, capture_output=True,
                                text=True, env={**ENV, "ROLES_POLICY": handle.name})
        Path(handle.name).unlink()
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
