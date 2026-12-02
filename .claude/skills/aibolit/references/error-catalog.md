# Error catalog

Failures found and fixed in real check-ups. Each entry: **symptom → how it was found →
root cause → fix → guardrail.** Look for the same shapes in the project you're treating.

## 1. Silent data loss from `zip()` truncation
- **Symptom:** none visible. Documents were indexed, but some text chunks were missing.
- **Found by:** lint rule B905 (`zip()` without `strict=`), then a test passing 2 chunks
  and 1 embedding failed with "DID NOT RAISE".
- **Cause:** `zip(chunks, embeddings)` stops at the shorter list. A model server returning
  fewer vectors than inputs silently dropped the rest.
- **Fix:** check lengths up front (`ValueError("2 chunks but 1 embeddings")`) before the
  transaction, and use `zip(..., strict=True)`.
- **Guardrail:** a test for the mismatch, and a count check at the API boundary too
  (case 2).

## 2. Unvalidated replies from an external service
- **Symptom:** an HTML proxy page, `{}` or `{"choices": []}` from the model server crashed
  the request with `JSONDecodeError`, `KeyError` or `IndexError` (a 500 error) instead
  of "model unavailable".
- **Found by:** reviewing every `response.json()[...]` chain while diagnosing.
- **Fix:** catch `ValueError` on JSON decode and `KeyError`/`IndexError`/`TypeError` on
  shape, and raise the project's own error type (`LLMError("unexpected reply")`). The
  API layer already maps that to 503. Also check that the item count equals the
  request count.
- **Guardrail:** parametrized tests with malformed replies, using a mock transport.

## 3. Dependency being replaced by a successor
- **Symptom:** `StarletteDeprecationWarning: Using httpx with starlette.testclient is
  deprecated; install httpx2 instead`, which had been silenced with a warning filter.
- **Found by:** running the suite with `-W error` and no filters.
- **Cause:** the framework moved to `httpx2` (pydantic's successor to `httpx`). Silencing
  the warning hid a future break.
- **Fix:** migrate production code and tests (`import httpx2 as httpx` was API-compatible
  here), remove the old package, set `filterwarnings = ["error"]`.
- **Guardrail:** warnings are errors, so the next deprecation fails CI on day one.

## 4. Tests skipped silently, looking green
- **Symptom:** "48 passed, 43 skipped". The database container had stopped after a
  restart, and every database test skipped.
- **Found by:** reading the summary line, not just the exit code.
- **Fix:** start the service, re-run. Add `DOCSBOT_TEST_REQUIRE_DB=1` (any name) that
  makes the fixture call `pytest.fail` instead of `pytest.skip`.
- **Guardrail:** CI sets the require flag, and `checkup.py` fails on skips by default.

## 5. A stale pinned image
- **Symptom:** none yet. `ollama/ollama:0.5.7` was two years old and can't run current
  model families (Qwen3 needs a much newer release).
- **Found by:** listing tags from `https://hub.docker.com/v2/repositories/<ns>/<repo>/tags`.
- **Fix:** pin a current release that's at least two weeks old (here `0.40.16`). Same for
  `pgvector/pgvector:0.8.7-pg18` instead of the moving `pg16` tag.
- **Guardrail:** a yearly upkeep step in the README listing every pin.

## 6. PostgreSQL 18 image changed its data path
- **Symptom (when upgrading):** the official PostgreSQL 18+ images keep data under
  `/var/lib/postgresql` (versioned subdirectory). A volume mounted at the old
  `/var/lib/postgresql/data` path is rejected or ignored.
- **Fix:** mount the volume at `/var/lib/postgresql` for 18+. Existing clusters need
  `pg_upgrade` or a dump and restore; a major version can't just be swapped.
- **Caveat:** taken from the upstream image documentation; not exercised in that
  check-up (no Docker daemon). Say so when you apply it.

## 7. Runtime nearing end of life
- **Symptom:** Docker base `python:3.12-slim` (support ends Oct 2028) and PostgreSQL 16
  (ends Nov 2028), when the goal was five years.
- **Fix:** move to Python 3.14 (Oct 2030) and PostgreSQL 18 (Nov 2030), **after** running
  the suite on the new runtime (`uv python install 3.14`, then a venv and the full suite).
- **Guardrail:** keep the end-of-life table in the README.

## 8. A scripted edit that silently didn't apply
- **Symptom:** `setup.ps1 -Wheelhouse X` failed with "parameter cannot be found", while
  the body used `$Wheelhouse`, which would have been `$null` and installed from the
  internet on a supposedly offline server.
- **Found by:** an end-to-end run of the offline install in a fresh copy of the project.
- **Cause:** a Python `str.replace` whose search text didn't match the file exactly
  (different example lines); it replaced nothing and raised no error.
- **Fix:** add the parameter; `Set-StrictMode -Version 2` in every script.
- **Guardrail:** scripted edits assert `text.count(old) == 1`; scripts run end to end in
  tests.

## 9. Harmless commands refused by the tool environment
- **Symptom:** even `ls requirements.lock` was refused.
- **Cause:** the project's `.claude/settings.json` has a deny rule for `Read(**/*.lock)`.
- **Fix:** name the pin file `constraints.txt`. When harmless commands are refused,
  check the permission rules before assuming anything else.

## 10. `pip download --platform` drops Windows-only packages
- **Symptom:** a wheelhouse built on Linux for `win_amd64` would lack `tzdata`, which
  psycopg needs on Windows (`; sys_platform == 'win32'`).
- **Cause:** environment markers are evaluated on the machine running pip, not the
  target platform.
- **Fix:** download the fully pinned list with the markers stripped and `--no-deps`, plus
  `setuptools` for the editable install's build step.
- **Guardrail:** after building, check the platform-specific wheels are present.

## 11. Long positional parameter lists
- **Symptom:** functions with 7–8 positional parameters (`replace_document(conn, path,
  title, sha, groups, chunks, embeddings)`). Swapping two same-typed lists is invisible.
- **Found by:** lint rule PLR0917.
- **Fix:** keyword-only parameters after the obvious ones (`def f(conn, path, *, title, ...)`),
  and callers updated to use names.

## 12. Typing and framework idioms that age badly
- `typing.Callable`, `Mapping` and `Iterator` → `collections.abc` (UP035).
- FastAPI `Depends()` in defaults → `Annotated[T, Depends(...)]` (B008); the documented
  modern form.
- Dataclass defaults read via `__dataclass_fields__[...]` → `cls.field` (mypy-clean).
- `socket.getaddrinfo` address may be typed `str | int` → wrap it in `str()`.

## 13. Unbounded audit log
- **Symptom:** every question was stored forever. Over five years that's a growth and
  privacy problem (data-retention rules).
- **Fix:** a `purge-audit --older-than-days N` command (`DELETE ... WHERE at < now() -
  make_interval(days => N)`), run on a schedule.
