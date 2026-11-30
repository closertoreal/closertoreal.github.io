#!/usr/bin/env python3
"""Route master/NEW PRs using trusted default-branch code and target-base approvals."""
import argparse
import re
import tempfile
from pathlib import Path

from change_scope_guard import git, manifest, run
from validate_scope_approval import check

ALLOWED_TARGETS = {"master", "NEW"}
ID = r"[a-z][a-z0-9-]{2,63}"


def check_pr(base, head, base_branch, head_branch, head_repo, repo):
    try:
        if base_branch not in ALLOWED_TARGETS:
            raise ValueError("Unsupported target branch")
        if head_repo != repo:
            raise ValueError("Only same-repository approved branches are supported")
        approval = re.fullmatch("setup/approval-(" + ID + ")", head_branch)
        if approval:
            return check(base, head, approval.group(1))
        approved = re.fullmatch("approved/(" + ID + ")", head_branch)
        if not approved:
            raise ValueError("Branch must be approved/<id> or setup/approval-<id>")
        path = ".change-control/approvals/" + approved.group(1) + ".json"
        if manifest(base).get(path, ())[:2] != ("100644", "blob"):
            raise ValueError("No trusted pre-approved manifest in target base: " + path)
        # Read the manifest from the exact target commit, never from HEAD
        # or from the default-branch working tree.
        data = git("show", f"{base}:{path}")
        if len(data) > 256_000:
            raise ValueError("Approval JSON is too large")
        with tempfile.TemporaryDirectory() as tmp:
            spec = Path(tmp) / "approval.json"
            spec.write_bytes(data)
            return run(base, head, str(spec))
    except (OSError, ValueError) as exc:
        print(f"FAIL: {exc}")
        return 1


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("base", "head", "base-branch", "head-branch", "head-repo", "repo"):
        p.add_argument("--" + name, required=True)
    raise SystemExit(check_pr(**vars(p.parse_args())))
