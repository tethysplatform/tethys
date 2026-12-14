---
name: release-tethys
description: Release a new version of Tethys Platform (major, minor or patch). Covers choosing the version, preflight checks (CI, coverage, labels, milestone, secrets), writing and rotating the What's New page, the release prep PR, release-X.Y branches and cherry-picks, tutorial solution tags, the GitHub release and tag, and checking the PyPI, Docker, Anaconda and conda-forge builds. Use it whenever someone wants to release, cut, tag, ship or publish a Tethys version ("release 4.7", "do a patch release", "cut 4.6.2", "time for a new Tethys release"), to prepare What's New for a release, or to follow up on a release's packages or conda-forge feedstock PR, even if they don't say "skill".
---

# Releasing Tethys Platform

This skill runs a Tethys Platform release from start to finish, following the process in `docs/contribute/code/deploying_tethys.rst`. Work through it with the user one phase at a time.

A release can't be taken back. A published tag goes straight to PyPI, Docker Hub and Anaconda, and the conda-forge bot picks it up, and none of those can be cleanly withdrawn; PyPI won't even accept the same version a second time. So the skill does the preparation work itself, shows its results, and **stops for the user's explicit OK before every outward-facing step**. Those are marked ⛔ below: pushing a branch, opening a PR, adding labels, and creating, editing or publishing a release. An OK for one step doesn't carry over to the next. Problems are cheapest to fix before the tag exists, so report every blocker from preflight even when it wasn't asked about.

## Requirements and portability

- Run from the root of a clone of `tethysplatform/tethys`, with `git` 2.40 or newer and an authenticated `gh` (`gh auth status`) that can write to the repository.
- Find the upstream remote by its URL, not its name. A maintainer's clone may call it `origin`; a contributor's fork setup usually calls it `upstream`. `release_info.py next-version` reports it as `upstream_remote`. Below, `<up>` means that remote.
- Pass `--repo tethysplatform/tethys` to every `gh` command, so a fork never becomes the target by accident.
- **Don't touch the user's checkout.** It may hold unrelated uncommitted work. Make release branches in a separate worktree, e.g. `git worktree add --no-track -b <branch> ../tethys-<branch> <up>/main`, and remove the worktree at the end. Use `--no-track` so a bare `git push` can never push straight to `main` or `release-X.Y`. Always push with an explicit `git -C <worktree> push -u <up> <branch>`. Don't switch branches or stash in the user's checkout.
- Keep scratch files (JSON dumps, draft text, notes) outside the repository, in a temporary directory.
- Use `python3` to run the helper script. `python` may not be on the PATH.

The helper script prints JSON and never changes refs, the working tree, or anything on GitHub. The one exception: `cherry-check` uses `git merge-tree`, which can leave unreachable objects in `.git/objects`; `git gc` removes them.

```bash
python3 .claude/skills/release-tethys/scripts/release_info.py next-version {major,minor,patch} [--line X.Y]
python3 .claude/skills/release-tethys/scripts/release_info.py prs <prev_tag> <target_ref>
python3 .claude/skills/release-tethys/scripts/release_info.py changes <prev_tag> <target_ref>
python3 .claude/skills/release-tethys/scripts/release_info.py cherry-check <onto_ref> <sha | #PR> [...]
```

## Branching model

- **Major and minor** releases are made from `main`. The `X.Y.0` release targets `main`, so its tag lands on `main`. **Only after it is published** is `release-X.Y` created, from that tag.
- **Patch** releases are made from `release-X.Y`. Fixes are merged to `main` first, then cherry-picked onto the release branch. Some lines have no release branch yet: 4.4 through 4.6 were patched by tagging `main`. For those, create the branch from the **newest tag in the line** (`branch_from` in `next-version`), after confirming that tag is on `main`. For a brand-new line, that tag is `X.Y.0`. Branching from an older tag would drop the fixes from the patches tagged on `main`.

That keeps `main` as the source of truth, and every tag is reachable from the branch it was released from.

---

## Phase 0: Decide the version

1. Ask for the release type if the user hasn't given it. For a patch, also ask which `X.Y` line (default: the latest) and which fixes it should contain. If they're unsure about the type, offer guidance: breaking API changes call for a **major**, new backward-compatible features for a **minor**, fixes only for a **patch**.
2. Fetch, so tags and branches are current: `git fetch <up> --tags --prune`. Run `next-version` first if you don't know `<up>` yet; it reports it.
3. Run `release_info.py next-version <type>` and show the result: `previous_tag`, `version`, `target`, `release_branch`, `release_branch_exists`, `branch_from` (patch only), `existing_release`, `other_drafts`, `milestone` and every `warning`.
4. **Existing releases.**
   - If `existing_release` is a **draft**, reuse it in phase 6.
   - If it's **published**, stop: that version is taken.
   - If `other_drafts` holds a draft for a different version made for the same changes (e.g. a 4.7.0 draft when the user now wants 5.0.0), ask whether to retitle it in phase 6 or delete it now. Never leave two drafts for one set of changes. ⛔ To delete: `gh release delete <old> --repo tethysplatform/tethys --yes` (a draft has no tag to clean up).
5. **Milestone.** If `milestone` has open items, list both kinds: `gh issue list --repo tethysplatform/tethys --milestone "<title>" --state open` and `gh pr list --repo tethysplatform/tethys --search 'milestone:"<title>"' --state open`. Ask whether each one ships in this release or moves out. ⛔ To move one: `gh issue edit <n> --repo tethysplatform/tethys --milestone "<other>"` (or `--remove-milestone`; use `gh pr edit` for PRs).
6. Confirm the version number with the user before going on.

Pre-releases (e.g. `5.0.0rc1`) are made only when the user asks. They follow the same phases, but the release is created with `--prerelease`, the release branch is skipped, and `tethys-release.yml` sends the conda package to the Anaconda `dev` label.

## Phase 1: Preflight

These checks are read-only.

1. **Working tree.** Note any uncommitted work in the user's checkout. Leave it alone; the release branches go in a worktree.
2. **CI on the release source.** For major/minor that's `<up>/main`; for a patch, check the fix commits on `main` here, and the release branch in phase 4.
   ```bash
   gh run list --repo tethysplatform/tethys --workflow tethys.yml --branch main --limit 3 \
     --json databaseId,conclusion,status,headSha,url,createdAt
   ```
   The newest run should be `success`, and its `headSha` should match `git rev-parse <up>/main`. Otherwise CI hasn't tested what you're about to release.
   - When a run failed, read why: `gh run view <databaseId> --repo tethysplatform/tethys --log-failed`. Don't just record red or green.
   - **Expired or invalid secrets** (e.g. an Anaconda `401 ... token is no longer valid` in the Conda Build upload step) are release blockers even when every test passes. `tethys-release.yml` uses the same secrets (`CONDA_UPLOAD_TOKEN`, `DOCKER_PASSWORD`), so the release uploads would fail. An organization admin has to rotate the secret. Then ⛔ after the user confirms, re-run the failed jobs to prove the fix: `gh run rerun <databaseId> --repo tethysplatform/tethys --failed`. A rerun publishes artifacts too (Docker `dev-*` images, Anaconda `dev` uploads).
   - The docs are built by Read the Docs, not this workflow, and it reports only on PRs. The Read the Docs check on the phase 3 prep PR is the docs gate. Don't treat the `coverage/coveralls` commit status as a coverage check either; it reports success below 100% (see the next step).
3. **Coverage must be 100%.** CI uploads to Coveralls but doesn't fail below 100%, so check it directly:
   ```bash
   curl -s "https://coveralls.io/github/tethysplatform/tethys.json?branch=main" | python3 -c "import json,sys; d=json.load(sys.stdin); print(d['covered_percent'], d['commit_sha'])"
   ```
   If coverage is below 100%, find the missing lines (the coverage step of the CI run's Tests job prints them), name the PRs they came from, and tell the user. Tests have to be added before release.
4. **PR labels.** Run `release_info.py prs <previous_tag> <up>/main`. GitHub's generated release notes group PRs by the labels in `.github/release.yml`, and unlabeled PRs, or PRs whose only labels aren't mapped (such as `enhancement`), end up in "Other Changes".
   - For each PR in `needs_label`, suggest a label: `major feature`, `minor feature`, `bugfix`, `docs`, `security`, `experimental`, or `ignore for release` for internal changes.
   - Also point out labels that look wrong for the PR's content, such as `major feature` on a CSS spacing fix.
   - ⛔ Apply the agreed labels with `gh pr edit <n> --repo tethysplatform/tethys --add-label "<label>"` (and `--remove-label` where needed).
   - Mention `commits_without_pr` too; they're direct pushes, and the release notes won't show them.
5. **Dependencies on conda-forge.** Run `git diff <previous_tag> <up>/main -- pyproject.toml environment.yml micro_environment.yml`. For each added or re-pinned package, check that the version is on conda-forge: `conda search -c conda-forge "<pkg>>=<min>"`, or `https://api.anaconda.org/package/conda-forge/<pkg>` without conda. Conda-forge names sometimes differ from PyPI names (hyphens versus underscores, `py`-prefixes), so try the variants before declaring a package missing. If one really is missing, the conda-forge build will fail; tell the user, who will need to package it first. Also check that the docs don't tell users to `conda install` something that isn't on conda-forge.
6. **Major only.**
   - Breaking changes need an app-migration guide; see `references/whats-new.md` §4. Check whether one exists for the new major. If the app-facing changes are all additions, the user may decide no guide is needed; ask, don't assume.
   - `docs/installation/update.rst` describes upgrading between majors; it needs updating for the new one.

Report every blocker found here in one list before going on, with who has to act on each.

## Phase 2: Write the What's New page

The What's New page is how users learn what changed and what they have to do about it. It deserves its own phase: drafting, reconciling and review take real work. **Read `references/whats-new.md` now and follow it.** In outline:

1. **Gather.**
   - Major/minor: run `release_info.py changes <previous_tag> <up>/main > <scratch>/changes.json`.
   - Patch: the fixes usually aren't next to each other on `main`, so gather each fix PR on its own: `gh pr view <n> --repo tethysplatform/tethys --json number,title,body,labels,files,mergeCommit`.
2. **Sort the existing text.** The current section often mixes the release that already shipped with the one being made. Use `whats_new.section_headings[].added_before_prev`, `linked_prs_not_in_range`, `range_prs_covered_by_see` and `see_targets` to tell which entry belongs to which. Keep hand-written prose for this release.
3. **Draft:**
   - feature sections with `See:` links that resolve;
   - action-required notes: migrations, changed defaults, new required settings;
   - support changes if `support_matrix` shows anything dropped;
   - `Bug Fixes` and `Documentation and CI` bullets with PR links.

   Report `feature_prs_without_docs` to the user: a feature with no docs page usually means docs have to be written before release.
4. **Rotate (major/minor):** move the previous release's entries to the top of `docs/whats_new/prior_releases.rst` under `Release <prev X.Y>`. Make sure nothing from the previous release is lost along the way. Set `Last Updated` in both files.
5. **Patch:** add `Bug Fixes` bullets only (to `prior_releases.rst` instead if the patch is for an older line).
6. **Review:** go through the checklist in the reference. Show the user the diff, and list every section you wrote from thin information. ⛔ The user approves the text before it goes into a PR. Expect a revision or two; that's normal.

## Phase 3: Release prep PR to `main`

1. Create a branch from the latest `main` in a worktree: `git fetch <up> main && git worktree add --no-track -b whats-new-<version> ../tethys-whats-new-<version> <up>/main`. Don't start the branch name with `release`: CI treats `release*` branches as release branches.
2. Commit the approved What's New changes. For **major/minor**, also set `tethys_version = "X.Y"` in `scripts/update_tutorial_tags.py`; phase 5 needs it, and the tutorial links in the docs use it.
3. ⛔ Push the branch and open the PR:
   ```bash
   git -C ../tethys-whats-new-<version> push -u <up> whats-new-<version>
   gh pr create --repo tethysplatform/tethys --base main --head whats-new-<version> \
     --title "Update What's New for <version>" --label "ignore for release" --body "<summary of the changes>"
   ```
   If the user doesn't push to the upstream repository directly, push to their fork and use `--head <user>:whats-new-<version>`.
4. Share the Read the Docs preview link from the PR's checks, so the user can see the rendered page.
5. Wait for review and merge. Merging is the user's decision; never merge it yourself. Afterwards, fetch again and confirm that `main` CI is green on the merge commit (as in phase 1). For major/minor, **record that commit's SHA**; phase 6 targets it exactly, so nothing merged afterwards can sneak into the release.

## Phase 4: Patch only: prepare `release-X.Y`

1. **Check that each fix applies to this line.** A fix on `main` may repair code that only exists in the next release; #1316, for example, fixed Secure Map Service, which 4.6 doesn't have. Simulate the cherry-picks without touching any tree:
   ```bash
   python3 .claude/skills/release-tethys/scripts/release_info.py cherry-check <up>/release-X.Y '#1308' '#1316'   # or the branch_from tag if the branch doesn't exist yet
   ```
   For each fix that conflicts, or whose `files_missing_on_target` is non-empty, read the diff and check whether the bug exists on the line at all. If it doesn't, tell the user it can't go into this patch (it ships with the next release), and drop it after they agree. Use the `cherry_pick` command the check prints; it adds `-m 1` for merge commits.
2. **If `release_branch_exists` is false:** confirm `branch_from_on_main` is true, then ⛔ create the branch from that tag:
   ```bash
   git push <up> <branch_from>^{commit}:refs/heads/release-X.Y
   ```
3. **Check the line's CI health.** Open the release branch's most recent `tethys.yml` run, or the run from when `branch_from` was tagged. Lines that haven't been released in a while can break on their own: a new dependency release (e.g. plotly 7 removing an option), or a CI or channel change. If the line's CI is broken for reasons unrelated to the fixes, find the fix on `main` and ask the user before backporting it; it goes beyond what they asked for.
4. **Cherry-pick** in a worktree: `git fetch <up> && git worktree add --no-track -b patch-<version> ../tethys-patch-<version> <up>/release-X.Y`. Cherry-pick the fixes oldest first, with the commands from step 1, so each commit records where it came from (`-x`).
5. **What's New on the release branch:** don't cherry-pick the What's New commit from `main`. It conflicts as soon as `main`'s page has next-release content. Add the same `Bug Fixes` bullets directly to the release branch's `docs/whats_new.rst` in a separate commit, and set `Last Updated`.
6. When a cherry-pick conflicts unexpectedly, stop and show the user the conflict; don't guess at the resolution.
7. ⛔ Push and open the PR: `git -C ../tethys-patch-<version> push -u <up> patch-<version>`, then `gh pr create --repo tethysplatform/tethys --base release-X.Y --head patch-<version> --title "<version> patch" --label "ignore for release" --body "<the cherry-picked PRs>"`. Suggest merging with a merge commit or a rebase rather than a squash, so each `-x` "cherry picked from" line survives. CI runs on PRs and on pushes to `release*` branches.
8. After the user merges it, confirm the newest `tethys.yml` run on `release-X.Y` is green for the branch head (or failing only for a known, accepted reason), and record the head SHA for phase 6.

## Phase 5: Major/minor only: tutorial solutions

The versioned docs link to `<prefix>-X.Y` tags in the tutorial solution repositories listed in `tutorial_repos` in `scripts/update_tutorial_tags.py`.

1. Ask whether any tutorial changed in this release (look for `docs/tutorials/` in `docs_changed`). For each changed one, the user updates the solution repo by hand, as described in the "Update Tutorial Solutions" section of `deploying_tethys.rst`. Record which ones are done and which are skipped.
2. The user creates the tags with the script. It asks for the token with `getpass`, which needs a real interactive terminal, so ask the user to run it in **their own terminal**, not through Claude Code's `!` prefix:
   ```
   pip install PyGithub && python3 scripts/update_tutorial_tags.py
   ```
   It needs a classic token with the `repo` scope on every tutorial repository; details are in `references/post-release.md`.

## Phase 6: GitHub release

Every blocker from phase 1 has to be resolved first (secrets rotated, coverage at 100%), or the user has to explicitly accept the risk.

1. **Notes.**
   - **Major/minor:** generate them for the final state, pinned to the previous tag:
     ```bash
     gh api repos/tethysplatform/tethys/releases/generate-notes \
       -f tag_name=<version> -f target_commitish=<sha> -f previous_tag_name=<previous_tag> --jq .body
     ```
   - **Patch:** generated notes credit cherry-picked commits to the patch PR, not to the original fix PRs. Write the notes by hand in the same format: a `## What's Changed` heading, a `### Bug Fixes` list with `* <PR title> by @<author> in <original PR URL>` lines, and a `**Full Changelog**: https://github.com/tethysplatform/tethys/compare/<previous_tag>...<version>` line.
2. **Check the notes against What's New.** Every feature and fix PR in the notes should appear in What's New, or have been deliberately left out. Point out any gaps; if a gap matters, go back to phase 2 before publishing.
3. ⛔ **Make the draft**, targeting the SHA recorded in phase 3 (major/minor) or phase 4 (patch), not a branch name, so a late merge can't slip in:
   - Existing draft, including one being retitled from phase 0: `gh release edit <existing> --repo tethysplatform/tethys --tag <version> --title <version> --target <sha> --notes-file <file>`.
   - New draft: `gh release create <version> --repo tethysplatform/tethys --draft --target <sha> --title <version> --notes-file <file>`.
4. ⛔ **Publish**, saying clearly that this creates the tag and starts the PyPI, Docker and conda uploads:
   ```bash
   gh release edit <version> --repo tethysplatform/tethys --draft=false --latest
   ```
   For an older-line patch, use `--latest=false` so it doesn't replace the newest release as "Latest".

## Phase 7: Major/minor only: create `release-X.Y` from the tag

Do this only after phase 6 has published `X.Y.0`.

1. `git fetch <up> --tags`. Confirm the tag exists and is on `main` with `git merge-base --is-ancestor X.Y.0 <up>/main`.
2. ⛔ `git push <up> X.Y.0^{commit}:refs/heads/release-X.Y`

## Phase 8: Check the published packages

Watch the release workflow (`gh run watch` on the newest `tethys-release.yml` run), then check each package: PyPI, the Docker Hub `tethys-core` tags, the `tethysplatform` Anaconda channel, Read the Docs `stable`, and the conda-forge feedstock PR. **`references/post-release.md`** has the exact commands, what the conda-forge bot leaves undone (`python_min`, dependency changes), the manual feedstock PR, and what to do when a job fails. The short version: rerun infrastructure failures, and fix code failures forward with a new patch. Never move a published tag.

The conda-forge PR can take hours to appear. If the session ends first, list it as an open item rather than waiting.

## Phase 9: Wrap up

1. ⛔ Close the milestone, if there is one and the user agrees: `gh api -X PATCH repos/tethysplatform/tethys/milestones/<number> -f state=closed`.
2. Remove the worktrees you created (`git worktree remove ../tethys-<branch>`).
3. Finish with a short report:
   - The version, the release URL, the target commit, and the release branch (created or reused).
   - Each package: done, pending (with links), or failed (and what was done about it).
   - Open items: conda-forge PR status and recipe edits, skipped tutorial updates, guessed What's New sections the user wanted to revisit, labels left unfixed, rotated secrets still to verify.
