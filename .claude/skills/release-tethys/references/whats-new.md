# Writing the What's New page

Read this during phase 2 of the release. The goal is a `docs/whats_new.rst` section that an app developer or portal administrator can read before upgrading: what's new, why it matters to them, and anything they must do. They aren't Tethys contributors, so describe what the change does for them, not how it was built.

## Contents
1. Files and structure
2. Gather the facts
3. Sort the existing text by release
4. Draft the sections
5. Rotate the previous release (major/minor)
6. Patch releases
7. Review checklist

## 1. Files and structure

- `docs/whats_new.rst`: the current release. Its heading is literally `Release |version|`; Sphinx fills in the version from the git tag, so never hard-code the number there.
- `docs/whats_new/prior_releases.rst`: older releases, newest first, each under a literal `Release X.Y` heading (major.minor only, no patch number).
- Both files have a `**Last Updated:** <Month YYYY>` line near the top. Set it to the current month whenever you edit the file.

Heading levels (RST is strict about consistency within a file):

```rst
Release |version|
=================

Feature Name
------------
```

Use the same `===` and `---` levels in `prior_releases.rst`. The underline must be at least as long as the heading text.

Leave the `Prior Release Notes` heading and its `toctree` at the bottom of `whats_new.rst` untouched.

## 2. Gather the facts

```bash
python3 .claude/skills/release-tethys/scripts/release_info.py changes <prev_tag> <target_ref> > <scratch>/changes.json
```

The fields you'll use most:

| Field | Use it for |
| --- | --- |
| `prs[]` (`title`, `labels`, `body`, `files`, `release_notes_category`) | What each change is. `major feature`/`minor feature` PRs usually get their own section. |
| `docs_changed[]` (`status`, `doc`, `ref_labels`) | `See:` targets. A page with status `A` is new in this release and is usually the best link for its feature. |
| `migrations_added` | Decides whether the migration note is needed. |
| `settings_changes` | Portal settings that are new (`added`), gone (`removed`) or have a new default (`default_changed`), with the files that read them. Each one an existing portal must set, or whose default changes behavior, needs an action-required note (e.g. `SALT_KEY`, `ENABLE_PASSWORD_RESET` defaulting to `False` in 4.7). Many are tuning knobs that need no note. |
| `support_matrix` | Python/Django versions added or dropped, for the support-change section. `classifier_gaps` lists Python versions CI tests but `pyproject.toml`'s classifiers don't list; mention it to the user (optional to fix). |
| `dependency_diff` | New or bumped dependencies worth mentioning (rarely its own section). |
| `whats_new` | What the current section already covers; see step 3. `whats_new.lost_entries` lists headings and PR links from recent releases that are missing from both files; see step 5. If `whats_new.lost_entries_not_checked` is present, the check couldn't run (the previous ref isn't an `X.Y.Z` tag); run `lost-entries` with the tag instead. |
| `feature_prs_without_docs` | Feature (or unlabeled) PRs that changed nothing under `docs/`. Tell the user: a feature without docs usually needs a docs PR before release, and the What's New section has nothing to link to. |

A PR body is often a template with little in it. When one is thin, read the PR's docs changes (`files` under `docs/`) or the code diff (`gh pr diff <n> --repo tethysplatform/tethys`) before writing. If you still have to guess, keep the section and add it to the list of guesses you show the user.

## 3. Sort the existing text by release

People often write What's New entries as features merge, so the current section can contain text for the release that already shipped *and* for the one you're making. Today's file holds 4.6 sections (Reported Job Statuses, Time Picker Gizmo) beside a 4.7 section (Tethys Run). Sort every existing entry before you write anything:

- `whats_new.section_headings[]`: `added_before_prev: true` means the heading was already on the branch when `<prev_tag>` was cut, so it belongs to the previous release. `false` means it's new content for this release. Ignore `recurring` headings (Bug Fixes, Documentation and CI) here; sort their bullets one by one instead.
- `prs[].shipped_in_patch`: the PR was cherry-picked into a patch on the previous line (e.g. 4.7.1 on `release-4.7`), so it already shipped even though its commit on `main` is in the range. Its bullet belongs with the previous release, and it needs no new entry.
- `whats_new.linked_prs_not_in_range[]`: PR links in the current section that aren't part of this release. With `released_by_prev: true` they shipped already; move those bullets with the previous release.
- `whats_new.see_targets[]`: `existed_at_prev: false` confirms a section is new (its docs page didn't exist yet). `true` doesn't settle anything on its own, because long-lived pages like `jobs_api` get updated in every release.
- `whats_new.range_prs_covered_by_see`: PRs with no link of their own whose docs page is already a `See:` target. Their section exists (e.g. Tethys Run, #1301, via `tethys_run_cmd`).
- `whats_new.range_prs_missing`: PRs in this release that the page doesn't mention yet. That's your drafting list. PRs with an excluded label (CI, contributing, release prep) are listed separately in `range_prs_excluded`; they need a bullet only if users would notice them.

Hand-written prose for this release is usually better than a fresh draft from the PR body: the author knew the feature. Keep it. Edit it only to fix something wrong or stale, and say what you changed.

## 4. Draft the sections

Order: feature sections first (biggest user impact first), then support changes and deprecations, then `Bug Fixes`, then `Documentation and CI`.

### Feature section

One per `major feature`/`minor feature`/`experimental` PR, or one per theme when several PRs make up one feature (for example, basemap capture and basemap image uploads become one "Portal Basemaps" section). Write 2–3 bullets covering what the user can do now, why it matters, and anything they must do. End with a `See:` line.

If a feature is experimental or beta, say so in the heading (`Next.js App Template (Experimental)`) and in a bullet ("this template is experimental and may change in future releases"), and make sure the PR carries the `experimental` label so the release notes agree. Ask the user during review whether anything should be marked this way; it isn't always in the PR.

```rst
Secure Map Services
-------------------

* Apps can now display map services that require credentials without exposing those credentials to the browser: Tethys proxies the requests and adds the authentication server-side.
* Register a service once in the portal admin pages and assign it to apps through the new ``SecureMapServiceSetting`` app setting.

See: :ref:`secure_map_services_api` and :ref:`secure_map_services_tutorial`
```

`See:` targets have to resolve, or the docs build fails or warns:
- **Use `:ref:\`label\``**, which points at a `.. _label:` anchor. Take the label from `docs_changed[].ref_labels`, or find it with `git grep -n ".. _label:" -- docs`.
- If the page you want has no anchor, add one at its top in the same PR rather than using `:doc:`. Follow the naming of its neighbors (gizmo pages use `<name>_gizmo`, e.g. `.. _time_picker_gizmo:`). A `:ref:` keeps working when the entry later moves into `whats_new/prior_releases.rst`, one folder deeper, where a relative `:doc:` path breaks; the maintainers asked for `:ref:` in review.
- A PR link is acceptable when there's no docs page at all: `` `PR 1309 <https://github.com/tethysplatform/tethys/pull/1309>`_ ``.
- Check them with `release_info.py check-refs <files> --base <up>/main`: it resolves each `:ref:` and `:doc:` on the lines you added (relative `:doc:` paths from the file's own folder) and lists any `doc_roles` you might convert to `:ref:`.

### Action-required notes

When `migrations_added` is non-empty, add a note to the section the migration belongs to. If several features add migrations, use one note under its own heading instead. Follow the pattern of the existing jobs-table note:

```rst
.. note::

    This release adds database tables for <feature>. Apply migrations (``tethys db migrate``, step 4 of :ref:`update_tethys`) before serving with the new code, or <what breaks> until you do.
```

### Changed defaults and new required settings

These hurt more than migrations, because nothing fails loudly. Start from `settings_changes`, then read the PRs that introduced each entry and the portal config docs. For any setting whose default changed, or that existing portals must now set, add an action-required note. #1314, for example, made `ENABLE_PASSWORD_RESET` default to `False`, so portals that rely on email password reset lose it on upgrade unless they turn it back on. Say exactly which setting to set and to what.

### Upgrade Notes

When a release has more than one action-required item (migrations, new or changed settings, a new minimum Python), collect them in a short section at the very top of the release, before the feature sections, and keep the detailed notes in each feature's section. Say what to do and the exact command or setting. 4.7's section, as shipped:

```rst
Upgrade Notes
-------------

Existing portals need the following steps when upgrading to this release:

* **Python 3.11 or later is required.** Python 3.10 is no longer supported (see :ref:`whats_new_python_310_dropped`).
* **Apply database migrations.** This release adds tables for Secure Map Services and Portal Basemaps. Run ``tethys db migrate`` (step 4 of :ref:`update_tethys`) before serving with the new code.
* **Set a** ``SALT_KEY`` **before using Secure Map Services.** API keys for Secure Map Services are encrypted before they're stored, and Tethys won't save them unless ``SALT_KEY`` is set in :file:`portal_config.yml`. Portals created with an earlier ``tethys gen portal_config`` don't have one. Generate one with ``tethys settings --generate-salt-key``.
* **Password reset is now off by default.** The "Forgot your password?" link and the password reset pages are only available when ``ENABLE_PASSWORD_RESET`` is ``True`` and email is configured. Portals that use email password reset must turn it back on with ``tethys settings --set TETHYS_PORTAL_CONFIG.ENABLE_PASSWORD_RESET True`` (see :ref:`setup_email_capabilities`).
```

The same items feed the optional "Upgrading" header of the GitHub release notes (phase 6).

### Support changes and deprecations

When `support_matrix.python.dropped`/`added` or `support_matrix.django.dropped`/`added` is non-empty, or a PR removes or deprecates an API, add a section. The 4.4 "Django 3.2 Support Dropped" entry in `prior_releases.rst` is the model: what was dropped, why (usually end of life, with its date rather than "has reached"), and what users should move to. Give the section a label (e.g. `.. _whats_new_python_310_dropped:`) so Upgrade Notes can link to it.

```rst
Python 3.10 Support Dropped
---------------------------

* Tethys Platform now requires Python 3.11 or later. Python 3.10 reached end of life in October 2026.
* Upgrade your environment's Python before installing this release.

See: `PR 1309 <https://github.com/tethysplatform/tethys/pull/1309>`_
```

For a **major** release, breaking changes need an app-migration guide. The existing one is `docs/whats_new/app_migration.rst` (label `migrate_3_to_4`); a new major needs an equivalent guide for the new version. Link it from a section near the top of What's New, and if the guide doesn't exist yet, tell the user before going further.

### Bug Fixes and Documentation and CI

One bullet per PR: a short user-facing description, then the PR link. Match the existing style exactly:

```rst
Bug Fixes
---------

* Static file discovery fix for ``STATICFILES_USE_NPM``: `PR 1291 <https://github.com/tethysplatform/tethys/pull/1291>`_
```

`Bug Fixes` takes the `bugfix`/`bug` PRs. `Documentation and CI` takes `docs` PRs and any CI change users would notice. Uncategorized "Other Changes" PRs go wherever they fit; if one is really a feature or a deprecation, give it a section instead. Go by what the PR does for users, not only its label: a `minor feature` PR that fixes behavior (e.g. #1298) can be a bug-fix bullet, even though the release notes list it under Features.

### Features without docs

For each PR in `feature_prs_without_docs`, ask the user what to do. The options are: write the docs in the prep PR (e.g. 4.7's template-tag reference for `{% dependency_script %}`), a separate docs PR merged before tagging, or release without docs (reasonable for an experimental feature). Not every change needs a What's New entry at all; the user may leave a minor option out.

## 5. Rotate the previous release (major/minor)

1. Cut every entry that belongs to the previous release (step 3) out of `docs/whats_new.rst`.
2. Paste it at the top of `docs/whats_new/prior_releases.rst`, right after the intro paragraph and above the newest existing `Release X.Y`, under a new heading for the previous major.minor:
   ```rst
   Release 4.6
   ===========
   ```
   Keep its subsections and bullets as they are, except: convert any `:doc:` links you move to `:ref:` (adding an anchor to the target page if needed). A prior line's patch releases fold into the same `Release X.Y` heading.
3. Write the new release's sections under `Release |version|` in `whats_new.rst`.
4. Update `**Last Updated:**` in both files.
5. Check that nothing was lost, from this rotation or an earlier one: `release_info.py lost-entries <prev_tag> --path <worktree>` compares every heading and PR link on the What's New pages of the last two X.Y lines' tags with the current two files. Earlier rotations have dropped entries before; the 4.5 "Buy Me a Soda" entry disappeared in #1296. Restore any missing entry under its release (`git show <tag>:docs/whats_new.rst` has the text), and tell the user.

## 6. Patch releases

There's no rotation. Patch fixes go into the current What's New section on `main`, so the page on `main` always describes the latest X.Y line:

- Add a bullet under `Bug Fixes` for each fix PR, using the format above.
- If the patch is for an **older** line (not the latest X.Y), add the bullets under that line's `Release X.Y` heading in `prior_releases.rst` instead.
- On `release-X.Y`, add the same bullets directly in a separate commit on the patch branch. Don't cherry-pick the What's New commit from `main`: it conflicts as soon as `main`'s page has content for the next release.

## 7. Review checklist

Before showing the draft to the user, check that:

- [ ] Every PR in `range_prs_missing` is either covered or deliberately left out (CI-only, excluded label), and you can say which.
- [ ] `check-refs` reports no `broken` refs on the lines you added, and the links you added use `:ref:`.
- [ ] Heading underlines are long enough, and the levels match the rest of the file.
- [ ] The migration note is present if `migrations_added` is non-empty.
- [ ] Support changes and deprecations are covered if `support_matrix` shows anything dropped.
- [ ] No previous-release entries are left in the current section; they're in `prior_releases.rst` now, and `lost-entries` reports nothing missing (major/minor).
- [ ] Changed defaults and new required settings (`settings_changes`) have action-required notes, collected under Upgrade Notes when there are several.
- [ ] Experimental features are marked in the heading, and the user confirmed which ones are experimental.
- [ ] `feature_prs_without_docs` was reported to the user, with the options for each.
- [ ] `Last Updated` is set in every file you touched.

Then show the user the diff and list the sections you wrote from thin information, so they know where to look closely, and ask the remaining decisions as one batch.

There's usually no local Sphinx build. Tools like `rstcheck` don't understand Sphinx-only directives and roles (`toctree`, `|version|`, `:term:`), so they report false errors on these files; rely on `check-refs` here and the Read the Docs check on the prep PR (configured by `.readthedocs.yaml`).
