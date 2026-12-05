#!/usr/bin/env python3
"""Validate result.json against the actual case contract; no third-party packages."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from case_io import load_json, validate_result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", default="/input/case.json")
    parser.add_argument("--result", default="/app/output/result.json")
    args = parser.parse_args()
    case = load_json(args.case)
    result = load_json(args.result)
    errors, warnings = validate_result(case, result)
    report = {"valid": not errors, "errors": errors, "warnings": warnings,
              "result": str(Path(args.result)), "case": str(Path(args.case))}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
