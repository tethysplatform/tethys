# After the release is published

Read this during phase 8 (verify artifacts), or whenever a release build or package needs attention. Phase 8 shows each package exists; whether it installs and runs is phase 9 (`install-checks.md`), and the announcement is phase 10 (`announcement.md`).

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

# Anaconda tethysplatform channel: the workflow builds both packages (no conda needed)
for pkg in tethys-platform micro-tethys-platform; do
  curl -s "https://api.anaconda.org/package/tethysplatform/$pkg" | python3 -c "import json,sys; d=json.load(sys.stdin); print('$pkg', d['latest_version'], '<version>' in d['versions'])"
done
```

### Read the Docs

`stable` follows the newest version tag, but Read the Docs has to notice the tag first; after 4.7.0 it took about 22 minutes. Its public API (no token) shows where things stand:

```bash
# Is the tag synced, and what does stable point at?
curl -s "https://readthedocs.org/api/v3/projects/tethys-platform/versions/?limit=100" | python3 -c "
import json,sys
for v in json.load(sys.stdin)['results']:
    if v['slug'] in ('stable', '<version>'): print(v['slug'], v['identifier'][:8], 'active', v['active'], 'built', v['built'])"
# Has a stable build run since the tag?
curl -s "https://readthedocs.org/api/v3/projects/tethys-platform/builds/?limit=5" | python3 -c "
import json,sys
for b in json.load(sys.stdin)['results']: print(b['version'], b['state']['code'], b.get('success'), b['created'][:19])"
```

`stable` is current when its `identifier` is the release commit and its newest build finished successfully; the page's `Last Updated` line on `https://docs.tethysplatform.org/en/stable/whats_new.html` should then show the new month. Wait about half an hour before acting. If the tag still isn't listed after that, a maintainer has to sync versions or build `stable` from the Read the Docs dashboard (it needs a Read the Docs login). Version pages such as `/en/4.6.1/` are inactive by project policy, so a 404 for `/en/<version>/` is expected.

## conda-forge feedstock

The `regro-cf-autotick-bot` usually opens a version-bump PR on https://github.com/conda-forge/tethys-platform-feedstock within a few hours of the tag. A feedstock maintainer (listed under `extra: recipe-maintainers` in the recipe) reviews and merges it, and conda-forge then builds and uploads the package, usually within the hour.

```bash
gh pr list --repo conda-forge/tethys-platform-feedstock --state all --limit 5
```

**The bot only changes the version and sha256.** The recipe needs more changes when:

- **Requirements changed.** Compare the recipe's `requirements: run:` with the run part of `environment.yml` at the tag (everything above its docs and test block), not just with this release's diff; dependencies have gone missing from the recipe before. Every package in `pyproject.toml`'s `dependencies` must be in `run:`. Optional ones from `environment.yml` (Tethys enables some only when installed, e.g. `django-cookie-consent`, `django-tenants`) are the user's call. Every run requirement must exist on conda-forge.
- **The minimum Python changed.** conda-forge has a global `python_min` (CFEP-25; 3.11 as of December 2026), and the recipe uses `{{ python_min }}` for host, run and test. If Tethys's minimum (`requires-python` in `pyproject.toml`) is at or below the global value, the recipe shouldn't set its own (the linter hints to remove a redundant one). If it's above, the recipe sets `{% set python_min = "3.X.*" %}`. Look up the global value with:
  ```bash
  gh api repos/conda-forge/conda-forge-pinning-feedstock/contents/recipe/conda_build_config.yaml --jq .content | base64 -d | grep -A3 '^python_min:'
  ```
- **The Django range changed:** `django >=A,<B` in the run requirements.

**Rerender when a pinned variable changes.** The build reads `python_min` (and other pinned variables) from the committed `.ci_support/*.yaml`, written at the feedstock's last rerender. Removing the recipe's own `python_min` without rerendering makes the build fall back to the stale value: after 4.7.0, `.ci_support` still said 3.10, and pip refused to install Tethys (`requires a different Python: 3.10.22 not in '>=3.11'`). Rerender in the same PR by commenting `@conda-forge-admin, please rerender` (⛔ the comment posts as the user), and check the bot's rerender commit updated `.ci_support`.

**Check the recipe before pushing** (and again on the bot's branch):

```bash
python3 .claude/skills/release-tethys/scripts/release_info.py feedstock-check <feedstock clone> <version>
```

It checks the version, the sha256 against the tag's source tarball, that every run requirement exists on conda-forge, that `pyproject.toml`'s required dependencies are in `run:`, and that the effective `python_min` (the recipe's, or `.ci_support`'s) fits `requires-python`: it equals Tethys's minimum, or, with no override, equals conda-forge's global value when Tethys's minimum is lower. `advice` says when to remove, lower or add an override, or rerender; `warnings` reports lookups that failed (e.g. the global value), which make the advice incomplete; `env_not_in_recipe` lists `environment.yml` packages the recipe doesn't have.

When requirements change without a version change, increment `build: number:`. When the version changes, reset it to `0`.

To add commits to the bot's PR, check out its branch with `gh pr checkout <n> --repo conda-forge/tethys-platform-feedstock` in a clone of the feedstock, and commit the recipe edits. ⛔ Confirm with the user before pushing; it goes to a conda-forge PR. Only feedstock maintainers can push to the bot's branch. Anyone else should post the needed edits as a PR review comment instead, ⛔ again after confirming.

### Manual feedstock PR (bot is late, or the user prefers it)

Feedstock PRs must come from a fork in a personal account; conda-forge's CI won't run on branches in an org fork. The fork doesn't need to be up to date: branch from conda-forge's `main` in a fresh clone and push only the branch to the fork.

```bash
gh repo view <you>/tethys-platform-feedstock >/dev/null 2>&1 || echo "no fork yet"
# ⛔ only if there's no fork yet (creates a repository on the user's account):
#   gh repo fork conda-forge/tethys-platform-feedstock --clone=false
git clone https://github.com/conda-forge/tethys-platform-feedstock <scratch>/feedstock
git -C <scratch>/feedstock remote add fork https://github.com/<you>/tethys-platform-feedstock.git
git -C <scratch>/feedstock switch -c v<version>
# sha256 of the GitHub source tarball for the tag (shasum ships with macOS; sha256sum works on Linux)
curl -sL https://github.com/tethysplatform/tethys/archive/refs/tags/<version>.tar.gz | shasum -a 256
```

Edit `recipe/meta.yaml`: set `version`, the new `sha256`, `build: number: 0`, and any requirement or `python_min` fixes from the list above. Run `feedstock-check`. Then ⛔ confirm with the user before pushing the branch to their fork (`git -C <scratch>/feedstock push -u fork v<version>`) and opening a PR against `conda-forge/tethys-platform-feedstock:main` with `--head <you>:v<version>`. Fill in the PR template's checklist, and list the changes beyond the version bump with the Tethys PRs that caused them.

Watch the PR's checks (`gh pr checks <n> --repo conda-forge/tethys-platform-feedstock`): the linter comments with hints, and the `linux_64` job builds and tests the package. If the PR changed `python_min`, rerender as described above before expecting a green build. A maintainer merges it; the user may be one.

If the bot opens its own PR for the same version later, ⛔ after confirming with the user which one to keep, close the other (`gh pr close <n> --repo conda-forge/tethys-platform-feedstock`).

## When a release job fails

1. Read the failing job's log: `gh run view <run-id> --repo tethysplatform/tethys --log-failed`.
2. **Infrastructure failures** (Docker Hub or Anaconda rate limits, a runner outage, an expired secret): ⛔ after confirming with the user, rerun the failed jobs with `gh run rerun <run-id> --repo tethysplatform/tethys --failed`. The tag doesn't change.
3. **Code or packaging failures**: never move or delete a published tag. Users and the PyPI and conda-forge caches may already hold it. Fix forward:
   - Fix on `main` with a normal PR.
   - Cherry-pick the fix onto `release-X.Y`.
   - Release a new patch (`X.Y.Z+1`) by running the skill again with `patch`.
4. **A job that passed can still have published a broken package.** The workflow builds each package without installing it on its own. When an install check (`install-checks.md`) fails on a published package, treat it the same way: fix forward with a patch.
5. A single job can fail while the rest publish; for example, PyPI succeeds and Docker fails. Record which artifacts exist for the broken version in the release summary so the user can decide whether to mention it in the release notes.

## Tutorial solution tags (major/minor)

`scripts/update_tutorial_tags.py` creates a `<prefix>-X.Y` tag and a GitHub release on each solution branch listed in `tutorial_repos`, as an archival snapshot of the solutions for that version. (The docs link to the solution branches, not to these tags.) Run `release_info.py tutorial-tags` first for a dry run: it shows what would be created, the equivalent `gh release create` commands, push access, and tutorial repositories the docs link to that the script misses.

There are two ways to create them:

- **With `gh`** (⛔ after the user confirms): run the commands `tutorial-tags` prints. They use the user's existing `gh` login, which needs push access on every repository (`no_push_access` empty). The result is the same as the script's: a release named like `Beginner Solution - Tethys Platform X.Y`, with the tag at the branch head.
- **With the script**: it prompts for a GitHub token with `getpass`, which needs a real interactive terminal, so the user runs it in their own terminal, not through Claude Code's `!` prefix:
  - from a checkout of the merged `main`, so `tethys_version` is already the new `X.Y` (the prep PR changes it; check with `git show <up>/main:scripts/update_tutorial_tags.py | grep tethys_version`);
  - after `pip install PyGithub`;
  - with a classic token that has the `repo` scope and can write to every tutorial repository.

Both skip tags that already exist, so running either again is safe. Afterwards, `tutorial-tags` should show every entry as `exists`.

**Recreating one tag.** When an install check shows a solution is broken at its tag (it won't install, or needs a fix for the new version), the user fixes the solution branch in its repository first. Then ⛔ after the user confirms, delete that one release and its tag and create it again at the new branch head:

```bash
gh release delete <prefix>-X.Y --repo tethysplatform/<repo> --cleanup-tag --yes
python3 .claude/skills/release-tethys/scripts/release_info.py tutorial-tags --version X.Y   # prints the create command for the missing tag
```

A tag that has been public for a while may already be cloned, so say so when asking; for a tag created in this release it's rarely a concern.
