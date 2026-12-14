#!/usr/bin/env python3
"""Read-only release facts for the release-tethys skill.

Every subcommand prints JSON to stdout. Nothing changes refs, the working
tree, the index or anything on GitHub: it reads git history and makes read-only
``gh`` queries. (``cherry-check`` uses ``git merge-tree``, which can add
unreachable objects to .git/objects; ``git gc`` removes them.)

    release_info.py next-version {major,minor,patch} [--line X.Y]
    release_info.py prs <prev_ref> <target_ref>
    release_info.py changes <prev_ref> <target_ref> [--max-body N]
    release_info.py cherry-check <onto_ref> <sha | #PR> [...]

Run it from anywhere inside a clone of tethysplatform/tethys after fetching the
upstream tags and branches (``git fetch <upstream> --tags``).
"""

import argparse
import json
import re
import shutil
import subprocess
import sys

REPO = "tethysplatform/tethys"
REPO_URL_PATTERN = re.compile(
    r"github\.com[:/]+tethysplatform/tethys(\.git)?/?$", re.IGNORECASE
)
FINAL_TAG = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
PR_SUFFIX = re.compile(r"\(#(\d+)\)\s*$")
PR_MERGE = re.compile(r"^Merge pull request #(\d+)\b")
CHERRY_TRAILER = re.compile(r"\(cherry picked from commit ([0-9a-f]{40})\)")
PR_LINK = re.compile(r"github\.com/tethysplatform/tethys/pull/(\d+)")
REF_LABEL = re.compile(r"^\.\. _([^:]+):\s*$", re.MULTILINE)
REF_ROLE = re.compile(r":ref:`(?:[^`<]*<([^>`]+)>|([^`<]+))`")
DOC_ROLE = re.compile(r":doc:`(?:[^`<]*<([^>`]+)>|([^`<]+))`")
MIGRATION = re.compile(r"/migrations/\d{4}_[^/]+\.py$")
DEPENDENCY_FILES = ["pyproject.toml", "environment.yml", "micro_environment.yml"]
WHATS_NEW = "docs/whats_new.rst"
RECURRING_HEADINGS = {"Bug Fixes", "Documentation and CI", "Documentation"}


class ReleaseInfoError(Exception):
    pass


def _run(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError:
        raise ReleaseInfoError(f"{cmd[0]} is not installed or not on the PATH.")


def run(*cmd, check=True):
    """Run a command and return its stdout as text."""
    result = _run(cmd)
    if check and result.returncode != 0:
        raise ReleaseInfoError(
            f"Command failed ({result.returncode}): {' '.join(cmd)}\n"
            f"{result.stderr.strip()}"
        )
    return result.stdout


def succeeds(*cmd):
    return _run(cmd).returncode == 0


def gh_json(*args):
    if shutil.which("gh") is None:
        raise ReleaseInfoError(
            "The GitHub CLI (gh) is required: https://cli.github.com"
        )
    return json.loads(run("gh", *args) or "null")


def git_show(ref, path):
    """Return a file's text at a ref, or None if it does not exist there."""
    result = _run(["git", "show", f"{ref}:{path}"])
    return result.stdout if result.returncode == 0 else None


# --------------------------------------------------------------------------
# Remotes, tags and releases
# --------------------------------------------------------------------------


def upstream_remote():
    """Name of the remote that points at tethysplatform/tethys, if any."""
    for line in run("git", "remote", "-v").splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[2] == "(fetch)":
            if REPO_URL_PATTERN.search(parts[1]):
                return parts[0]
    return None


def final_versions():
    """All plain X.Y.Z tags as sorted (major, minor, patch) tuples."""
    versions = []
    for tag in run("git", "tag", "--list").split():
        match = FINAL_TAG.match(tag)
        if match:
            versions.append(tuple(int(part) for part in match.groups()))
    if not versions:
        raise ReleaseInfoError(
            "No X.Y.Z tags found. Fetch them first: git fetch <upstream> --tags"
        )
    return sorted(versions)


def fmt(version):
    return ".".join(str(part) for part in version)


def remote_branch_exists(remote, branch):
    target = remote or f"https://github.com/{REPO}.git"
    # Exit 0 with no output means "no such branch"; non-zero is a real error.
    out = run("git", "ls-remote", "--heads", target, f"refs/heads/{branch}")
    return bool(out.strip())


def list_releases():
    return (
        gh_json(
            "release",
            "list",
            "--repo",
            REPO,
            "--limit",
            "50",
            "--json",
            "tagName,name,isDraft,isPrerelease,createdAt",
        )
        or []
    )


def find_milestone(version):
    """Open or closed milestone whose title names this version or its X.Y."""
    major, minor = version.split(".")[:2]
    wanted = {f"Version {version}", f"Version {major}.{minor}", f"{major}.{minor}"}
    milestones = gh_json("api", f"repos/{REPO}/milestones?state=all&per_page=100")
    for milestone in milestones or []:
        if milestone.get("title") in wanted:
            return {
                "title": milestone["title"],
                "number": milestone["number"],
                "state": milestone["state"],
                "open_issues": milestone["open_issues"],
                "closed_issues": milestone["closed_issues"],
                "url": milestone["html_url"],
            }
    return None


def next_version(kind, line=None):
    versions = final_versions()
    remote = upstream_remote()
    result = {"kind": kind, "upstream_remote": remote, "warnings": []}
    if remote is None:
        result["warnings"].append(
            "No remote points at github.com/tethysplatform/tethys; remote checks "
            "use the public URL and local refs (e.g. main) that may be stale. "
            "Add one: git remote add upstream https://github.com/tethysplatform/tethys.git"
        )
    if kind in ("major", "minor"):
        result.update(_next_major_minor(kind, versions, remote))
    else:
        result.update(_next_patch(versions, remote, line))
    result["warnings"] = result["warnings"] + result.pop("line_warnings")
    _add_release_status(result, kind)
    return result


def _next_major_minor(kind, versions, remote):
    latest = versions[-1]
    if kind == "major":
        new = (latest[0] + 1, 0, 0)
    else:
        new = (latest[0], latest[1] + 1, 0)
    release_branch = f"release-{new[0]}.{new[1]}"
    exists = remote_branch_exists(remote, release_branch)
    warnings = []
    if exists:
        warnings.append(
            f"{release_branch} already exists, but it should only be created "
            f"after {fmt(new)} is tagged on main."
        )
    return {
        "previous_tag": fmt(latest),
        "version": fmt(new),
        "target": "main",
        "release_branch": release_branch,
        "release_branch_exists": exists,
        "line_warnings": warnings,
    }


def _next_patch(versions, remote, line):
    latest = versions[-1]
    if line:
        try:
            major, minor = (int(part) for part in line.split("."))
        except ValueError:
            raise ReleaseInfoError(f"--line must look like X.Y, got {line!r}")
    else:
        major, minor = latest[0], latest[1]
    in_line = [v for v in versions if v[:2] == (major, minor)]
    if not in_line:
        raise ReleaseInfoError(f"No {major}.{minor}.Z tags found.")
    previous = in_line[-1]
    release_branch = f"release-{major}.{minor}"
    main_ref = f"{remote}/main" if remote else "main"
    branch_ref = f"{remote}/{release_branch}" if remote else release_branch
    # A missing release branch starts at the newest tag in the line, not
    # X.Y.0: earlier patches of the line may have been tagged on main.
    branch_from = fmt(previous)
    on_main = succeeds("git", "merge-base", "--is-ancestor", branch_from, main_ref)
    exists = remote_branch_exists(remote, release_branch)

    warnings = []
    if not exists:
        warnings.append(
            f"{release_branch} does not exist yet; create it from the "
            f"{branch_from} tag before cherry-picking fixes."
        )
    elif not succeeds("git", "merge-base", "--is-ancestor", branch_from, branch_ref):
        warnings.append(
            f"{branch_from} is not on {release_branch}; the line's latest patch "
            f"may have been tagged elsewhere. Check before releasing."
        )
    if not on_main:
        warnings.append(
            f"{branch_from} is not an ancestor of {main_ref}; check before "
            f"branching {release_branch} from it."
        )
    if (major, minor) != latest[:2]:
        warnings.append(
            f"Patching an older line ({major}.{minor}); the latest release is "
            f"{fmt(latest)}."
        )
    return {
        "previous_tag": fmt(previous),
        "version": fmt((major, minor, previous[2] + 1)),
        "target": release_branch,
        "release_branch": release_branch,
        "release_branch_exists": exists,
        "branch_from": branch_from,
        "branch_from_on_main": on_main,
        "line_warnings": warnings,
    }


def _add_release_status(result, kind):
    """Existing releases, other drafts and the milestone for the version."""
    version = result["version"]
    releases = list_releases()
    result["existing_release"] = next(
        (r for r in releases if version in (r.get("tagName"), r.get("name"))),
        None,
    )
    result["other_drafts"] = [
        r
        for r in releases
        if r.get("isDraft") and version not in (r.get("tagName"), r.get("name"))
    ]
    if result["existing_release"] and not result["existing_release"]["isDraft"]:
        result["warnings"].append(f"A published release named {version} exists.")
    # A patch release ignores drafts for upcoming versions; a major or minor
    # release may supersede one (e.g. a 4.7.0 draft when releasing 5.0.0).
    for draft in result["other_drafts"] if kind != "patch" else []:
        result["warnings"].append(
            f"A draft release {draft.get('name') or draft.get('tagName')} exists; "
            f"ask whether to retitle it to {version} or delete it."
        )
    result["milestone"] = find_milestone(version)
    if result["milestone"] and result["milestone"]["open_issues"]:
        result["warnings"].append(
            f"Milestone {result['milestone']['title']} has "
            f"{result['milestone']['open_issues']} open issue(s)/PR(s)."
        )


# --------------------------------------------------------------------------
# Pull requests in a range
# --------------------------------------------------------------------------


def release_label_config(ref):
    """Category and exclude labels from .github/release.yml at ref."""
    text = git_show(ref, ".github/release.yml") or ""
    categories, excluded = [], set()
    section, title = None, None
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("categories:"):
            section = "categories"
        elif line.startswith("exclude:"):
            section = "exclude"
        elif line.startswith("- title:"):
            title = line.split(":", 1)[1].strip().strip("\"'")
            categories.append((title, set()))
        elif line.startswith("- ") and section:
            label = line[2:].strip().strip("\"'")
            if section == "exclude":
                excluded.add(label)
            elif categories:
                categories[-1][1].add(label)
    return categories, excluded


def categorize(labels, categories, excluded):
    if excluded.intersection(labels):
        return "Excluded", False
    for title, category_labels in categories:
        if category_labels.intersection(labels):
            return title, False
    # Falls through to the catch-all ("*") category: effectively unlabeled.
    catch_all = next((t for t, labs in categories if "*" in labs), "Other Changes")
    return catch_all, True


def commits_in_range(prev_ref, target_ref):
    # First-parent only: squash merges, merge commits, cherry-picks and direct
    # pushes, but not the individual commits inside a merged PR branch.
    out = run(
        "git",
        "log",
        "--first-parent",
        "--format=%H%x1f%s",
        f"{prev_ref}..{target_ref}",
    )
    commits = []
    for line in out.splitlines():
        sha, _, subject = line.partition("\x1f")
        commits.append((sha, subject))
    return commits


def pr_numbers(commits):
    """PR number -> its commit SHA in the range, plus commits with no PR."""
    numbers, orphans = {}, []
    for sha, subject in commits:
        match = PR_SUFFIX.search(subject) or PR_MERGE.match(subject)
        if match:
            numbers.setdefault(int(match.group(1)), sha)
        elif not subject.startswith("Merge "):
            orphans.append({"sha": sha[:10], "subject": subject})
    return numbers, orphans


def cherry_picked_into(prev_ref, target_ref):
    """SHAs on target_ref that were cherry-picked into patches before prev_ref.

    Patch releases cherry-pick fixes from main onto release-X.Y with ``-x``, so
    the originals on main are not ancestors of the patch tag and would look
    unreleased. Their ``(cherry picked from commit <sha>)`` trailers say otherwise.
    """
    base = run("git", "merge-base", prev_ref, target_ref).strip()
    bodies = run("git", "log", "--format=%B", f"{base}..{prev_ref}")
    return set(CHERRY_TRAILER.findall(bodies))


def pr_details(numbers, target_ref, extra_fields=(), max_body=None):
    categories, excluded = release_label_config(target_ref)
    fields = ["number", "title", "url", "labels", "author", "mergedAt"]
    fields += list(extra_fields)
    prs = []
    for number in numbers:
        data = gh_json(
            "pr", "view", str(number), "--repo", REPO, "--json", ",".join(fields)
        )
        labels = sorted(label["name"] for label in data.get("labels", []))
        category, unlabeled = categorize(set(labels), categories, excluded)
        pr = {
            "number": data["number"],
            "title": data["title"],
            "url": data["url"],
            "author": (data.get("author") or {}).get("login"),
            "merged_at": data.get("mergedAt"),
            "labels": labels,
            "release_notes_category": category,
            "needs_label": unlabeled,
        }
        if "body" in data:
            body = data["body"] or ""
            if max_body and len(body) > max_body:
                body = body[:max_body] + "\n[... truncated]"
            pr["body"] = body
        if "files" in data:
            pr["files"] = [f["path"] for f in data["files"] or []]
        prs.append(pr)
    return prs


def prs_in_range(prev_ref, target_ref, extra_fields=(), max_body=None):
    commits = commits_in_range(prev_ref, target_ref)
    numbers, orphans = pr_numbers(commits)
    prs = pr_details(list(numbers), target_ref, extra_fields, max_body)
    picked = cherry_picked_into(prev_ref, target_ref)
    for pr in prs:
        pr["shipped_in_patch"] = numbers[pr["number"]] in picked
    return {
        "range": f"{prev_ref}..{target_ref}",
        "commit_count": len(commits),
        "prs": prs,
        "needs_label": [
            pr["number"]
            for pr in prs
            if pr["needs_label"] and not pr["shipped_in_patch"]
        ],
        "shipped_in_patch": [pr["number"] for pr in prs if pr["shipped_in_patch"]],
        "commits_without_pr": orphans,
    }


# --------------------------------------------------------------------------
# Context for drafting What's New
# --------------------------------------------------------------------------


def docs_changed(prev_ref, target_ref):
    out = run(
        "git", "diff", "--name-status", prev_ref, target_ref, "--", "docs"
    ).splitlines()
    changed = []
    for line in out:
        parts = line.split("\t")
        status, path = parts[0][0], parts[-1]
        if not path.endswith((".rst", ".md")):
            continue
        entry = {"status": status, "path": path}
        if path.startswith("docs/"):
            entry["doc"] = path[len("docs/") :].rsplit(".", 1)[0]
        if status != "D":
            entry["ref_labels"] = REF_LABEL.findall(git_show(target_ref, path) or "")
        changed.append(entry)
    return changed


def migrations_added(prev_ref, target_ref):
    out = run(
        "git", "diff", "--name-only", "--diff-filter=A", prev_ref, target_ref
    ).splitlines()
    return [path for path in out if MIGRATION.search(path)]


def bracket_list(text, key):
    match = re.search(rf"{key}:\s*\[([^\]]*)\]", text or "")
    if not match:
        return []
    return [item.strip().strip("\"'") for item in match.group(1).split(",") if item]


def support_matrix(ref):
    workflow = git_show(ref, ".github/workflows/tethys.yml")
    pyproject = git_show(ref, "pyproject.toml") or ""
    requires = re.search(r'requires-python\s*=\s*"([^"]+)"', pyproject)
    return {
        "ci_python": bracket_list(workflow, "python-version"),
        "ci_django": bracket_list(workflow, "django-version"),
        "requires_python": requires.group(1) if requires else None,
        "classifier_python": re.findall(
            r"Programming Language :: Python :: (3\.\d+)", pyproject
        ),
    }


def support_matrix_diff(prev_ref, target_ref):
    before, after = support_matrix(prev_ref), support_matrix(target_ref)

    def delta(key):
        return {
            "dropped": [v for v in before[key] if v not in after[key]],
            "added": [v for v in after[key] if v not in before[key]],
        }

    return {
        "before": before,
        "after": after,
        "python": delta("ci_python"),
        "django": delta("ci_django"),
    }


def current_whats_new_section(text):
    """The text of the current release section in whats_new.rst."""
    start = text.find("Release |version|")
    end = text.find("Prior Release Notes")
    if start == -1:
        return text
    return text[start : end if end != -1 else len(text)]


def label_exists_at(ref, label):
    return succeeds("git", "grep", "-q", "-F", f".. _{label}:", ref, "--", "docs")


def whats_new_status(prev_ref, target_ref, range_prs):
    """What the current What's New section already covers, and from when."""
    text = git_show(target_ref, WHATS_NEW) or ""
    section = current_whats_new_section(text)
    linked = sorted({int(n) for n in PR_LINK.findall(section)})
    in_range = {pr["number"] for pr in range_prs}

    earlier = []
    for number in linked:
        if number in in_range:
            continue
        data = gh_json(
            "pr", "view", str(number), "--repo", REPO, "--json", "title,mergeCommit"
        )
        oid = (data.get("mergeCommit") or {}).get("oid")
        earlier.append(
            {
                "number": number,
                "title": data.get("title"),
                "released_by_prev": bool(oid)
                and succeeds("git", "merge-base", "--is-ancestor", oid, prev_ref),
            }
        )

    refs = []
    for match in REF_ROLE.finditer(section):
        label = (match.group(1) or match.group(2)).strip()
        refs.append({"ref": label, "existed_at_prev": label_exists_at(prev_ref, label)})
    for match in DOC_ROLE.finditer(section):
        doc = (match.group(1) or match.group(2)).strip().lstrip("/")
        existed = any(
            succeeds("git", "cat-file", "-e", f"{prev_ref}:docs/{doc}{ext}")
            for ext in (".rst", ".md")
        )
        refs.append({"doc": doc, "existed_at_prev": existed})

    headings = []
    for heading in re.findall(r"^(.+)\n-{3,}\s*$", section, re.MULTILINE):
        # The commit that first added this heading text to whats_new.rst.
        added = run(
            "git",
            "log",
            "--reverse",
            "--format=%h",
            "-S",
            heading,
            target_ref,
            "--",
            WHATS_NEW,
        ).split()
        commit = added[0] if added else None
        headings.append(
            {
                "heading": heading,
                "recurring": heading in RECURRING_HEADINGS,
                "added_in": commit,
                "added_before_prev": bool(commit)
                and succeeds("git", "merge-base", "--is-ancestor", commit, prev_ref),
            }
        )
    return {
        "section_headings": headings,
        "linked_prs_in_range": [n for n in linked if n in in_range],
        "linked_prs_not_in_range": earlier,
        "range_prs_missing": sorted(in_range - set(linked)),
        "see_targets": refs,
    }


def changes(prev_ref, target_ref, max_body):
    result = prs_in_range(prev_ref, target_ref, ("body", "files"), max_body)
    result["docs_changed"] = docs_changed(prev_ref, target_ref)
    result["migrations_added"] = migrations_added(prev_ref, target_ref)
    result["dependency_diff"] = run(
        "git", "diff", prev_ref, target_ref, "--", *DEPENDENCY_FILES
    )
    result["support_matrix"] = support_matrix_diff(prev_ref, target_ref)
    result["whats_new"] = whats_new_status(prev_ref, target_ref, result["prs"])
    mark_coverage(result)
    result["feature_prs_without_docs"] = feature_prs_without_docs(result["prs"])
    return result


def mark_coverage(result):
    """Credit PRs whose docs pages are already linked from What's New.

    A section often links its docs page (``See: :ref:`label```) instead of the
    PR, so a PR counts as covered when a label or page it added is a See target.
    """
    labels_by_path = {
        entry["path"]: set(entry.get("ref_labels", []))
        for entry in result["docs_changed"]
    }
    docs_by_path = {entry["path"]: entry.get("doc") for entry in result["docs_changed"]}
    whats_new = result["whats_new"]
    see_refs = {t["ref"] for t in whats_new["see_targets"] if "ref" in t}
    see_docs = {t["doc"] for t in whats_new["see_targets"] if "doc" in t}

    covered = {}
    for pr in result["prs"]:
        doc_files = [f for f in pr.get("files", []) if f in labels_by_path]
        hits = set()
        for path in doc_files:
            hits |= labels_by_path[path] & see_refs
            if docs_by_path.get(path) in see_docs:
                hits.add(docs_by_path[path])
        if hits and pr["number"] in whats_new["range_prs_missing"]:
            covered[pr["number"]] = sorted(hits)
    whats_new["range_prs_covered_by_see"] = covered
    shipped = {pr["number"] for pr in result["prs"] if pr["shipped_in_patch"]}
    accounted_for = set(covered) | shipped
    whats_new["range_prs_missing"] = [
        n for n in whats_new["range_prs_missing"] if n not in accounted_for
    ]


def feature_prs_without_docs(prs):
    """Feature PRs (and unlabeled ones, often features, e.g. #1324) that
    changed nothing under docs/."""
    return [
        pr["number"]
        for pr in prs
        if (pr["release_notes_category"] == "Features" or pr["needs_label"])
        and not pr.get("shipped_in_patch")
        and not any(f.startswith("docs/") for f in pr.get("files", []))
    ]


# --------------------------------------------------------------------------
# Cherry-pick simulation for patch releases
# --------------------------------------------------------------------------


def resolve_commit(item):
    """A commit SHA, or the merge commit of PR '#N'."""
    if item.startswith("#"):
        data = gh_json(
            "pr", "view", item[1:], "--repo", REPO, "--json", "mergeCommit,state"
        )
        oid = (data.get("mergeCommit") or {}).get("oid")
        if not oid:
            raise ReleaseInfoError(f"PR {item} has no merge commit (not merged?).")
        return oid
    return run("git", "rev-parse", "--verify", f"{item}^{{commit}}").strip()


def require_git(major, minor):
    version = re.search(r"(\d+)\.(\d+)", run("git", "--version"))
    if not version or tuple(map(int, version.groups())) < (major, minor):
        raise ReleaseInfoError(
            f"cherry-check needs git {major}.{minor} or newer (git merge-tree "
            f"--merge-base); found: {run('git', '--version').strip()}"
        )


def changed_paths_on_source(base, sha):
    """Paths a commit modifies, deletes or renames, by their path before the
    commit (the path that must exist on the target for it to apply)."""
    out = run("git", "diff", "--name-status", "--diff-filter=MDR", base, sha)
    paths = []
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) >= 2:
            paths.append(parts[1])
    return paths


def cherry_check(onto_ref, items):
    """Simulate cherry-picking each commit onto onto_ref without touching
    the working tree (git merge-tree, git 2.40+)."""
    require_git(2, 40)
    results = []
    for item in items:
        sha = resolve_commit(item)
        parents = run("git", "rev-list", "--parents", "-n", "1", sha).split()[1:]
        base = f"{sha}^1"
        merge = _run(
            [
                "git",
                "merge-tree",
                "--write-tree",
                "--name-only",
                "--no-messages",
                f"--merge-base={base}",
                onto_ref,
                sha,
            ]
        )
        if merge.returncode not in (0, 1):
            raise ReleaseInfoError(f"git merge-tree failed: {merge.stderr.strip()}")
        conflicts = merge.stdout.splitlines()[1:] if merge.returncode == 1 else []
        missing = [
            path
            for path in changed_paths_on_source(base, sha)
            if not succeeds("git", "cat-file", "-e", f"{onto_ref}:{path}")
        ]
        results.append(
            {
                "input": item,
                "sha": sha,
                "subject": run("git", "log", "-1", "--format=%s", sha).strip(),
                "is_merge": len(parents) > 1,
                "cherry_pick": f"git cherry-pick -x {'-m 1 ' if len(parents) > 1 else ''}{sha}",
                "clean": merge.returncode == 0,
                "conflicts": [c for c in conflicts if c],
                "files_missing_on_target": missing,
            }
        )
    return {"onto": onto_ref, "commits": results}


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)

    nv = sub.add_parser("next-version", help="compute the next version")
    nv.add_argument("kind", choices=["major", "minor", "patch"])
    nv.add_argument("--line", help="X.Y line to patch (default: latest)")

    for name, help_text in (
        ("prs", "list PRs in a range with their release-notes category"),
        ("changes", "gather everything needed to draft What's New"),
    ):
        cmd = sub.add_parser(name, help=help_text)
        cmd.add_argument("prev_ref", help="previous release tag, e.g. 4.6.1")
        cmd.add_argument("target_ref", help="branch or ref, e.g. upstream/main")
        if name == "changes":
            cmd.add_argument(
                "--max-body",
                type=int,
                default=3000,
                help="truncate PR bodies to this many characters (0 = no limit)",
            )

    cc = sub.add_parser(
        "cherry-check", help="simulate cherry-picks onto a release line"
    )
    cc.add_argument("onto_ref", help="release branch or tag, e.g. 4.6.1")
    cc.add_argument("commits", nargs="+", help="commit SHAs or PR numbers as #N")

    args = parser.parse_args(argv)
    try:
        if args.command == "next-version":
            output = next_version(args.kind, args.line)
        elif args.command == "prs":
            output = prs_in_range(args.prev_ref, args.target_ref)
        elif args.command == "cherry-check":
            output = cherry_check(args.onto_ref, args.commits)
        else:
            output = changes(args.prev_ref, args.target_ref, args.max_body or None)
    except ReleaseInfoError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    json.dump(output, sys.stdout, indent=2)
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
