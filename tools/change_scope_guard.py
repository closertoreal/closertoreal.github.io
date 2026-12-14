#!/usr/bin/env python3
"""Strict guard: HEAD must equal BASE with only explicitly approved replacements."""
from __future__ import annotations
import argparse
import json
import hashlib
import re
import subprocess
import sys
from pathlib import PurePosixPath

PROTECTED = (".github/", ".change-control/", "tools/")


def git(*args: str) -> bytes:
    p = subprocess.run(["git", *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    if p.returncode:
        raise ValueError(f"git {' '.join(args[:3])} failed: {p.stderr.decode('utf-8', 'replace').strip()}")
    return p.stdout


def manifest(rev: str) -> dict[str, tuple[str, str, str]]:
    result = {}
    raw = git("ls-tree", "-r", "-z", rev)
    for rec in raw.split(b"\0"):
        if not rec:
            continue
        attr, name = rec.split(b"\t", 1)
        mode, kind, sha = attr.decode("ascii").split(" ")
        path = name.decode("utf-8")
        result[path] = (mode, kind, sha)
    return result


def valid_path(p: str) -> bool:
    parts = PurePosixPath(p).parts
    return (p and not p.startswith("/") and "\\" not in p
            and all(x not in ("", ".", "..") for x in parts)
            and all(not p.startswith(prefix) for prefix in PROTECTED))


MAX_REPLACEMENTS = 20
MAX_ADDITIONS = 100
MAX_APPROVAL_BYTES = 256_000


def valid_addition_path(path: str) -> bool:
    # Conservative portable names. No hidden files, aliases, control chars,
    # Git metadata, infrastructure or site-root build configuration.
    if not isinstance(path, str) or not valid_path(path):
        return False
    parts = path.split("/")
    if not all(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", p) and not p.endswith(".") for p in parts):
        return False
    if parts[0].casefold() == "tools":
        return False
    if len(parts) < 2:
        return False  # New content belongs to a named section, not the build root.
    return True


def approval_additions(policy, mbase):
    """Validate both approval schemas and return exact path -> SHA-256 for additions."""
    if not isinstance(policy, dict) or not policy or not set(policy) <= {"replacements", "additions"}:
        raise ValueError("Spec must contain replacements and/or additions only.")
    edits = policy.get("replacements", [])
    adds = policy.get("additions", [])
    if not isinstance(edits, list) or len(edits) > MAX_REPLACEMENTS:
        raise ValueError("Invalid replacement count.")
    if not isinstance(adds, list) or len(adds) > MAX_ADDITIONS or not (edits or adds):
        raise ValueError("Invalid addition count or empty approval.")
    approved = {}
    # Include existing paths to reject file/directory collisions, including case aliases.
    occupied = {p.casefold(): p for p in mbase}
    directories = {}
    for p in mbase:
        parts = p.split("/")
        for n in range(1, len(parts)):
            d = "/".join(parts[:n])
            directories.setdefault(d.casefold(), set()).add(d)
    for i, entry in enumerate(adds, 1):
        if not isinstance(entry, dict) or set(entry) != {"path", "sha256"}:
            raise ValueError(f"Addition {i} must have path and sha256.")
        path, digest = entry["path"], entry["sha256"]
        if not valid_addition_path(path) or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError(f"Invalid addition {i} (path/sha256).")
        key = path.casefold()
        if key in occupied or key in directories:
            raise ValueError(f"Addition already exists or conflicts: {path}")
        parts = path.split("/")
        for n in range(1, len(parts)):
            d = "/".join(parts[:n])
            k = d.casefold()
            if k in occupied or (k in directories and directories[k] != {d}):
                raise ValueError(f"Addition parent conflicts: {path}")
        occupied[key] = path
        for n in range(1, len(parts)):
            d = "/".join(parts[:n])
            directories.setdefault(d.casefold(), set()).add(d)
        approved[path] = digest
    return approved


def run(base: str, head: str, spec_file: str) -> int:
    try:
        from pathlib import Path
        raw = Path(spec_file).read_bytes()
        if len(raw) > MAX_APPROVAL_BYTES:
            raise ValueError("Approval JSON is too large.")
        policy = json.loads(raw.decode("utf-8"))
        mbase, mhead = manifest(base), manifest(head)
        additions = approval_additions(policy, mbase)
        edits = policy.get("replacements", [])
        expected = {}
        for i, e in enumerate(edits, start=1):
            if not isinstance(e, dict) or set(e) != {"path", "old", "new"}:
                raise ValueError(f"Replacement {i} must have path, old, new.")
            path, old, new = e["path"], e["old"], e["new"]
            if (not isinstance(path, str) or not valid_path(path)
                    or not isinstance(old, str) or not isinstance(new, str)
                    or not old or old == new):
                raise ValueError(f"Invalid replacement {i} (path/old/new).")
            if path not in mbase or mbase[path][1] != "blob" or mbase[path][0] != "100644":
                raise ValueError(f"Target file must be a regular tracked text file: {path}")
            if path not in expected:
                original = git("show", f"{base}:{path}")
                try:
                    expected[path] = original.decode("utf-8")
                except UnicodeDecodeError:
                    raise ValueError(f"Cannot edit non-UTF8 file: {path}") from None
            n = expected[path].count(old)
            if n != 1:
                raise ValueError(f"{path}: approved old text found {n} times (need exactly 1) at replacement {i}.")
            expected[path] = expected[path].replace(old, new, 1)

        all_paths = set(mbase) | set(mhead)
        unexpected = sorted(p for p in all_paths if p not in expected and p not in additions and mbase.get(p) != mhead.get(p))
        modified = sorted(p for p in expected if mbase.get(p) != mhead.get(p))
        if unexpected:
            print("FAIL: unapproved file changes:")
            for p in unexpected:
                print(" -", p)
        if set(modified) != set(expected):
            print("FAIL: approved replacements were not all applied:")
            for p in sorted(set(expected) - set(modified)):
                print(" -", p)
        mismatched = []
        for p, intended in expected.items():
            if p not in mhead or mhead[p][:2] != mbase[p][:2]:
                mismatched.append(p + " (missing file or changed mode)")
                continue
            actual = git("show", f"{head}:{p}")
            if actual != intended.encode("utf-8"):
                mismatched.append(p)
        if mismatched:
            print("FAIL: changed file differs from the exact approved result:")
            for p in mismatched:
                print(" -", p)
        addition_errors = []
        for path, digest in additions.items():
            if mhead.get(path, ())[:2] != ("100644", "blob"):
                addition_errors.append(path + " (missing or not a regular non-executable file)")
                continue
            if hashlib.sha256(git("show", f"{head}:{path}")).hexdigest() != digest:
                addition_errors.append(path + " (SHA-256 mismatch)")
        if addition_errors:
            print("FAIL: approved additions differ:")
            for path in addition_errors:
                print(" -", path)
        if unexpected or mismatched or addition_errors or set(modified) != set(expected):
            return 1
        print(f"PASS: {len(edits)} exact replacement(s) in {len(expected)} file(s); "
              f"{len(additions)} exact addition(s); all other tracked bytes/modes unchanged.")
        return 0
    except (ValueError, OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        print(f"FAIL: {exc}")
        return 1


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base", required=True, help="Trusted base Git commit")
    ap.add_argument("--head", required=True, help="Candidate Git commit")
    ap.add_argument("--spec", required=True, help="Approved JSON file obtained from the trusted base")
    args = ap.parse_args()
    sys.exit(run(args.base, args.head, args.spec))
