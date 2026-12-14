# After the release is published

Read this during phase 8 (verify artifacts), or whenever a release build or package needs attention.

## What publishing a release triggers

Publishing the GitHub release creates the tag. Pushing the tag starts `.github/workflows/tethys-release.yml`, which runs these jobs:

| Job | Publishes | Notes |
| --- | --- | --- |
| `docker-build` | `tethysplatform/tethys-core:<version>-py<py>-dj<dj>` on Docker Hub | One image per Python × Django combination in its matrix. |
| `conda-build` | `tethys-platform` and `micro-tethys-platform` on the `tethysplatform` Anaconda channel | Pre-release versions go to the `dev` label. |
| `pypi-build`, `pypi-publish` | `tethys-platform` on PyPI | Trusted publishing; no token or manual upload. |

The conda-forge package is separate. It's built from the feedstock (below), not by this workflow.

```bash
gh run list --repo tethysplatform/tethys --workflow tethys-release.yml --limit 3
gh run watch <run-id> --repo tethysplatform/tethys --exit-status
```

## Checking each artifact

```bash
# PyPI: the version should be listed
curl -s https://pypi.org/pypi/tethys-platform/json | python3 -c "import json,sys; print('<version>' in json.load(sys.stdin)['releases'])"

# Docker Hub: one tag per matrix combination
curl -s "https://hub.docker.com/v2/repositories/tethysplatform/tethys-core/tags?page_size=50&name=<version>" | python3 -c "import json,sys; [print(t['name']) for t in json.load(sys.stdin)['results']]"

# Anaconda tethysplatform channel
conda search -c tethysplatform "tethys-platform==<version>"

# Read the Docs: stable should show the new version
curl -s https://docs.tethysplatform.org/en/stable/ | grep -o "Tethys Platform [0-9.]*" | head -1
```

If `conda` isn't installed, open https://anaconda.org/tethysplatform/tethys-platform/files instead.

## conda-forge feedstock

The `regro-cf-autotick-bot` usually opens a version-bump PR on https://github.com/conda-forge/tethys-platform-feedstock within a few hours of the tag. A feedstock maintainer reviews and merges it, and conda-forge then builds and uploads the package.

```bash
gh pr list --repo conda-forge/tethys-platform-feedstock --state all --limit 5
```

**The bot only changes the version and sha256.** Read the bot PR (or your own) against what changed in this release. It needs more commits when:

- The minimum Python version changed. `recipe/meta.yaml` sets `{% set python_min = "3.X.*" %}`; it has to match `requires-python` in Tethys's `pyproject.toml`. If `release_info.py changes` reported anything in `support_matrix.python.dropped`, this needs updating.
- Dependencies were added, removed or re-pinned. Compare the recipe's `requirements: run:` with the release's dependency changes (`dependency_diff` from `release_info.py changes`, or `git diff <prev> <version> -- environment.yml pyproject.toml`). Every run dependency must exist on conda-forge.
- The Django range changed: `django >=A,<B` in the run requirements.

When requirements change without a version change, increment `build: number:`. When the version changes, reset it to `0`.

To add those commits to the bot's PR, check out its branch with `gh pr checkout <n> --repo conda-forge/tethys-platform-feedstock` in a clone of the feedstock, and commit the recipe edits. ⛔ Confirm with the user before pushing; it goes to a conda-forge PR. Only feedstock maintainers can push to the bot's branch. Anyone else should post the needed edits as a PR review comment instead, ⛔ again after confirming.

### Manual feedstock PR (bot is late or missing)

Feedstock PRs must come from a fork in a personal account; conda-forge's CI won't run on branches in an org fork.

⛔ Forking creates a repository on the user's GitHub account, and syncing changes it, so confirm each one first:

```bash
gh repo fork conda-forge/tethys-platform-feedstock --clone   # once, if the user has no fork yet
gh repo sync <you>/tethys-platform-feedstock                 # an existing fork: bring it up to date
cd tethys-platform-feedstock
git switch -c v<version>
# sha256 of the GitHub source tarball for the tag (shasum ships with macOS; sha256sum works on Linux)
curl -sL https://github.com/tethysplatform/tethys/archive/refs/tags/<version>.tar.gz | shasum -a 256
```

Edit `recipe/meta.yaml`: set `version`, the new `sha256`, `build: number: 0`, and any requirement fixes from the list above. Then ⛔ confirm with the user before pushing the branch to their fork and opening a PR against `conda-forge/tethys-platform-feedstock:main`. A maintainer (listed under `extra: recipe-maintainers`) has to merge it.

The feedstock clone is a separate repository; put it outside the Tethys checkout.

## When a release job fails

1. Read the failing job's log: `gh run view <run-id> --repo tethysplatform/tethys --log-failed`.
2. **Infrastructure failures** (Docker Hub or Anaconda rate limits, a runner outage, an expired secret): ⛔ after confirming with the user, rerun the failed jobs with `gh run rerun <run-id> --repo tethysplatform/tethys --failed`. The tag doesn't change.
3. **Code or packaging failures**: never move or delete a published tag. Users and the PyPI and conda-forge caches may already hold it. Fix forward:
   - Fix on `main` with a normal PR.
   - Cherry-pick the fix onto `release-X.Y`.
   - Release a new patch (`X.Y.Z+1`) by running the skill again with `patch`.
4. A single job can fail while the rest publish; for example, PyPI succeeds and Docker fails. Record which artifacts exist for the broken version in the release summary so the user can decide whether to mention it in the release notes.

## Tutorial solution tags (major/minor)

`scripts/update_tutorial_tags.py` creates `<prefix>-X.Y` tags and releases on each tutorial solution repository, which the versioned docs link to. It prompts for a GitHub token with `getpass`, which needs a real interactive terminal. The user has to run `python3 scripts/update_tutorial_tags.py` in their own terminal; Claude Code's `!` prefix can't answer the prompt. Requirements:

- `pip install PyGithub`.
- A classic token with the `repo` scope that can write to every tutorial repository.
- `tethys_version` in the script set to the new `X.Y`, without the patch number. Phase 3 commits this change.

The script skips tags that already exist, so running it again is safe.
