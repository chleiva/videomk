#!/usr/bin/env python3
"""Verify the test-evidence hash chain and file hashes. Exit 1 on any tampering."""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import evidence_lib as E  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", default=E.REPO_ROOT)
    a = ap.parse_args(argv)
    errors, n, head, acknowledged = E.verify_detail(a.root)
    for k in acknowledged:
        fork = f", a second ledger that grew from line {k['fork_line']}" if k.get("fork_line") else ""
        print(f"RE-ANCHORED: chain break at line {k['line']}{fork}; acknowledged at line {k['anchor_line']} "
              f"by {k['by']} on {k['ts']}: {k['notes']}")
    for r in E.redaction_report(a.root):
        what = ", ".join([f"line {n}" for n in r["lines"]] + r["files"])
        print(f"REDACTED: {what}; record at line {r['anchor_line']} by {r['by']} on {r['ts']}: {r['notes']}")
    for e in errors:
        print("TAMPERING/ERROR:", e)
    if errors:
        print(f"FAILED: {len(errors)} problem(s) in {n} ledger entries")
        return 1
    state = "chain intact" if not acknowledged else f"chain intact apart from {len(acknowledged)} re-anchored break(s)"
    print(f"OK: {n} ledger entries, {state}. head={head}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
