---
name: release-tethys
description: Release a new version of Tethys Platform (major, minor or patch). Covers choosing the version, preflight checks (CI, coverage, labels, milestone, secrets), writing and rotating the What's New page, the release prep PR, release-X.Y branches and cherry-picks, tutorial solution tags, the GitHub release and tag, checking the PyPI, Docker, Anaconda and conda-forge builds, install and upgrade checks of the release candidate and of the published packages in fresh environments, and the release announcement on GitHub Discussions. Use it whenever someone wants to release, cut, tag, ship or publish a Tethys version ("release 4.7", "do a patch release", "cut 4.6.2", "time for a new Tethys release"), to prepare What's New for a release, to test that a release or a release candidate installs and upgrades cleanly, to announce a release, or to follow up on a release's packages or conda-forge feedstock PR, even if they don't say "skill".
---

# Releasing Tethys Platform

This skill runs a Tethys Platform release from start to finish, following the process in `docs/contribute/code/deploying_tethys.rst`. Work through it with the user one phase at a time.

A release can't be taken back. A published tag goes straight to PyPI, Docker Hub and Anaconda, and the conda-forge bot picks it up, and none of those can be cleanly withdrawn; PyPI won't even accept the same version a second time. So the skill does the preparation work itself, shows its results, and **stops for the user's explicit OK before every outward-facing step**. Those are marked ⛔ below. They include pushing a branch (every push, including follow-up commits), opening or closing a PR, commenting on GitHub, adding labels, rerunning workflows, creating tags, creating or deleting branches, forks and releases, editing or publishing a release, and posting or editing a discussion. An OK for one step doesn't carry over to the next. Problems are cheapest to fix before the tag exists, so report every blocker from preflight even when it wasn't asked about.

## Requirements and portability

- Run from the root of a clone of `tethysplatform/tethys`, with `git` 2.40 or newer and an authenticated `gh` (`gh auth status`) that can write to the repository.
- Find the upstream remote by its URL, not its name. A maintainer's clone may call it `origin`; a contributor's fork setup usually calls it `upstream`. `release_info.py next-version` reports it as `upstream_remote`. Below, `<up>` means that remote.
- Pass `--repo tethysplatform/tethys` to every `gh` command, so a fork never becomes the target by accident.
- **Don't touch the user's checkout.** It may hold unrelated uncommitted work. Make release branches in a separate worktree, e.g. `git worktree add --no-track -b <branch> ../tethys-<branch> <up>/main`, and remove the worktree at the end. Use `--no-track` so a bare `git push` can never push straight to `main` or `release-X.Y`. Always push with an explicit `git -C <worktree> push -u <up> <branch>`. Don't switch branches or stash in the user's checkout.
- Keep scratch files (JSON dumps, draft text, notes) outside the repository, in a temporary directory.
- Use `python3` to run the helper script. `python` may not be on the PATH.
- **Ask decisions in batches.** When a phase leaves several decisions to the user (labels, wording, missing docs, what to fix now), ask them together with one structured question per decision and concrete options, rather than a prose list the user has to answer line by line. When the user picks "some of these", follow up per item with the actual choices (e.g. one question per PR with the label options).

The helper script prints JSON and never changes refs, the working tree, or anything on GitHub. Subcommands that plan an action print the commands to run; they never run them. The one exception: `cherry-check` uses `git merge-tree`, which can leave unreachable objects in `.git/objects`; `git gc` removes them.

```bash
S=.claude/skills/release-tethys/scripts/release_info.py
python3 $S next-version {major,minor,patch} [--line X.Y]
python3 $S prs <prev_tag> <target_ref>
python3 $S changes <prev_tag> <target_ref>
python3 $S cherry-check <onto_ref> <sha | #PR> [...]
python3 $S coverage-gaps <run-id>                     # missed lines in a CI run, blamed to PRs
python3 $S check-refs <files...> [--base REF]         # :ref:/:doc: targets on added lines resolve
python3 $S lost-entries <prev_tag> [--path <worktree>]  # What's New entries dropped from recent releases
python3 $S tutorial-tags [--version X.Y]              # tutorial tag plan with the gh commands
python3 $S feedstock-check <feedstock_dir> <tag>      # conda-forge recipe vs the tag
python3 $S packaging-check <ref>                      # hand-kept dependency and Dockerfile lists agree
python3 $S announcement <prev_tag> <version>          # facts and links for the release announcement
python3 $S announcement-link <title> <body_file>      # prefilled new-discussion form for the draft
```

`check-refs` and `lost-entries` read files, so point them at the worktree you're editing (absolute paths work from any directory).

A second script, `scripts/post_release_check.py`, installs Tethys into new environments and runs a portal. It does change things, but only inside a scratch work directory you name (never one in a repository), in processes it starts, and in Docker containers it names `tethys-prc-*`. `references/install-checks.md` covers it.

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
   - When a run failed, read why. Don't just record red or green. The full failed log is noisy (token setup lines mention "token" and "error" harmlessly), so search it for the real error: `gh run view <databaseId> --repo tethysplatform/tethys --log-failed | grep -E '##\[error\]|Unauthorized|no longer valid|Error:' | head`, then read the lines just before the first `##[error]`.
   - **Expired or invalid secrets** (e.g. an Anaconda `401 ... token is no longer valid` in the Conda Build upload step) are release blockers even when every test passes. `tethys-release.yml` uses the same secrets (`CONDA_UPLOAD_TOKEN`, `DOCKER_PASSWORD`), so the release uploads would fail. An organization admin has to rotate the secret. To prove the new secret works: if a merge to `main` is coming anyway (a coverage fix or the phase 3 prep PR), its push run exercises the same upload step, so check that run's upload log instead of rerunning. Otherwise ⛔ after the user confirms, rerun the failed jobs: `gh run rerun <databaseId> --repo tethysplatform/tethys --failed`. A rerun publishes artifacts too (Docker `dev-*` images, Anaconda `dev` uploads).
   - The docs are built by Read the Docs, not this workflow, and it reports only on PRs. The Read the Docs check on the phase 3 prep PR is the docs gate. Don't treat the `coverage/coveralls` commit status as a coverage check either; it reports success below 100% (see the next step).
3. **Coverage must be 100%.** CI uploads to Coveralls but doesn't fail below 100%, so check it directly:
   ```bash
   curl -s "https://coveralls.io/github/tethysplatform/tethys.json?branch=main" | python3 -c "import json,sys; d=json.load(sys.stdin); print(d['covered_percent'], d['commit_sha'])"
   ```
   If coverage is below 100%, run `release_info.py coverage-gaps <run-id>` on the newest `main` run. It lists each file's missed lines and the PRs they came from. Tests have to be added before release; when the user asks you to write them, follow `references/local-testing.md` (worktree, isolated test database, running the suite from outside the worktree, and the ⛔ push and PR).
4. **PR labels.** Run `release_info.py prs <previous_tag> <up>/main`. GitHub's generated release notes group PRs by the labels in `.github/release.yml`, and unlabeled PRs, or PRs whose only labels aren't mapped (such as `enhancement` or `maintain dependencies`), end up in "Other Changes".
   - For each PR in `needs_label`, suggest a label: `major feature`, `minor feature`, `bugfix`, `docs`, `security`, `experimental` (a feature shipped as experimental or beta; it gets its own release-notes section), or `ignore for release` for internal changes.
   - Also point out labels that look wrong for the PR's content, such as `major feature` on a CSS spacing fix.
   - ⛔ Apply the agreed labels with `gh pr edit <n> --repo tethysplatform/tethys --add-label "<label>"` (and `--remove-label` where needed), then read them back with `gh pr view <n> --repo tethysplatform/tethys --json labels` to confirm.
   - Mention `commits_without_pr` too; they're direct pushes, and the release notes won't show them.
5. **Dependencies on conda-forge.** Run `git diff <previous_tag> <up>/main -- pyproject.toml environment.yml micro_environment.yml`. For each added or re-pinned package, including new `[project.optional-dependencies]` extras, check that it's on conda-forge: `conda search -c conda-forge "<pkg>>=<min>"`, or `https://api.anaconda.org/package/conda-forge/<pkg>` without conda. Conda-forge names sometimes differ from PyPI names (hyphens versus underscores, e.g. `large_image_source_rasterio`; `py`-prefixes), so try the variants before declaring a package missing. If one really is missing, the conda-forge build will fail; tell the user, who will need to package it first. Also check that the docs don't tell users to `conda install` something that isn't on conda-forge. Note changes the conda-forge recipe will need (a new required dependency, a new minimum Python); phase 8 handles them.
6. **Open bug reports against unreleased code.** A bug filed since the last release may describe something this release would ship, and it won't be on a milestone unless someone put it there. List them: `gh issue list --repo tethysplatform/tethys --state open --search "label:bug created:>=<date of previous_tag>"` (the date from `git log -1 --format=%cs <previous_tag>`), and skim unlabeled issues from the same period too. For each, say whether it affects code in this release and ask the user whether it blocks. Before 4.7.0, #1321 ("Missing social_django breaks all `tethys` commands") had been open for a month and described exactly how the PyPI package turned out to be broken.
7. **The candidate installs and upgrades.** CI tests the source tree in one full environment and never installs a package the way a user does, so a release can pass CI and still ship packages that can't start a portal (4.7.0 did, three different ways). Follow "Candidate checks" in `references/install-checks.md` on `<up>/main`: `release_info.py packaging-check`, then `post_release_check.py` for a fresh install of the commit, an upgrade from `<previous_tag>`, and the `dev-*` Docker image CI built from it. They take about ten minutes and can run in the background while the other preflight steps go on. Any failure is a blocker.
8. **Major only.**
   - Breaking changes need an app-migration guide; see `references/whats-new.md` §4. Check whether one exists for the new major. If the app-facing changes are all additions, the user may decide no guide is needed; ask, don't assume.
   - `docs/installation/update.rst` describes upgrading between majors; it needs updating for the new one.

Report every blocker found here in one list before going on, with who has to act on each.

## Phase 2: Write the What's New page

The What's New page is how users learn what changed and what they have to do about it. It deserves its own phase: drafting, reconciling and review take real work. **Read `references/whats-new.md` now and follow it.** In outline:

1. **Gather.**
   - Major/minor: run `release_info.py changes <previous_tag> <up>/main > <scratch>/changes.json` (after any label changes from phase 1).
   - Patch: the fixes usually aren't next to each other on `main`, so gather each fix PR on its own: `gh pr view <n> --repo tethysplatform/tethys --json number,title,body,labels,files,mergeCommit`.
2. **Sort the existing text.** The current section often mixes the release that already shipped with the one being made. Use `whats_new.section_headings[].added_before_prev`, `linked_prs_not_in_range`, `range_prs_covered_by_see` and `see_targets` to tell which entry belongs to which. Keep hand-written prose for this release.
3. **Draft:**
   - feature sections with `See:` links that resolve, using `:ref:` (add a `.. _label:` to a page that has none);
   - an `(Experimental)` marker on any feature that's experimental or beta;
   - action-required notes, gathered in an "Upgrade Notes" section at the top when there are several: migrations, new or changed settings (`settings_changes`), dropped support (`support_matrix`);
   - `Bug Fixes` and `Documentation and CI` bullets with PR links.
4. **Rotate (major/minor):** move the previous release's entries to the top of `docs/whats_new/prior_releases.rst` under `Release <prev X.Y>`. Restore anything `whats_new.lost_entries` reports. Set `Last Updated` in both files.
5. **Patch:** add `Bug Fixes` bullets only (to `prior_releases.rst` instead if the patch is for an older line).
6. **Check:** `check-refs <worktree>/docs/whats_new.rst <worktree>/docs/whats_new/prior_releases.rst --base <up>/main` must report no `broken` refs, and `lost-entries <previous_tag> --path <worktree>` must report nothing lost. There's usually no local Sphinx build (tools like rstcheck don't understand Sphinx roles and directives); the Read the Docs check on the phase 3 PR is the real docs build.
7. **Review:** go through the checklist in the reference. Show the user the diff, and list every section you wrote from thin information. Then ask the open decisions as one batch: wording you weren't sure about, each feature in `feature_prs_without_docs`, earlier docs breakage you found, and approval of the text. For a feature without docs, the options are: write docs in the prep PR, a separate docs PR merged before tagging, or release without docs (e.g. for an experimental feature). ⛔ The user approves the text before it goes into a PR. Expect a revision or two; that's normal.

## Phase 3: Release prep PR to `main`

1. Create a branch from the latest `main` in a worktree: `git fetch <up> main && git worktree add --no-track -b whats-new-<version> ../tethys-whats-new-<version> <up>/main`. Don't start the branch name with `release`: CI treats `release*` branches as release branches.
2. Commit the approved What's New changes and any docs written for it. For **major/minor**, also set `tethys_version = "X.Y"` in `scripts/update_tutorial_tags.py` (phase 5 reads it from `main`).
3. Before pushing, run the checks CI runs on the whole tree (flake8, black, and the test suite if anything besides docs changed); `references/local-testing.md` §3–4 has the commands.
4. ⛔ Push the branch and open the PR:
   ```bash
   git -C ../tethys-whats-new-<version> push -u <up> whats-new-<version>
   gh pr create --repo tethysplatform/tethys --base main --head whats-new-<version> \
     --title "Prepare <version> release: What's New and docs" --label "ignore for release" --body "<summary of the changes>"
   ```
   - If the user doesn't push to the upstream repository directly, push to their fork and use `--head <user>:whats-new-<version>`.
   - **Stacked on another open PR** (e.g. a coverage fix the user wants merged first): branch from that PR's branch and open with `--base <that branch>`. CI and Read the Docs run on PRs into any base. Once the base PR merges, GitHub retargets this PR to `main`; if the base was squash-merged, the PR needs a rebase onto `main` (the user may do it with "Update branch").
5. Share the Read the Docs preview link from the PR's checks, so the user can see the rendered page.
6. **Review comments.** Read them with `gh api repos/tethysplatform/tethys/pulls/<n>/comments` (inline) and `gh pr view <n> --repo tethysplatform/tethys --comments` (conversation). Evaluate each against the code before changing anything, fix what's valid, re-run the checks, then ⛔ push with `git -C <worktree> push <up> <branch>` after step 7. Replying on GitHub posts as the user, so ask before replying.
7. **Before pushing a follow-up commit, fetch the PR branch.** It may have changed remotely: "Update branch" or a retarget rebases it. If `<up>/whats-new-<version>` moved, confirm with `git range-diff <old base>..<old head> <up>/main..<up>/whats-new-<version>` that only a rebase happened, then move your new commits onto it with `git rebase --onto <up>/whats-new-<version> <old head>` before the ⛔ push. Never force-push.
8. Wait for review and merge. Merging is the user's decision; never merge it yourself. Afterwards, fetch again and confirm that `main` CI is green on the merge commit (as in phase 1). For major/minor, **record that commit's SHA**: `gh pr view <n> --repo tethysplatform/tethys --json mergeCommit --jq .mergeCommit.oid` (for a squash merge, this is the squash commit). Phase 6 targets it exactly, so nothing merged afterwards can sneak into the release.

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
7. ⛔ Push and open the PR: `git -C ../tethys-patch-<version> push -u <up> patch-<version>`, then `gh pr create --repo tethysplatform/tethys --base release-X.Y --head patch-<version> --title "<version> patch" --label "ignore for release" --body "<the cherry-picked PRs>"`. Suggest merging with a merge commit or a rebase rather than a squash, so each `-x` "cherry picked from" line survives. CI runs on PRs and on pushes to `release*` branches. Steps 5–7 of phase 3 (preview, review comments, fetch before pushing) apply here too.
8. After the user merges it, confirm the newest `tethys.yml` run on `release-X.Y` is green for the branch head (or failing only for a known, accepted reason), and record the head SHA for phase 6.

## Phase 5: Major/minor only: tutorial solutions

Each tutorial has a solution repository; `tutorial_repos` in `scripts/update_tutorial_tags.py` lists them with their solution branches. At each major/minor release, every solution branch gets a `<prefix>-X.Y` tag (and a GitHub release) as an archival snapshot of the solution for that version. The docs themselves link to the solution *branches* (and a few hard-coded old tags), not to these version tags, so the tags don't change what readers see.

This phase can run as soon as the prep PR is merged, while `main` CI is still going.

1. **Changed or new tutorials.** Ask whether any tutorial changed in this release (look for `docs/tutorials/` in `docs_changed`). For each changed one, the user updates the solution repo by hand, as described in the "Update Tutorial Solutions" section of `deploying_tethys.rst`. Record which ones are done and which are skipped.
2. **Plan.** Run `release_info.py tutorial-tags`. It reads the script from `<up>/main` (so `tethys_version` should already be `X.Y`; it warns otherwise), checks each solution branch's head, existing tags and your push access, and prints a `gh release create` command for each tag to make.
   - `linked_but_not_in_script`: repositories the tutorials link to that the script doesn't tag. Add a new tutorial's repository to `tutorial_repos` in the release that first ships that tutorial's feature, not earlier; a repository added ahead of time gets a version tag for a release that doesn't contain the feature (e.g. `tethysapp-secure_map_tutorial` got `solution-4.6`, but Secure Map Services shipped in 4.7).
   - `no_push_access`: repositories the user can't push to. An organization admin has to grant access first.
3. ⛔ **Create the tags.** Two ways; both give the same result (a release named like `Beginner Solution - Tethys Platform X.Y`, whose tag GitHub creates at the branch head):
   - With the user's OK, run the printed `gh release create` commands. This uses the user's existing `gh` login and needs push access on every repository.
   - Or the user runs the script in **their own terminal** (it asks for a token with `getpass`, which Claude Code's `!` prefix can't answer), from a checkout of the merged `main`: `pip install PyGithub && python3 scripts/update_tutorial_tags.py`. Details are in `references/post-release.md`.
4. Run `tutorial-tags` again: every entry should show `exists`.

## Phase 6: GitHub release

Every blocker from phase 1 has to be resolved first (secrets rotated, coverage at 100%), or the user has to explicitly accept the risk. Drafting the notes and the draft release can start while phase 3's `main` CI is still running; only publishing has to wait for it.

1. **Notes.**
   - **Major/minor:** generate them for the final state, pinned to the previous tag:
     ```bash
     gh api repos/tethysplatform/tethys/releases/generate-notes \
       -f tag_name=<version> -f target_commitish=<sha> -f previous_tag_name=<previous_tag> --jq .body
     ```
     Regenerate after any label change: an existing draft's body reflects the labels when it was generated.
   - **Patch:** generated notes credit cherry-picked commits to the patch PR, not to the original fix PRs. Write the notes by hand in the same format: a `## What's Changed` heading, a `### Bug Fixes` list with `* <PR title> by @<author> in <original PR URL>` lines, and a `**Full Changelog**: https://github.com/tethysplatform/tethys/compare/<previous_tag>...<version>` line.
2. **Check the notes.**
   - Every feature and fix PR in the notes should appear in What's New, or have been deliberately left out. Point out any gaps; if a gap matters, go back to phase 2 before publishing. A PR may sit under a different category in the notes than on the page (e.g. a `minor feature` PR described as a bug fix); that's fine.
   - Look at "Other Changes" once more. PRs land there when their only labels aren't release categories. Offer a label for each (ask per PR, with the label options), ⛔ apply the ones the user picks, and regenerate.
3. **Upgrading header.** If What's New has action-required notes (migrations, new required settings, changed defaults, dropped Python or Django versions), offer to put a short section above the generated list:
   ```markdown
   ## Upgrading

   This release requires action when upgrading an existing portal:

   * <one line per action-required note, e.g. "Python 3.11 or later is required (3.10 support was dropped).">
   * <"Run `tethys db migrate`: this release adds database tables for ...">

   See [What's New](https://docs.tethysplatform.org/en/stable/whats_new.html) for details.
   ```
4. **Candidate checks on the exact commit.** If the SHA being released isn't the one phase 1's install checks ran on (the prep PR merged since, so it normally isn't), run them again on it now (`references/install-checks.md`, "Candidate checks"). This is the last point where a broken package costs a PR instead of a patch release.
5. ⛔ **Make the draft**, targeting the SHA recorded in phase 3 (major/minor) or phase 4 (patch), not a branch name, so a late merge can't slip in:
   - Existing draft, including one being retitled from phase 0: `gh release edit <existing> --repo tethysplatform/tethys --tag <version> --title <version> --target <sha> --notes-file <file>`.
   - New draft: `gh release create <version> --repo tethysplatform/tethys --draft --target <sha> --title <version> --notes-file <file>`.
6. ⛔ **Publish**, saying clearly that this creates the tag and starts the PyPI, Docker and conda uploads:
   ```bash
   gh release edit <version> --repo tethysplatform/tethys --draft=false --latest
   ```
   For an older-line patch, use `--latest=false` so it doesn't replace the newest release as "Latest". Then fetch the tag and confirm it points at the recorded SHA.

## Phase 7: Major/minor only: create `release-X.Y` from the tag

Do this only after phase 6 has published `X.Y.0`.

1. `git fetch <up> --tags`. Confirm the tag exists and is on `main` with `git merge-base --is-ancestor X.Y.0 <up>/main`.
2. ⛔ `git push <up> X.Y.0^{commit}:refs/heads/release-X.Y`
3. The push starts a `tethys.yml` run on the new branch; check that it passes.

## Phase 8: Check the published packages

Watch the release workflow (`gh run watch` on the newest `tethys-release.yml` run), then check each package: PyPI, the Docker Hub `tethys-core` tags, both Anaconda packages (`tethys-platform` and `micro-tethys-platform`), Read the Docs `stable`, and conda-forge. **`references/post-release.md`** has the exact commands, what to do when a job fails, and the conda-forge feedstock steps. The short version:

- Rerun infrastructure failures, and fix code failures forward with a new patch. Never move a published tag.
- Read the Docs can take about half an hour to pick up the new tag and rebuild `stable`. Check it through its API, and only ask a maintainer to sync versions after that.
- conda-forge: the bot's PR only bumps the version and sha256. If the release changed requirements or the minimum Python, or the user doesn't want to wait for the bot, prepare the feedstock PR as described in the reference and check it with `release_info.py feedstock-check`.

The conda-forge PR can take hours to appear. If the session ends first, list it as an open item rather than waiting.

## Phase 9: Install and upgrade checks

Phase 8 shows the packages exist. This phase shows they work: each one is installed the way a user would install it, a portal is built and opened, and a portal made with the previous release is upgraded. **Read `references/install-checks.md` and follow "Post-release checks".** In outline:

1. Pick a scratch work directory outside the repository, and run the default set: a fresh install from **PyPI**, **conda-forge** and **`micro-tethys-platform`**, the **Docker image**, and an **upgrade** from `<previous_tag>` on SQLite and, when Docker is running, PostgreSQL. Each fresh install also installs the tutorial solutions that need no outside service (`--tutorials X.Y`), plus the solution of any tutorial this release added or changed when it needs none. Start a check as soon as its channel serves the version; the conda-forge one waits for the feedstock build.
2. Report the results as a table, one row per check, and quote the error of every failure. Read each report's `warnings`.
3. For each failure, read the log and work out whose it is (a Tethys packaging or code bug, a tutorial repository, the previous version's own dependencies, or the check). The reference has the table and the options for seeing past a first failure. A broken channel can't be repaired in place: recommend a patch release, and let the user decide.
4. **Checks by hand.** When the scripted checks pass, ask the user whether to keep a portal running so they can look for themselves. If yes, `serve` one, give them the URL, the login and a short checklist built from this release's What's New features and Upgrade Notes, record what they report, and `stop` it when they're done.
5. `clean` the work directory once the results are in the summary.

For a patch, the same checks apply with the previous patch as `<previous_tag>`.

## Phase 10: Announce the release

Major and minor releases are announced in the **Announcements** category of the repository's GitHub Discussions; ask before announcing a patch. **Read `references/announcement.md` and follow it.** In outline:

1. Wait until phase 9 has passed (or the user has decided how to handle what it found), the stable docs show the new version, and the channels serve it.
2. Run `release_info.py announcement <previous_tag> <version>`. It gathers the What's New highlights with links into the published docs, the upgrade notes, the contributors, and whether an announcement already exists. Resolve its `warnings` first.
3. Draft a short post: a few highlights written for users, the upgrade steps with their exact commands, links to What's New, installation and the release notes, and thanks to the contributors. Ask the user how to sign it.
4. ⛔ The user approves the title and text. Then hand it over with `release_info.py announcement-link`, which opens GitHub's new-discussion form with everything filled in so the user can make last changes and post it themselves (Discussions have no drafts). If they'd rather you post it, ⛔ use the `createDiscussion` command from the helper. Either way it's posted from their account and notifies everyone watching the repository.
5. Confirm the post exists (`announcement` lists it under `discussion.existing`) and record its link.

## Phase 11: Wrap up

1. ⛔ Close the milestone, if there is one and the user agrees: `gh api -X PATCH repos/tethysplatform/tethys/milestones/<number> -f state=closed`.
2. Remove the worktrees you created (`git worktree remove ../tethys-<branch>`), then offer to delete the merged branches: ⛔ the remote ones (`gh api -X DELETE repos/tethysplatform/tethys/git/refs/heads/<branch>`; GitHub doesn't always delete the base branch of a stacked PR), and the local ones (`git branch -D` for squash-merged branches, after confirming their content is on `main`). Clean the install-check work directory if it's still there (`post_release_check.py clean`).
3. Finish with a short report:
   - The version, the release URL, the target commit, and the release branch (created or reused).
   - Each package: done, pending (with links), or failed (and what was done about it).
   - The install and upgrade checks: which passed, which failed and why, and what the user checked by hand.
   - The announcement link, or why there isn't one.
   - Open items: conda-forge PR status and recipe edits, skipped tutorial updates, guessed What's New sections the user wanted to revisit, labels left unfixed, rotated secrets still to verify, patch releases the checks called for.
