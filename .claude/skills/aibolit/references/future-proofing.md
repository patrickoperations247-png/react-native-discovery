# Future-proofing checklist (five-year view)

Dates are end of upstream support. Confirm at https://endoflife.date before relying on them.

| Runtime | Version → support ends |
|---|---|
| Python | 3.11 → Oct 2027 · 3.12 → Oct 2028 · 3.13 → Oct 2029 · 3.14 → Oct 2030 |
| PostgreSQL | 16 → Nov 2028 · 17 → Nov 2029 · 18 → Nov 2030 |
| PowerShell | Windows PowerShell 5.1 ships with Windows; PowerShell 7 LTS releases get about 3 years |

## Checks to run

1. **Find every version pin:** `Dockerfile` `FROM`, compose `image:`, CI matrices,
   `requires-python`, README install steps.
2. **Look up current releases:**
   - Docker Hub tags: `curl -s "https://hub.docker.com/v2/repositories/<ns>/<repo>/tags?page_size=100&ordering=last_updated"`
     (use `library/<name>` for official images).
   - PyPI: `pip index versions <package>`.
   Prefer a release at least two weeks old, and pin an exact tag rather than a moving one
   (`pg16`, `latest`).
3. **Test on the newest runtime you plan to ship:**
   `uv python install 3.14 && uv venv -p 3.14 /tmp/v && uv pip install -p /tmp/v/bin/python -e '.[dev]'`,
   then run the full suite with the test services required.
4. **Pin everything for reproducibility:**
   `uv pip compile --universal --python-version <min> pyproject.toml -o constraints.txt`,
   then install with `pip install -c constraints.txt ...`. Regenerate yearly and run the
   checks.
5. **Offline or air-gapped servers:** build a wheelhouse for the target
   (`pip download --no-deps --only-binary=:all: --platform win_amd64 --python-version 3.13 <pins> setuptools`),
   then install with `pip install --no-index --find-links <dir> -c constraints.txt`.
   Strip environment markers first (catalog case 10).
6. **Deprecations:** run the tests with `-W error`; read every deprecation message for
   the named replacement.
7. **Growth and retention:** list every table or file that only ever grows (logs, audit,
   caches, uploads) and give each a retention command or policy.
8. **Write the upkeep down:** a README table of pins and end dates, plus a once-a-year
   routine (regenerate pins, bump tags, run the checks).
