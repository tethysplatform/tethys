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
| `support_matrix` | Python/Django versions added or dropped, for the support-change section. |
| `dependency_diff` | New or bumped dependencies worth mentioning (rarely its own section). |
| `whats_new` | What the current section already covers; see step 3. |
| `feature_prs_without_docs` | Feature (or unlabeled) PRs that changed nothing under `docs/`. Tell the user: a feature without docs usually needs a docs PR before release, and the What's New section has nothing to link to. |

A PR body is often a template with little in it. When one is thin, read the PR's docs changes (`files` under `docs/`) or the code diff (`gh pr diff <n> --repo tethysplatform/tethys`) before writing. If you still have to guess, keep the section and add it to the list of guesses you show the user.

## 3. Sort the existing text by release

People often write What's New entries as features merge, so the current section can contain text for the release that already shipped *and* for the one you're making. Today's file holds 4.6 sections (Reported Job Statuses, Time Picker Gizmo) beside a 4.7 section (Tethys Run). Sort every existing entry before you write anything:

- `whats_new.section_headings[]`: `added_before_prev: true` means the heading was already on the branch when `<prev_tag>` was cut, so it belongs to the previous release. `false` means it's new content for this release. Ignore `recurring` headings (Bug Fixes, Documentation and CI) here; sort their bullets one by one instead.
- `prs[].shipped_in_patch`: the PR was cherry-picked into a patch on the previous line (e.g. 4.7.1 on `release-4.7`), so it already shipped even though its commit on `main` is in the range. Its bullet belongs with the previous release, and it needs no new entry.
- `whats_new.linked_prs_not_in_range[]`: PR links in the current section that aren't part of this release. With `released_by_prev: true` they shipped already; move those bullets with the previous release.
- `whats_new.see_targets[]`: `existed_at_prev: false` confirms a section is new (its docs page didn't exist yet). `true` doesn't settle anything on its own, because long-lived pages like `jobs_api` get updated in every release.
- `whats_new.range_prs_covered_by_see`: PRs with no link of their own whose docs page is already a `See:` target. Their section exists (e.g. Tethys Run, #1301, via `tethys_run_cmd`).
- `whats_new.range_prs_missing`: PRs in this release that the page doesn't mention yet. That's your drafting list. Leave out PRs whose category is `Excluded` (CI and contributing changes) unless they affect users.

Hand-written prose for this release is usually better than a fresh draft from the PR body: the author knew the feature. Keep it. Edit it only to fix something wrong or stale, and say what you changed.

## 4. Draft the sections

Order: feature sections first (biggest user impact first), then support changes and deprecations, then `Bug Fixes`, then `Documentation and CI`.

### Feature section

One per `major feature`/`minor feature` PR, or one per theme when several PRs make up one feature (for example, basemap capture and basemap image uploads become one "Portal Basemaps" section). Write 2–3 bullets covering what the user can do now, why it matters, and anything they must do. End with a `See:` line.

```rst
Secure Map Services
-------------------

* Apps can now display map services that require credentials without exposing those credentials to the browser: Tethys proxies the requests and adds the authentication server-side.
* Register a service once in the portal admin pages and assign it to apps through the new ``SecureMapServiceSetting`` app setting.

See: :ref:`secure_map_services_api` and :ref:`secure_map_services_tutorial`
```

`See:` targets have to resolve, or the docs build fails or warns:
- `:ref:\`label\`` uses a `.. _label:` anchor. Take it from `docs_changed[].ref_labels`, or confirm it with `git grep -n ".. _label:" -- docs`.
- `:doc:\`path\`` is the path under `docs/` without the extension, e.g. `:doc:\`tethys_sdk/gizmos/time_picker\``.
- Write `:doc:` paths as absolute paths with a leading slash (`:doc:\`/tethys_sdk/gizmos/time_picker\``). A relative path breaks when the entry later moves into `whats_new/prior_releases.rst`, which is one folder deeper. When rotating, convert any relative `:doc:` paths you move.
- A PR link is acceptable when there's no docs page: `` `PR 1309 <https://github.com/tethysplatform/tethys/pull/1309>`_ ``.

### Action-required notes

When `migrations_added` is non-empty, add a note to the section the migration belongs to. If several features add migrations, use one note under its own heading instead. Follow the pattern of the existing jobs-table note:

```rst
.. note::

    This release adds database tables for <feature>. Apply migrations (``tethys db migrate``, step 4 of :ref:`update_tethys`) before serving with the new code, or <what breaks> until you do.
```

### Changed defaults and new required settings

These hurt more than migrations, because nothing fails loudly. Read each PR's diff to `tethys_portal/settings.py` and the portal config docs. For any setting whose default changed, or that existing portals must now set, add an action-required note to the feature's section, or a short "Upgrade Notes" section near the top when there are several. #1314, for example, made `ENABLE_PASSWORD_RESET` default to `False`, so portals that rely on email password reset lose it on upgrade unless they turn it back on. Say exactly which setting to set and to what.

### Support changes and deprecations

When `support_matrix.python.dropped`/`added` or `support_matrix.django.dropped`/`added` is non-empty, or a PR removes or deprecates an API, add a section. The 4.4 "Django 3.2 Support Dropped" entry in `prior_releases.rst` is the model: what was dropped, why (usually end of life), and what users should move to.

```rst
Python 3.10 Support Dropped
---------------------------

* Tethys Platform now requires Python 3.11 or later; Python 3.10 has reached end of life.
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

`Bug Fixes` takes the `bugfix`/`bug` PRs. `Documentation and CI` takes `docs` PRs and any CI change users would notice. Uncategorized "Other Changes" PRs go wherever they fit; if one is really a feature or a deprecation, give it a section instead.

## 5. Rotate the previous release (major/minor)

1. Cut every entry that belongs to the previous release (step 3) out of `docs/whats_new.rst`.
2. Paste it at the top of `docs/whats_new/prior_releases.rst`, right after the intro paragraph and above the newest existing `Release X.Y`, under a new heading for the previous major.minor:
   ```rst
   Release 4.6
   ===========
   ```
   Keep its subsections and bullets as they are. A prior line's patch releases fold into the same `Release X.Y` heading.
3. Write the new release's sections under `Release |version|` in `whats_new.rst`.
4. Update `**Last Updated:**` in both files.
5. Check that nothing was lost, from this rotation or an earlier one. Every heading and PR link in `git show <prev_tag>:docs/whats_new.rst` should now appear in either `whats_new.rst` or `prior_releases.rst`. Earlier rotations have dropped entries before; the 4.5 "Buy Me a Soda" entry disappeared in #1296. Restore any missing entry under its release, and tell the user.

## 6. Patch releases

There's no rotation. Patch fixes go into the current What's New section on `main`, so the page on `main` always describes the latest X.Y line:

- Add a bullet under `Bug Fixes` for each fix PR, using the format above.
- If the patch is for an **older** line (not the latest X.Y), add the bullets under that line's `Release X.Y` heading in `prior_releases.rst` instead.
- On `release-X.Y`, add the same bullets directly in a separate commit on the patch branch. Don't cherry-pick the What's New commit from `main`: it conflicts as soon as `main`'s page has content for the next release.

## 7. Review checklist

Before showing the draft to the user, check that:

- [ ] Every PR in `range_prs_missing` is either covered or deliberately left out (CI-only, excluded label), and you can say which.
- [ ] Each `See:` target resolves (run the `git grep`s above).
- [ ] Heading underlines are long enough, and the levels match the rest of the file.
- [ ] The migration note is present if `migrations_added` is non-empty.
- [ ] Support changes and deprecations are covered if `support_matrix` shows anything dropped.
- [ ] No previous-release entries are left in the current section; they're in `prior_releases.rst` now, and nothing from `<prev_tag>`'s page went missing (major/minor).
- [ ] Changed defaults and new required settings have action-required notes.
- [ ] `:doc:` paths are absolute (leading `/`).
- [ ] `feature_prs_without_docs` was reported to the user.
- [ ] `Last Updated` is set in every file you touched.

Then show the user the diff and list the sections you wrote from thin information, so they know where to look closely.
