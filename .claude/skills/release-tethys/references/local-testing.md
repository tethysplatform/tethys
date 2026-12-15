# Fixing coverage gaps and testing a release branch locally

Read this when phase 1 finds coverage below 100%, or whenever you need to run the test suite on a release branch (a coverage fix, the prep PR, a patch branch) before pushing it.

## 1. Find the missing lines

```bash
python3 .claude/skills/release-tethys/scripts/release_info.py coverage-gaps <run-id>
```

`<run-id>` is the newest `tethys.yml` run on the branch (`gh run list --repo tethysplatform/tethys --workflow tethys.yml --branch main --limit 1`). The script reads the Tests job that uploads to Coveralls (the one the `coveralls` step's condition selects), parses its coverage table, and blames each missed range back to the PR that added it. It needs the run's head commit in your clone (`git fetch <up>`), or the `prs` lists come back empty with a warning.

Every Tests job prints a coverage table, but the numbers can differ slightly between Python/Django versions; the Coveralls job is the one that decides the reported percentage.

## 2. Make a branch in a worktree

```bash
git fetch <up> main
git worktree add --no-track -b <topic>-coverage ../tethys-<topic>-coverage <up>/main
```

Don't start the branch name with `release`: CI treats `release*` branches as release branches.

## 3. Set up an isolated test environment

The tests need a Python environment with Tethys's dependencies (the user's usual Tethys conda environment works) plus a configured portal with a migrated database. Two traps:

- **The editable install points at the user's main checkout, not your worktree.** Unless `PYTHONPATH=<worktree>` is set, the tests import the main checkout's code and test the wrong thing.
- **pytest-django needs a migrated database.** Without one, `django.setup()` fails during collection with errors like `no such table: cookie_consent_cookiegroup`. Don't touch the user's own portal config; make a throwaway one:

  ```bash
  export TETHYS_HOME=<scratch>/tethys_home
  tethys gen portal_config --overwrite
  PYTHONPATH=<worktree> python <worktree>/tethys_portal/manage.py migrate --noinput   # SQLite by default
  ```

The full suite also imports `rasterio` and `large_image_source_rasterio`, which CI installs separately (see the Tests job's `pip install` line). If the environment lacks them, install them into a scratch directory with `pip install --target <scratch>/extra-site rasterio large_image_source_rasterio` and add that directory to `PYTHONPATH`, rather than changing the user's environment.

## 4. Run the tests from outside the worktree

Your shell may start each command in the user's main checkout, and running from there has more traps:

- `python -m pytest` puts the current directory first on `sys.path`, so it imports the main checkout's source and coverage measures nothing. Run the environment's `pytest` executable instead.
- `--cov=<package>` is resolved against the current directory. Give the absolute worktree path.
- `pyproject.toml` sets `addopts = "-s --cov"`, which measures the whole package; override it with `-o addopts=` when you only want specific files.
- `[tool.coverage.report]` sets `skip_covered = true`, so a fully covered file disappears from the terminal report. Absence from the table means covered; check with `--cov-report=json` if in doubt.

Targeted check of the files you're fixing:

```bash
env TETHYS_HOME=<scratch>/tethys_home PYTHONPATH=<worktree>:<scratch>/extra-site \
  <env>/bin/pytest -c <worktree>/pyproject.toml --rootdir <worktree> -p no:cacheprovider -o addopts= \
  --cov=<worktree> --cov-config=<worktree>/pyproject.toml --cov-report=term-missing \
  <worktree>/tests/unit_tests/<test files>
```

Before pushing, run the whole suite the same way with `<worktree>/tests/unit_tests`, plus the lint checks CI runs on the whole tree: `flake8 --config <worktree>/tox.ini <worktree>` and `black --check <worktree>`.

If pytest crashes (for example, a segfault) only when coverage is on, try another environment with a different Python or coverage version before debugging the tests; CI is the source of truth.

## 5. Write the tests

Write focused unit tests for each missed branch, next to the existing tests for that module (`tests/unit_tests/test_<package>/...`). Prefer patching the narrowest seam (the one call that decides the branch) over broad mocks. Commit the tests separately from release prep so the PR is easy to review.

## 6. Push and open the PR

After the full suite and lint checks pass on the committed tree, ⛔ ask the user before pushing and opening the PR (pushing is outward-facing, like every push in the release):

```bash
git -C <worktree> push -u <up> <topic>-coverage
gh pr create --repo tethysplatform/tethys --base main --head <topic>-coverage \
  --title "Add tests for <topic> coverage gaps" --label "continuous integration" --body "<the gaps and the tests>"
```

The `continuous integration` label keeps the PR out of the release notes (#1310 and #1328 are precedents). If the release prep PR depends on it, stack the prep PR on this branch (SKILL.md phase 3).
