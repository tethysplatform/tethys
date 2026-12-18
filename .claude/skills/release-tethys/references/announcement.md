# Announcing the release

Read this during phase 10. The announcement is a post in the **Announcements** category of the repository's GitHub Discussions. It tells the community the release exists, what's in it for them, and what they have to do to upgrade. It isn't the release notes again: 4.3.0's announcement was the generated PR list, and nobody learns from that what changed for them.

## When to post

- After the post-release checks (phase 9). If a channel is broken, the user chooses between holding the announcement until the patch is out and posting it with the problem named. Don't post an announcement that tells people to install something you've just seen fail.
- After the stable docs show the new version and the channels serve it. `release_info.py announcement` warns when they don't; links to feature pages lead to the old docs until Read the Docs rebuilds `stable`.
- Major and minor releases get an announcement. For a patch, ask: past patches weren't announced, and a short post makes sense when the patch fixes something users were told about.

## Gather

```bash
python3 .claude/skills/release-tethys/scripts/release_info.py announcement <previous_tag> <version> > <scratch>/announcement.json
```

It posts nothing. It returns:

- `suggested_title`, in the style of past posts ("Tethys Platform 4.2 is here!");
- `highlights`: each feature section of the release's What's New, as RST, with its `See:` targets resolved to URLs in the published docs;
- `upgrade_notes`: the Upgrade Notes section, with its links;
- `bug_fixes_rst` (what a patch announcement is made from);
- `links`: What's New, the upgrade guide, installation, and the app migration guide for a major (it looks for the label `migrate_<N-1>_to_<N>` and warns when the published docs don't have it);
- `contributors` (authors of the PRs in the range, bots removed) and `new_contributors`;
- `discussion`: the repository and category ids, any `existing` announcement that already names this release, and the `create_command`;
- `warnings`: an unpublished release, stale stable docs, a channel that doesn't serve the version yet, a link that didn't resolve, an existing announcement.

Resolve every warning or tell the user about it before drafting. If `existing` isn't empty, stop and show it: a second announcement for the same release is noise, and an edit to the first one is usually what's wanted (see "Changing it later").

## Draft

Write it in Markdown, in a scratch file. Readers are app developers and portal administrators, the same people as What's New, and most will read only this post. Keep it to what fits on one screen.

```markdown
We are pleased to announce the release of Tethys Platform <X.Y>! Thank you to everyone who contributed their time and talents to this release.

## Highlights

- **<Feature>**: <one or two sentences on what a user can now do>. [Learn more](<docs URL>)
- ...

## Upgrading

Existing portals need the following when upgrading to <X.Y>:

1. <action, with the command in backticks>
2. ...

See the [upgrade guide](<links.upgrade>) for the full steps.

## Resources

- [What's New](<links.whats_new>)
- [Installation](<links.installation>)
- [Release notes](<release_url>)

If you run into a problem, please [open an issue](<links.issues>) or [start a discussion](<links.discussions>).

## Contributors

Thank you to @<login>, @<login> and @<login>, and welcome to our new contributor @<login>!

<sign-off>
```

- **Highlights.** Three to six, chosen from `highlights` and ordered by how many users they reach. Rewrite each from the What's New text rather than pasting it: one or two sentences, what the user can do now. Convert the RST (double backticks become single, `:ref:` roles become the resolved links). Say "experimental" where What's New does. Leave "Bug Fixes" and "Documentation and CI" to the release notes; mention one only if users have been waiting for it.
- **Upgrading.** Every item in `upgrade_notes` that requires action, as a numbered step with its exact command, in the order a person would do them (Python version first, then install, then `tethys db migrate`, then settings). Leave the section out when the release has no upgrade notes; for a major, link the app migration guide here.
- **Known issues.** If phase 9 found a problem that isn't fixed yet and the user wants to post anyway, add a short "Known issues" section before Resources: what fails, for whom, the workaround, and that a patch is coming.
- **Contributors.** Use the logins from `contributors`. An `@login` notifies that person, which is the intent here; check the list for accounts that shouldn't be thanked (bots are already removed).
- **Sign-off.** Ask the user how to sign it. Past posts end with "Tethys Platform Steering Committee" and the members' names; the membership changes, so don't copy names from an old post.
- **Patch release.** A few lines: what was fixed (from `bug_fixes_rst`), who should upgrade, the upgrade command, and the release notes link.

## Review and post

1. Show the user the title and the full Markdown. Point out anything you chose for them: which features made the highlights, anything left out, the sign-off. Expect a round or two of wording changes; edit the scratch file each time. ⛔ The user approves the text before it's posted.
2. **Hand it over as a prefilled form (the default).** Discussions have no draft state, and most people want a last look in GitHub's own editor. Build a link that opens the new-discussion form with the category, title and body filled in:
   ```bash
   python3 .claude/skills/release-tethys/scripts/release_info.py announcement-link "<title>" <scratch>/announcement.md
   ```
   Give the user the `url` (save it to a scratch file too; it's long), or offer to open it in their browser. Opening the form posts nothing: the user edits, previews, and presses **Start discussion** themselves. Tell them that edits made in the form are lost if they close the tab, and that the scratch file keeps the agreed version. Mind the helper's warning about a link that is too long.
3. **Or post it for them**, if they'd rather not use the form. ⛔ Use the approved title and the scratch file in place of the placeholders in `discussion.create_command`:
   ```bash
   gh api graphql -f query='mutation(...){createDiscussion(...)}' -f repo=<repository_id> -f category=<category_id> \
     -f title='<title>' -F body=@<scratch>/announcement.md
   ```
4. Either way, the discussion is posted from the user's account and notifies everyone watching the repository and everyone mentioned. It can be edited afterwards, but the notifications can't be recalled.
5. Confirm it's up: run `release_info.py announcement` again and read `discussion.existing`. Give the user the link, record it for the release summary, and suggest pinning it from the discussion's page.

## Changing it later

To correct a posted announcement (a wrong command, a known issue found afterwards), ⛔ after the user approves the new text:

```bash
gh api graphql -f query='query{repository(owner:"tethysplatform",name:"tethys"){discussion(number:<n>){id}}}' --jq .data.repository.discussion.id
gh api graphql -f query='mutation($id:ID!,$body:String!){updateDiscussion(input:{discussionId:$id,body:$body}){discussion{url}}}' \
  -f id=<discussion id> -F body=@<scratch>/announcement.md
```

When a patch fixes something the announcement warned about, a reply on the same discussion ("4.7.1 is out and fixes …") keeps the story in one place. ⛔ That is a comment posted from the user's account too.
