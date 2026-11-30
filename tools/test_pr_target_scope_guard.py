#!/usr/bin/env python3
"""Exercise the actual centralized dispatcher on temporary Git histories."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CHECKER = Path(__file__).resolve().parent / "check_pr_scope.py"


class TargetBranchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.git("init", "-q")
        self.git("config", "user.name", "CI")
        self.git("config", "user.email", "ci@example.org")
        self.model = self.root / "model.txt"
        self.model.write_text("step=old\nother=stable\n", encoding="utf-8")
        self.spec = self.root / ".change-control" / "approvals" / "sample.json"
        self.spec.parent.mkdir(parents=True)
        self.initial = self.commit()
        self.spec.write_text(json.dumps({"replacements": [
            {"path": "model.txt", "old": "step=old", "new": "step=new"}
        ]}), encoding="utf-8")
        self.approved = self.commit()

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.root, check=True,
                              text=True, capture_output=True).stdout.strip()

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-qm", "test")
        return self.git("rev-parse", "HEAD")

    def invoke(self, base, head, target, branch="approved/sample", repo="owner/repo"):
        return subprocess.run([sys.executable, str(CHECKER), "--base", base,
            "--head", head, "--base-branch", target, "--head-branch", branch,
            "--head-repo", repo, "--repo", "owner/repo"], cwd=self.root,
            text=True, capture_output=True)

    def test_approval_only_both_targets(self):
        for target in ("master", "NEW"):
            with self.subTest(target=target):
                r = self.invoke(self.initial, self.approved, target, "setup/approval-sample")
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_exact_both_targets_without_checker_files_in_target(self):
        self.model.write_text("step=new\nother=stable\n", encoding="utf-8")
        head = self.commit()
        for target in ("master", "NEW"):
            with self.subTest(target=target):
                r = self.invoke(self.approved, head, target)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_missing_approval_cannot_be_supplied_by_head(self):
        self.model.write_text("step=new\nother=stable\n", encoding="utf-8")
        r = self.invoke(self.initial, self.commit(), "NEW")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("No trusted", r.stdout)

    def test_extra_change_rejected(self):
        self.model.write_text("step=new\nother=rewritten\n", encoding="utf-8")
        self.assertNotEqual(self.invoke(self.approved, self.commit(), "NEW").returncode, 0)

    def test_wrong_target_and_fork_rejected(self):
        self.assertNotEqual(self.invoke(self.initial, self.approved, "other", "setup/approval-sample").returncode, 0)
        self.assertNotEqual(self.invoke(self.initial, self.approved, "NEW", "setup/approval-sample", "fork/repo").returncode, 0)

    def test_modified_target_manifest_rejected(self):
        self.model.write_text("step=new\nother=stable\n", encoding="utf-8")
        self.spec.write_text('{"replacements":[]}', encoding="utf-8")
        self.assertNotEqual(self.invoke(self.approved, self.commit(), "NEW").returncode, 0)


if __name__ == "__main__":
    unittest.main()
