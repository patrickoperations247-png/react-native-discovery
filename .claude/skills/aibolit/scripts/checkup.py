#!/usr/bin/env python3
"""Aibolit check-up: run every available checker in a Python project and summarise.

Runs tests with all warnings as errors (and counts skips), ruff, mypy and pip-audit
with the project's own interpreter. Missing tools are reported, not fatal.
Exit code 1 if any check fails, or if tests were skipped (unless --allow-skips).

Usage (from the project root):
    python checkup.py [--python .venv/bin/python] [--package mypkg] [--tests tests]
"""

import argparse
import re
import subprocess
import sys
from pathlib import Path

PASS, FAIL, WARN, NA = "PASS", "FAIL", "WARN", "n/a"


def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


def _has(python: str, module: str) -> bool:
    return _run([python, "-c", f"import {module}"]).returncode == 0


def _guess_package() -> list[str]:
    if Path("src").is_dir():
        return ["src"]
    return sorted(
        str(p.parent) for p in Path(".").glob("*/__init__.py")
        if p.parent.name not in {"tests", "test"}
    )


def check_tests(python: str, tests: str, allow_skips: bool) -> tuple[str, str]:
    if not _has(python, "pytest"):
        return NA, "pytest not installed in this environment"
    proc = _run([python, "-m", "pytest", "-q", "-W", "error", "-rfEs",
                 "-p", "no:cacheprovider", tests])
    lines = (proc.stdout + proc.stderr).splitlines()
    summary = next((ln.strip("= ") for ln in reversed(lines)
                    if re.search(r"\d+ (passed|failed|error|skipped)|no tests ran", ln)),
                   "no summary line")
    skipped = int(m.group(1)) if (m := re.search(r"(\d+) skipped", summary)) else 0
    reasons = sorted({re.sub(r"^SKIPPED \[\d+\] ", "", ln)[:100]
                      for ln in lines if ln.startswith("SKIPPED")})
    detail = summary + "".join(f"\n      skip reason: {r}" for r in reasons[:3])
    if proc.returncode != 0:
        failing = [ln for ln in lines if ln.startswith(("FAILED", "ERROR"))][:5]
        return FAIL, detail + "".join(f"\n      {ln[:110]}" for ln in failing)
    if skipped and not allow_skips:
        return FAIL, detail + "\n      (skips hide untested code; fix the cause or pass --allow-skips)"
    return PASS, detail


def check_ruff(python: str, targets: list[str]) -> tuple[str, str]:
    if not _has(python, "ruff"):
        return NA, "ruff not installed (pip install ruff)"
    proc = _run([python, "-m", "ruff", "check", "--output-format", "concise", *targets])
    out = proc.stdout.strip().splitlines()
    return (PASS, "no findings") if proc.returncode == 0 else (FAIL, "\n      ".join(out[-8:]))


def check_mypy(python: str, packages: list[str]) -> tuple[str, str]:
    if not _has(python, "mypy"):
        return NA, "mypy not installed (pip install mypy)"
    proc = _run([python, "-m", "mypy", *packages])
    out = proc.stdout.strip().splitlines()
    return (PASS if proc.returncode == 0 else FAIL), "\n      ".join(out[-6:])


def check_audit(python: str) -> tuple[str, str]:
    if not _has(python, "pip_audit"):
        return NA, "pip-audit not installed (pip install pip-audit)"
    proc = _run([python, "-m", "pip_audit", "--progress-spinner", "off"])
    text = proc.stdout + proc.stderr
    if "No known vulnerabilities found" in text:
        return PASS, "no known vulnerabilities"
    if re.search(r"Found \d+ known vulnerabilit", text):
        return FAIL, "\n      ".join(text.strip().splitlines()[-8:])
    return WARN, "could not complete (offline?): " + text.strip().splitlines()[-1][:100]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--python", default=sys.executable,
                    help="interpreter of the project's environment (default: this one)")
    ap.add_argument("--package", action="append",
                    help="source package or folder for lint and types (repeatable)")
    ap.add_argument("--tests", default="tests")
    ap.add_argument("--allow-skips", action="store_true")
    args = ap.parse_args()

    packages = args.package or _guess_package()
    lint_targets = packages + ([args.tests] if Path(args.tests).exists() else [])
    results = [
        ("tests (-W error)", *check_tests(args.python, args.tests, args.allow_skips)),
        ("lint (ruff)", *check_ruff(args.python, lint_targets)),
        ("types (mypy)", *(check_mypy(args.python, packages) if packages
                           else (NA, "no package found; pass --package"))),
        ("vulnerabilities", *check_audit(args.python)),
    ]
    print("Aibolit check-up")
    for name, status, detail in results:
        print(f"  [{status:>4}] {name}: {detail}")
    failed = any(status == FAIL for _, status, _ in results)
    print("Result:", "needs treatment" if failed else "healthy (see n/a and WARN lines)")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
