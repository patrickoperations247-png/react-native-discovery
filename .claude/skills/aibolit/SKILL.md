---
name: aibolit
description: Full health check and repair for a codebase, "Doctor Aibolit" style. Runs every checker (tests with warnings as errors, lint, types, dependency audit), confirms the tests really ran, looks ahead about five years (runtime end-of-life, stale pinned versions, deprecated libraries), then fixes each real problem test-first and adds a guardrail so it can't come back. Use this whenever someone asks to check, audit, diagnose, harden, future-proof, "repair anything needed", run a "test checker", or make a project last for years, especially Python services, PostgreSQL apps and PowerShell deployment scripts, even if they don't say "audit".
---

# Aibolit: examine, diagnose, treat, prevent

The aim is a project that is actually healthy, not one that looks green. Most of the
damage found in real check-ups was silent: data dropped without an error, tests
skipped without anyone noticing, an edit that never applied. So every step below is
about making silent failures loud.

## 1. Examine (gather evidence before changing anything)

Run `scripts/checkup.py` from the project root, or the equivalent by hand:

```bash
python <skill-dir>/scripts/checkup.py --package <pkg_dir> --tests tests
```

It runs, in the project's own environment:
- **tests with every warning treated as an error** (`pytest -W error -rs`). Deprecations
  are the earliest warning of breakage years ahead, so treat them as findings.
- **skip count.** A suite that passes with many skips probably didn't test anything.
  Find out why tests skipped (a database or service down, a missing tool) and fix
  that before you believe a green run.
- **lint** (`ruff check`), **types** (`mypy`) and **known vulnerabilities** (`pip-audit`).

Then look ahead (see `references/future-proofing.md`):
- **Runtime end-of-life:** Python, PostgreSQL and Node versions in Dockerfiles, CI and
  docs, compared with their support end dates.
- **Pinned versions:** image tags and package pins. Check the registry for what's
  current (Docker Hub's tags API works without login). A two-year-old pin can be
  unable to run current models or formats.
- **Successor libraries:** a dependency's deprecation message often names its
  replacement (e.g. Starlette pointing from `httpx` to `httpx2`).
- **Unbounded growth:** logs, audit tables and caches with no retention, which become
  both a disk problem and a privacy problem over years.

## 2. Diagnose (separate real bugs from noise)

Sort every finding into:
- **Bug:** wrong results, data loss, crashes, security. Fix these.
- **Time bomb:** works today, breaks on a known future date or release (EOL runtime,
  deprecated API, stale pin). Fix these too; that's the five-year part.
- **Hygiene:** style or typing nits. Fix the cheap ones, don't let them crowd out bugs.

Lint rules are leads, not verdicts. For example `zip()` without `strict=` looks like a
style nit, but it was hiding silent data loss (see `references/error-catalog.md`, case 1).
Check what each warning means in context.

## 3. Treat (one finding at a time, test first)

For each bug or time bomb:
1. Write a test that reproduces it and **watch it fail for the right reason**. A
   "DID NOT RAISE" failure is often the proof that the bug is real.
2. Make the smallest fix that passes it.
3. Re-run the **whole** suite with warnings as errors, plus lint and types.

When you edit files with scripts (sed, Python `str.replace`, regex), **check that each
replacement matched**. `str.replace` and `sed` do nothing, silently, when the pattern
is absent. Assert the match count, or re-read the changed lines. An end-to-end test
caught exactly this once: a parameter was never added, PowerShell treated the
undefined variable as `$null`, and the offline install would have gone online.

If an install, upgrade or tool is blocked by permissions, don't route around it.
Note what couldn't be verified and tell the user.

## 4. Prevent (add a guardrail per fix)

A fix without a guardrail tends to come back. Typical guardrails:

| Problem class | Guardrail |
|---|---|
| Deprecations creeping in | `filterwarnings = ["error"]` in pytest config |
| Tests silently skipping | an env flag that turns "service unavailable" skips into failures in CI |
| Mismatched parallel lists | `zip(..., strict=True)` plus an explicit length check with a clear message |
| External API returns junk | wrap parsing and shape errors in one domain error type |
| Swapped positional arguments | keyword-only parameters (`*`) after the obvious ones |
| PowerShell typo'd variables | `Set-StrictMode -Version 2` |
| Unreproducible installs | a full pinned constraints file, plus a wheelhouse for offline servers |
| Runtime EOL | pin to the newest stable runtime and run the suite on it (`uv python install 3.x`) |

## 5. Report

Tell the user, in plain language:
- each problem found, why it mattered, and the fix (with the test that proves it)
- what was checked and found fine (e.g. "no known vulnerabilities")
- **what could not be verified** (no Docker daemon, blocked install, Windows-only
  cmdlets) so nobody mistakes "not tested" for "works"
- the upkeep schedule: what to re-check yearly and when the pinned runtimes expire

## Reference files

- `references/error-catalog.md`: the concrete failures found so far, each with symptom,
  how it was found, root cause, fix and guardrail. Read it during Diagnose, since the
  same patterns recur across projects.
- `references/future-proofing.md`: support end dates and the version checks to run.
  Verify dates at endoflife.date when they matter.
- `scripts/checkup.py`: runs the examination and prints one summary. Exits non-zero
  if anything fails or tests were skipped (unless `--allow-skips` is passed).
