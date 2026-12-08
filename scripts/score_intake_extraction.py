#!/usr/bin/env python3
"""Score the rules-based intake extractor against the sample client statements.

Usage:
    python scripts/score_intake_extraction.py            # score and list misses
    python scripts/score_intake_extraction.py --quiet    # score only

Each case in tests/fixtures/intake_extraction_cases.json is one client statement
and the value one field should get. A case passes when the field is suggested
with exactly that value, or stays empty when the expected value is null.
Exits with status 1 if any case fails.
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "tests" / "fixtures" / "intake_extraction_cases.json"
sys.path.insert(0, str(ROOT))

from judicex_memory_os.intake_extraction import INTAKE_PROFILES, suggestions  # noqa: E402


def load_cases(path=CASES):
    return json.loads(Path(path).read_text(encoding="utf-8"))["cases"]


def run_case(case):
    """Return (passed, what the extractor gave)."""
    fields = INTAKE_PROFILES[case["profile"]][1]
    if case["field"] not in fields:
        return False, "field does not exist"
    field = suggestions([{"text": case["text"]}], fields=fields)[case["field"]]
    got = field["value"] if field["status"] == "suggested" else None
    if field["status"] == "conflicting":
        got = " | ".join(c["value"] for c in field["candidates"])
    return got == case["expect"] and field["status"] != "conflicting", got


def score(cases):
    totals = defaultdict(lambda: [0, 0])
    misses = []
    for case in cases:
        passed, got = run_case(case)
        key = f'{case["profile"]}.{case["field"]}'
        totals[key][0] += passed
        totals[key][1] += 1
        if not passed:
            misses.append((case, got))
    return totals, misses


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    sys.stdout.reconfigure(encoding="utf-8")
    cases = load_cases()
    totals, misses = score(cases)
    width = max(map(len, totals))
    for key, (passed, total) in totals.items():
        print(f"{key:<{width}}  {passed:>3}/{total:<3}")
    passed = len(cases) - len(misses)
    print(f"\n{'overall':<{width}}  {passed:>3}/{len(cases):<3}  {100 * passed / len(cases):.0f}%")
    if misses and "--quiet" not in argv:
        print("\nMisses:")
        for case, got in misses:
            print(f'  {case["profile"]}.{case["field"]}: {case["text"]!r}\n'
                  f'    expected {case["expect"]!r}, got {got!r}')
    return 1 if misses else 0


if __name__ == "__main__":
    raise SystemExit(main())
