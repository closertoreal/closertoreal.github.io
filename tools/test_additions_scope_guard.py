#!/usr/bin/env python3
"""End-to-end addition tests using real temporary Git histories and trusted dispatcher."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CHECKER = Path(__file__).resolve().parent / "check_pr_scope.py"


class AdditionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.git("init", "-q")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.org")
        self.write("existing.txt", b"old\n")
        self.write("section/stable.txt", b"stable\n")
        self.base = self.commit()
        self.payload = b"\x00\xffZIP\r\n"
        self.path = "id-draft/sample.zip"
        self.add = {"path": self.path, "sha256": hashlib.sha256(self.payload).hexdigest()}
        self.approval = {"additions": [self.add]}

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.root, check=True,
                              capture_output=True, text=True).stdout.strip()

    def write(self, path, data):
        p = self.root / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return p

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "--allow-empty", "-qm", "test")
        return self.git("rev-parse", "HEAD")

    def check(self, base, head, branch="approved/sample", target="master"):
        return subprocess.run([sys.executable, str(CHECKER), "--base", base, "--head", head,
                               "--base-branch", target, "--head-branch", branch,
                               "--head-repo", "owner/repo", "--repo", "owner/repo"],
                              cwd=self.root, capture_output=True, text=True)

    def approve(self, policy=None):
        self.write(".change-control/approvals/sample.json",
                   json.dumps(self.approval if policy is None else policy).encode())
        return self.commit()

    def assert_pass(self, r):
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def assert_fail(self, r):
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_binary_addition_and_both_targets(self):
        trusted = self.approve()
        for target in ("master", "NEW"):
            self.assert_pass(self.check(self.base, trusted, "setup/approval-sample", target))
        self.write(self.path, self.payload)
        head = self.commit()
        for target in ("master", "NEW"):
            self.assert_pass(self.check(trusted, head, target=target))

    def test_mixed_replacement_and_addition(self):
        self.approval["replacements"] = [{"path": "existing.txt", "old": "old", "new": "new"}]
        trusted = self.approve()
        self.assert_pass(self.check(self.base, trusted, "setup/approval-sample"))
        self.write(self.path, self.payload)
        self.write("existing.txt", b"new\n")
        self.assert_pass(self.check(trusted, self.commit()))

    def test_missing_addition(self):
        trusted = self.approve()
        self.assert_fail(self.check(trusted, self.commit()))

    def test_wrong_hash(self):
        trusted = self.approve()
        self.write(self.path, self.payload + b"x")
        self.assert_fail(self.check(trusted, self.commit()))

    def test_extra_file(self):
        trusted = self.approve()
        self.write(self.path, self.payload)
        self.write("id-draft/extra.html", b"x")
        self.assert_fail(self.check(trusted, self.commit()))

    def test_deletion_and_unrelated_edit(self):
        trusted = self.approve()
        self.write(self.path, self.payload)
        (self.root / "existing.txt").unlink()
        self.assert_fail(self.check(trusted, self.commit()))
        self.write("existing.txt", b"old\n")
        self.write("section/stable.txt", b"changed")
        self.assert_fail(self.check(trusted, self.commit()))

    def test_executable_and_symlink(self):
        trusted = self.approve()
        p = self.write(self.path, self.payload)
        p.chmod(0o755)
        self.assert_fail(self.check(trusted, self.commit()))
        p.unlink()
        p.symlink_to("../existing.txt")
        self.assert_fail(self.check(trusted, self.commit()))

    def test_untrusted_head_approval(self):
        self.approve()
        self.write(self.path, self.payload)
        self.assert_fail(self.check(self.base, self.commit()))

    def test_approval_only_cannot_add_content(self):
        self.approve()
        self.write(self.path, self.payload)
        self.assert_fail(self.check(self.base, self.commit(), "setup/approval-sample"))

    def test_invalid_paths_and_existing_file(self):
        for path in ("/tmp/x", "../x", "id-draft/../x", "id-draft//x", "id-draft/./x",
                     "id-draft/.git/x", ".github/workflows/x.yml", ".change-control/x",
                     "tools/new.py", "Tools/new.py", "index.html", "section/stable.txt",
                     "section/stable.txt/nested", "section", "SECTION/new.html", "id-draft/a\\b"):
            with self.subTest(path=path):
                head = self.approve({"additions": [{**self.add, "path": path}]})
                self.assert_fail(self.check(self.base, head, "setup/approval-sample"))

    def test_duplicates_collisions_and_bad_schema(self):
        for policy in (
            {"additions": [self.add, self.add]},
            {"additions": [self.add, {**self.add, "path": self.path.upper()}]},
            {"additions": [self.add, {**self.add, "path": self.path + "/x"}]},
            {"additions": [{**self.add, "sha256": "bad"}]},
            {"additions": [{**self.add, "mode": "100755"}]},
            {"additions": []}, {"additions": [self.add], "extra": True},
            {"additions": [self.add], "replacements": "wrong"},
            {"additions": [{**self.add, "path": f"id-draft/{i}.zip"} for i in range(101)]},
        ):
            with self.subTest(policy=str(policy)[:100]):
                head = self.approve(policy)
                self.assert_fail(self.check(self.base, head, "setup/approval-sample"))


if __name__ == "__main__":
    unittest.main()
