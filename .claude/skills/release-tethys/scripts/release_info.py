#!/usr/bin/env python3
"""Read-only release facts for the release-tethys skill.

Every subcommand prints JSON to stdout. Nothing changes refs, the working
tree, the index or anything on GitHub: it reads git history and files, and makes
read-only ``gh`` and HTTP queries. Subcommands that plan an action (such as
``tutorial-tags``) print the commands to run; they never run them.
(``cherry-check`` uses ``git merge-tree``, which can add unreachable objects to
.git/objects; ``git gc`` removes them.)

    release_info.py next-version {major,minor,patch} [--line X.Y]
    release_info.py prs <prev_ref> <target_ref>
    release_info.py changes <prev_ref> <target_ref> [--max-body N]
    release_info.py cherry-check <onto_ref> <sha | #PR> [...]
    release_info.py coverage-gaps <run-id> [--job NAME]
    release_info.py check-refs <file> [...] [--base REF] [--all-lines]
    release_info.py lost-entries <prev_tag> [--path DIR] [--lines N]
    release_info.py tutorial-tags [--ref REF] [--version X.Y]
    release_info.py feedstock-check <feedstock_dir> <tag>
    release_info.py announcement <prev_tag> <version>
    release_info.py packaging-check <ref>
    release_info.py announcement-link <title> <body_file>

Run it from anywhere inside a clone of tethysplatform/tethys after fetching the
upstream tags and branches (``git fetch <upstream> --tags``).
"""

import argparse
import ast
import base64
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
import zlib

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
PRIOR_RELEASES = "docs/whats_new/prior_releases.rst"
RECURRING_HEADINGS = {"Bug Fixes", "Documentation and CI", "Documentation"}
SECTION_HEADING = re.compile(r"^(.+)\n-{3,}\s*$", re.MULTILINE)
LOG_TIMESTAMP = re.compile(r"^\d{4}-\d\d-\d\dT[\d:.]+Z ?")
COVERAGE_ROW = re.compile(
    r"^(\S+\.py)\s+(\d+)\s+(\d+)\s+(?:\d+\s+\d+\s+)?(\d+%)\s*(.*)$"
)
SETTING_PATTERNS = [
    re.compile(
        r"portal_config_settings\.(?:pop|get)\(\s*[\"']([A-Z][A-Z0-9_]+)[\"']"
        r"\s*(?:,\s*([^)\n]*))?"
    ),
    re.compile(
        r"getattr\(\s*settings\s*,\s*[\"']([A-Z][A-Z0-9_]+)[\"']\s*(?:,\s*([^)\n]*))?"
    ),
]
TUTORIAL_SCRIPT = "scripts/update_tutorial_tags.py"
FEEDSTOCK = "conda-forge/tethys-platform-feedstock"
DOCS_STABLE = "https://docs.tethysplatform.org/en/stable/"
ANNOUNCEMENT_CATEGORY = "Announcements"
UPGRADE_HEADING = "Upgrade Notes"
INVENTORY_LINE = re.compile(r"^(.+?)\s+(\S+:\S+)\s+(-?\d+)\s+(\S*)\s+(.*)$")
NEW_CONTRIBUTOR = re.compile(r"@([\w-]+) made their first contribution")
CREATE_DISCUSSION = (
    "mutation($repo:ID!,$category:ID!,$title:String!,$body:String!)"
    "{createDiscussion(input:{repositoryId:$repo,categoryId:$category,"
    "title:$title,body:$body}){discussion{number url}}}"
)
PINNING_FILE = (
    "repos/conda-forge/conda-forge-pinning-feedstock/contents/"
    "recipe/conda_build_config.yaml"
)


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


def gh_api_optional(path, *extra):
    """``gh api`` JSON, or None when the request fails (e.g. a 404)."""
    if shutil.which("gh") is None:
        raise ReleaseInfoError(
            "The GitHub CLI (gh) is required: https://cli.github.com"
        )
    result = _run(["gh", "api", path, *extra])
    if result.returncode != 0:
        return None
    return json.loads(result.stdout or "null")


def http_get(url):
    """Bytes at a public URL (read-only)."""
    request = urllib.request.Request(url, headers={"User-Agent": "release-info"})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.read()
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise ReleaseInfoError(f"GET {url} failed: {error}")
    except urllib.error.URLError as error:
        raise ReleaseInfoError(f"GET {url} failed: {error}")


def git_show(ref, path):
    """Return a file's text at a ref, or None if it does not exist there."""
    result = _run(["git", "show", f"{ref}:{path}"])
    return result.stdout if result.returncode == 0 else None


def pr_number_of(subject):
    match = PR_SUFFIX.search(subject) or PR_MERGE.match(subject)
    return int(match.group(1)) if match else None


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
        # Python versions CI tests that pyproject's classifiers don't list.
        "classifier_gaps": [
            v for v in after["ci_python"] if v not in after["classifier_python"]
        ],
    }


def settings_defaults(ref):
    """Portal settings read through portal_config_settings or getattr(settings,
    ...) in non-test code at ref: name -> {"defaults": [...], "files": [...]}."""
    result = _run(
        [
            "git",
            "grep",
            "-l",
            "-E",
            r"portal_config_settings\.(pop|get)|getattr\(\s*settings",
            ref,
            "--",
            "tethys_*",
        ]
    )
    if result.returncode > 1:  # 1 means "no matches"
        raise ReleaseInfoError(f"git grep failed at {ref}: {result.stderr.strip()}")
    found = {}
    for line in result.stdout.splitlines():
        path = line.split(":", 1)[1] if ":" in line else line
        if not path.endswith(".py") or "/tests/" in path:
            continue
        text = git_show(ref, path) or ""
        for pattern in SETTING_PATTERNS:
            for match in pattern.finditer(text):
                name = match.group(1)
                default = (match.group(2) or "").split("#", 1)[0].strip().rstrip(",")
                entry = found.setdefault(name, {"defaults": set(), "files": set()})
                entry["defaults"].add(default or "<none>")
                entry["files"].add(path)
    return found


def settings_changes(prev_ref, target_ref):
    """New, removed and re-defaulted portal settings. A new setting or a
    changed default can silently change an upgraded portal's behavior."""
    before, after = settings_defaults(prev_ref), settings_defaults(target_ref)

    def show(entry):
        return {
            "defaults": sorted(entry["defaults"]),
            "files": sorted(entry["files"]),
        }

    return {
        "added": {n: show(e) for n, e in sorted(after.items()) if n not in before},
        "removed": sorted(n for n in before if n not in after),
        "default_changed": {
            n: {
                "before": sorted(before[n]["defaults"]),
                "after": sorted(e["defaults"]),
                "files": sorted(e["files"]),
            }
            for n, e in sorted(after.items())
            if n in before and before[n]["defaults"] != e["defaults"]
        },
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
    result["settings_changes"] = settings_changes(prev_ref, target_ref)
    result["whats_new"] = whats_new_status(prev_ref, target_ref, result["prs"])
    mark_coverage(result)
    try:
        result["whats_new"]["lost_entries"] = lost_entries(
            prev_ref, read_text=lambda path: git_show(target_ref, path)
        )
    except ReleaseInfoError as error:
        result["whats_new"]["lost_entries"] = []
        result["whats_new"]["lost_entries_not_checked"] = str(error)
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
    # Excluded PRs (CI, contributing) stay out of the release notes; they
    # need a What's New bullet only when users would notice them.
    excluded = {
        pr["number"]
        for pr in result["prs"]
        if pr["release_notes_category"] == "Excluded"
    }
    whats_new["range_prs_excluded"] = sorted(
        excluded & set(whats_new["range_prs_missing"])
    )
    accounted_for = set(covered) | shipped | excluded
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


def recent_line_tags(prev_tag, lines):
    """Final tags in the last `lines` X.Y lines, up to and including prev_tag."""
    match = FINAL_TAG.match(prev_tag)
    if not match:
        raise ReleaseInfoError(
            f"lost-entries needs a release tag like 4.6.1, got {prev_tag!r}."
        )
    prev = tuple(int(part) for part in match.groups())
    versions = [v for v in final_versions() if v <= prev]
    wanted = sorted({v[:2] for v in versions})[-lines:]
    return [fmt(v) for v in versions if v[:2] in wanted]


def lost_entries(prev_tag, read_text, lines=2):
    """Headings and PR links from recent releases' What's New pages that are
    in neither whats_new.rst nor prior_releases.rst now.

    Rotations have dropped entries before (the 4.5 "Buy Me a Soda" entry
    disappeared in #1296), so check every recent tag, not just prev_tag.
    read_text(path) returns the current text of a docs file.
    """
    current = (read_text(WHATS_NEW) or "") + "\n" + (read_text(PRIOR_RELEASES) or "")
    current_headings = {h.strip() for h in SECTION_HEADING.findall(current)}
    current_prs = set(PR_LINK.findall(current))
    lost = []
    for tag in recent_line_tags(prev_tag, lines):
        section = current_whats_new_section(git_show(tag, WHATS_NEW) or "")
        headings = [
            h.strip()
            for h in SECTION_HEADING.findall(section)
            if h.strip() not in RECURRING_HEADINGS
        ]
        missing_headings = [h for h in headings if h not in current_headings]
        missing_prs = sorted(
            {int(n) for n in PR_LINK.findall(section) if n not in current_prs}
        )
        if missing_headings or missing_prs:
            lost.append(
                {
                    "tag": tag,
                    "missing_headings": missing_headings,
                    "missing_pr_links": missing_prs,
                }
            )
    return lost


def lost_entries_command(prev_tag, path, lines):
    """lost-entries: check a worktree's files (or the current directory)."""
    root = repo_root(path or ".")

    def read_text(rel):
        try:
            with open(os.path.join(root, rel), encoding="utf-8") as handle:
                return handle.read()
        except FileNotFoundError:
            return None

    return {
        "checked": os.path.join(root, WHATS_NEW),
        "tags": recent_line_tags(prev_tag, lines),
        "lost": lost_entries(prev_tag, read_text, lines),
    }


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
# Coverage gaps from a CI run
# --------------------------------------------------------------------------


def coveralls_job_name(workflow):
    """Name of the Tests job that uploads to Coveralls, from the condition on
    the coveralls step: Tests (<platform>, <django>, <python>)."""
    block = re.search(
        r"if:([^\n]*)\n(?:(?!\n\s*- name:).)*?coveralls", workflow or "", re.S
    )
    if not block:
        return None
    condition = block.group(1)
    values = {
        key: re.search(rf"matrix\.{key}\s*==\s*'([^']+)'", condition)
        for key in ("platform", "django-version", "python-version")
    }
    if not all(values.values()):
        return None
    return "Tests ({}, {}, {})".format(
        values["platform"].group(1),
        values["django-version"].group(1),
        values["python-version"].group(1),
    )


def parse_coverage_table(log):
    """Rows of pytest-cov's terminal report (only files with misses are
    listed: pyproject sets skip_covered) and the TOTAL line."""
    rows, total, in_table = [], None, False
    for raw in log.splitlines():
        line = LOG_TIMESTAMP.sub("", raw.split("\t")[-1]).rstrip()
        if line.startswith("Name") and "Stmts" in line and "Miss" in line:
            in_table, rows = True, []
            continue
        if not in_table or not line or line.startswith("-"):
            continue
        if line.startswith("TOTAL"):
            total = line.split()[-1] if "%" in line else line
            in_table = False
            continue
        match = COVERAGE_ROW.match(line)
        if match:
            rows.append(
                {
                    "path": match.group(1),
                    "statements": int(match.group(2)),
                    "missed": int(match.group(3)),
                    "cover": match.group(4),
                    "missing": match.group(5).strip(),
                }
            )
    return rows, total


def missing_ranges(missing):
    """'103-107, 115, 40->42' -> [(103, 107), (115, 115)]; branch arcs skipped."""
    ranges = []
    for token in (t.strip() for t in missing.split(",")):
        if not token or "->" in token:
            continue
        start, _, end = token.partition("-")
        if start.isdigit() and (not end or end.isdigit()):
            ranges.append((int(start), int(end or start)))
    return ranges


def pr_for_commit(sha, head):
    """The PR that brought a commit to head: its own subject, or the first
    first-parent merge after it."""
    number = pr_number_of(run("git", "log", "-1", "--format=%s", sha).strip())
    if number:
        return number
    # head's first-parent chain back to where sha's history joins it, oldest
    # first. Once a commit on the chain contains sha, every later one does,
    # so binary-search for the first: the merge that brought sha in.
    # (--ancestry-path with --first-parent finds nothing for a commit made on
    # a merged PR branch.)
    chain = run("git", "rev-list", "--first-parent", "--reverse", head, f"^{sha}")
    chain = chain.split()
    low, high = 0, len(chain)
    while low < high:
        middle = (low + high) // 2
        if succeeds("git", "merge-base", "--is-ancestor", sha, chain[middle]):
            high = middle
        else:
            low = middle + 1
    if low == len(chain):
        return None
    # sha's child on the chain means sha itself is on the first-parent line: a
    # direct push with no PR (its own subject had no number), not part of the
    # next commit's PR.
    if run("git", "rev-parse", f"{chain[low]}^1").strip() == sha:
        return None
    return pr_number_of(run("git", "log", "-1", "--format=%s", chain[low]).strip())


def blame_prs(head, path, ranges):
    shas = set()
    for start, end in ranges:
        out = run(
            "git", "blame", "--porcelain", "-L", f"{start},{end}", head, "--", path
        )
        shas.update(re.findall(r"^([0-9a-f]{40}) \d+ \d+", out, re.MULTILINE))
    return sorted({n for n in (pr_for_commit(s, head) for s in shas) if n})


def coverage_gaps(run_id, job_name=None):
    data = gh_json(
        "run", "view", str(run_id), "--repo", REPO, "--json", "headSha,jobs,url"
    )
    head = data["headSha"]
    jobs = [j for j in data.get("jobs", []) if j["name"].startswith("Tests (")]
    warnings = []
    have_head = succeeds("git", "cat-file", "-e", f"{head}^{{commit}}")
    if not have_head:
        warnings.append(
            f"{head[:10]} is not in this clone; fetch it to attribute lines to PRs."
        )
    wanted = job_name or coveralls_job_name(
        git_show(head, ".github/workflows/tethys.yml") if have_head else None
    )
    job = next((j for j in jobs if j["name"] == wanted), None)
    if job is None and jobs:
        job = jobs[0]
        warnings.append(f"Job {wanted!r} not found; read {job['name']} instead.")
    if job is None:
        raise ReleaseInfoError(f"Run {run_id} has no Tests jobs.")
    log = run(
        "gh",
        "run",
        "view",
        str(run_id),
        "--repo",
        REPO,
        "--job",
        str(job["databaseId"]),
        "--log",
    )
    rows, total = parse_coverage_table(log)
    if total is None:
        warnings.append("No coverage report in the job log (did the tests run?).")
    for row in rows:
        row["ranges"] = missing_ranges(row["missing"])
        row["prs"] = blame_prs(head, row["path"], row["ranges"]) if have_head else []
    return {
        "run": data.get("url"),
        "head_sha": head,
        "job": job["name"],
        "total": total,
        "files": rows,
        "warnings": warnings,
    }


# --------------------------------------------------------------------------
# Sphinx :ref: and :doc: targets
# --------------------------------------------------------------------------


def repo_root(path):
    directory = path if os.path.isdir(path) else os.path.dirname(path) or "."
    return run("git", "-C", directory, "rev-parse", "--show-toplevel").strip()


def docs_targets(root):
    """All .. _label: anchors (lower-cased, as Sphinx compares them) and doc
    names under docs/ in a working tree."""
    labels, docs = set(), set()
    docs_dir = os.path.join(root, "docs")
    for directory, _, files in os.walk(docs_dir):
        if "_build" in directory.split(os.sep):
            continue
        for name in files:
            stem, ext = os.path.splitext(name)
            if ext != ".rst":  # docs/conf.py: source_suffix is .rst only
                continue
            rel = os.path.relpath(os.path.join(directory, stem), docs_dir)
            docs.add(rel.replace(os.sep, "/"))
            path = os.path.join(directory, name)
            with open(path, encoding="utf-8", errors="replace") as handle:
                labels.update(
                    label.lower() for label in REF_LABEL.findall(handle.read())
                )
    return labels, docs


def added_line_numbers(root, base, rel):
    """Line numbers a file adds relative to base (all lines for a new file)."""
    if not succeeds("git", "-C", root, "cat-file", "-e", f"{base}:{rel}"):
        return None
    out = run(
        "git", "-C", root, "diff", "--no-color", "--no-ext-diff", "-U0", base, "--", rel
    )
    numbers = set()
    for match in re.finditer(r"^@@ -\S+ \+(\d+)(?:,(\d+))? @@", out, re.MULTILINE):
        start, count = int(match.group(1)), int(match.group(2) or 1)
        numbers.update(range(start, start + count))
    return numbers


def resolve_doc(target, rel):
    """A :doc: target as a doc name under docs/ (absolute, or relative to the
    file that uses it)."""
    if target.startswith("/"):
        return target.lstrip("/")
    base = (
        os.path.dirname(os.path.relpath(rel, "docs")) if rel.startswith("docs/") else ""
    )
    return os.path.normpath(os.path.join(base, target)).replace(os.sep, "/")


def check_refs(paths, base, all_lines):
    # realpath: git reports the resolved top level, and /tmp or /var may be
    # symlinks (macOS), which would make relative paths climb out of the repo.
    root = os.path.realpath(repo_root(os.path.realpath(paths[0])))
    labels, docs = docs_targets(root)
    broken, checked, doc_roles = [], 0, []
    for path in paths:
        rel = os.path.relpath(os.path.realpath(path), root)
        with open(
            os.path.join(root, rel), encoding="utf-8", errors="replace"
        ) as handle:
            lines = handle.read().splitlines()
        wanted = None if all_lines else added_line_numbers(root, base, rel)
        for number, line in enumerate(lines, start=1):
            if wanted is not None and number not in wanted:
                continue
            for role, pattern in (("ref", REF_ROLE), ("doc", DOC_ROLE)):
                for match in pattern.finditer(line):
                    target = (match.group(1) or match.group(2)).strip()
                    checked += 1
                    if role == "ref":
                        ok = target.lower() in labels
                    else:
                        ok = resolve_doc(target, rel) in docs
                        doc_roles.append(
                            {"file": rel, "line": number, "target": target}
                        )
                    if not ok:
                        broken.append(
                            {
                                "file": rel,
                                "line": number,
                                "role": role,
                                "target": target,
                            }
                        )
    warnings = []
    if checked == 0 and not all_lines:
        warnings.append(
            f"No refs on lines added since {base}. If the edits are committed, "
            "pass --base <up>/main (or --all-lines)."
        )
    return {
        "root": root,
        "base": None if all_lines else base,
        "checked": checked,
        "broken": broken,
        "warnings": warnings,
        # What's New prefers :ref: (add a .. _label: to the page if needed).
        "doc_roles": doc_roles,
    }


# --------------------------------------------------------------------------
# Tutorial solution tags
# --------------------------------------------------------------------------


def tutorial_script_values(ref):
    text = git_show(ref, TUTORIAL_SCRIPT)
    if text is None:
        raise ReleaseInfoError(f"{TUTORIAL_SCRIPT} not found at {ref}.")
    values = {}
    for node in ast.parse(text).body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            if node.targets[0].id in ("tethys_version", "tutorial_repos"):
                values[node.targets[0].id] = ast.literal_eval(node.value)
    return values.get("tethys_version"), values.get("tutorial_repos") or {}


def tutorial_release_name(prefix, version):
    """The release title update_tutorial_tags.py gives each tag."""
    title = prefix.replace("-", " ").replace("_", " ").title()
    if "solution" in title.lower():
        return f"{title} - Tethys Platform {version}"
    return f"{title} Solution - Tethys Platform {version}"


def tutorial_tags(ref, version=None):
    """Dry run of update_tutorial_tags.py: what it would create, with the
    equivalent gh commands. Creates nothing."""
    script_version, repos = tutorial_script_values(ref)
    version = version or script_version
    warnings = []
    if script_version != version:
        warnings.append(
            f"{TUTORIAL_SCRIPT} at {ref} has tethys_version = {script_version!r}, "
            f"not {version!r}; the prep PR should change it."
        )
    plan = []
    for repo, branches in repos.items():
        info = gh_api_optional(f"repos/{repo}")
        if info is None:
            warnings.append(f"Could not read {repo} (missing, or no access).")
        can_push = ((info or {}).get("permissions") or {}).get("push")
        tags = set(
            run(
                "gh",
                "api",
                "--paginate",
                f"repos/{repo}/tags",
                "--jq",
                ".[].name",
            ).split()
        )
        for branch, prefix in branches.items():
            tag = f"{prefix}-{version}"
            head = gh_api_optional(f"repos/{repo}/branches/{branch}")
            sha = (head or {}).get("commit", {}).get("sha")
            if not sha:
                warnings.append(f"Could not read branch {branch} of {repo}.")
            status = "exists" if tag in tags else ("no branch" if not sha else "create")
            entry = {
                "repo": repo,
                "branch": branch,
                "tag": tag,
                "sha": sha,
                "status": status,
                "can_push": can_push,
                "release_name": tutorial_release_name(prefix, version),
            }
            if status == "create":
                entry["command"] = shlex.join(
                    [
                        "gh",
                        "release",
                        "create",
                        tag,
                        "--repo",
                        repo,
                        "--target",
                        sha,
                        "--title",
                        entry["release_name"],
                        "--notes",
                        "",
                    ]
                )
            plan.append(entry)
    linked = set(
        re.sub(r"\.git$", "", m)
        for m in re.findall(
            r"github\.com/(tethysplatform/[A-Za-z0-9_.-]+)",
            run(
                "git",
                "grep",
                "-h",
                "-o",
                "-E",
                r"github\.com/tethysplatform/[A-Za-z0-9_.-]+",
                ref,
                "--",
                "docs/tutorials",
                check=False,
            ),
        )
    )
    return {
        "ref": ref,
        "version": version,
        "to_create": sum(p["status"] == "create" for p in plan),
        "plan": plan,
        "no_push_access": sorted({p["repo"] for p in plan if not p["can_push"]}),
        # Repos the tutorials link to that the script doesn't tag.
        "linked_but_not_in_script": sorted(
            r for r in linked - set(repos) if r.lower() != REPO
        ),
        "warnings": warnings,
    }


# --------------------------------------------------------------------------
# conda-forge feedstock recipe
# --------------------------------------------------------------------------


def raw_package_name(spec):
    return re.split(r"[\s<>=!~\[;]", spec.strip(), maxsplit=1)[0]


def package_name(spec):
    """Name for comparing across files: lower case, '_' and '-' alike."""
    return raw_package_name(spec).lower().replace("_", "-")


def on_conda_forge(spec):
    """Whether conda-forge has the package. anaconda.org keeps each package's
    own spelling (djangorestframework_simplejwt, hs_restclient), so try the
    recipe's spelling first, then the '_'/'-' variants."""
    raw = raw_package_name(spec)
    for name in dict.fromkeys(
        [raw, raw.lower(), raw.replace("-", "_"), raw.replace("_", "-")]
    ):
        if http_get(f"https://api.anaconda.org/package/conda-forge/{name}"):
            return True
    return False


def recipe_run_requirements(meta):
    lines = meta.splitlines()
    start = next(
        (i for i, line in enumerate(lines) if line.strip() == "requirements:"), None
    )
    if start is None:
        return []
    deps, indent = [], None
    for line in lines[start + 1 :]:
        if indent is None:
            match = re.match(r"^(\s*)run:\s*$", line)
            if match:
                indent = len(match.group(1))
            continue
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        depth = len(line) - len(line.lstrip())
        if stripped.startswith("- ") and depth >= indent:
            deps.append(stripped[2:].split("#", 1)[0].strip())
        elif depth <= indent:
            break
    return deps


def environment_run_dependencies(text):
    """environment.yml dependencies above its docs/test block."""
    deps, inside = [], False
    for line in text.splitlines():
        if line.strip() == "dependencies:":
            inside = True
            continue
        if not inside:
            continue
        if re.match(r"^\s*#\s*(docs|tests?)\b", line, re.IGNORECASE):
            break
        match = re.match(r"^\s*-\s+([^#\s][^#]*)", line)
        if match:
            deps.append(match.group(1).strip())
    return deps


def pyproject_dependencies(text):
    block = re.search(r"^dependencies\s*=\s*\[(.*?)^\]", text or "", re.S | re.M)
    return re.findall(r"\"([^\"]+)\"", block.group(1)) if block else []


def min_python(requires):
    match = re.search(r">=\s*(\d+\.\d+)", requires or "")
    return match.group(1) if match else None


def version_key(text):
    return tuple(int(p) for p in re.findall(r"\d+", text or "")[:2]) or (0,)


def global_python_min():
    data = gh_api_optional(PINNING_FILE)
    if not data or "content" not in data:
        return None
    text = base64.b64decode(data["content"]).decode()
    match = re.search(r"^python_min:\s*\n(?:\s*#.*\n)*\s*-\s*'([\d.]+)'", text, re.M)
    return match.group(1) if match else None


def python_min_verdict(recipe_min, ci_support, tethys_min, global_min):
    """Check and advice for the recipe's python_min.

    The build uses the recipe's own python_min if it sets one, otherwise the
    value in .ci_support (conda-forge's global value at the last rerender).
    conda-forge policy: set it in the recipe only when Tethys needs more than
    the global value.
    """
    ci_values = sorted(set(ci_support.values()), key=version_key)
    effective = recipe_min or (ci_values or [None])[0]
    detail = {
        "recipe": recipe_min,
        "ci_support": ci_support,
        "effective": effective,
        "tethys_requires": tethys_min,
        "conda_forge_global": global_min,
    }
    warnings, advice = [], []
    if global_min is None:
        warnings.append(
            "Could not read conda-forge's global python_min (gh api failed or the "
            "pinning file changed shape); python_min advice is incomplete."
        )
    ok = effective == tethys_min
    # No override and Tethys's minimum below the global one: the build uses
    # the global value, which is what conda-forge wants.
    if (
        not ok
        and not recipe_min
        and global_min
        and tethys_min
        and effective == global_min
        and version_key(tethys_min) <= version_key(global_min)
    ):
        ok = True
    if recipe_min and global_min and version_key(recipe_min) <= version_key(global_min):
        advice.append(
            f"The recipe sets python_min {recipe_min}, which is not above "
            f"conda-forge's global {global_min}; the linter will hint to remove it. "
            "If you remove it, rerender in the same PR so .ci_support picks up "
            "the global value."
        )
    if (
        global_min
        and not recipe_min
        and any(v != global_min for v in ci_support.values())
    ):
        advice.append(
            ".ci_support is out of date with conda-forge's global python_min; "
            "rerender (@conda-forge-admin, please rerender)."
        )
    if recipe_min and tethys_min and version_key(recipe_min) > version_key(tethys_min):
        advice.append(
            f"The recipe's python_min {recipe_min} is above Tethys's minimum "
            f"{tethys_min}: lower it to {tethys_min}, or remove it if that is not "
            "above conda-forge's global value."
        )
    if tethys_min and global_min and version_key(tethys_min) > version_key(global_min):
        if recipe_min != tethys_min:
            advice.append(
                f"Tethys needs Python {tethys_min}, above conda-forge's global "
                f'{global_min}: set python_min = "{tethys_min}.*" in the recipe.'
            )
    check = {
        "check": "effective python_min fits requires-python",
        "ok": ok,
        "detail": detail,
    }
    return check, advice, warnings


def feedstock_check(feedstock_dir, tag):
    """Compare a feedstock clone's recipe with a Tethys tag. Read-only: it
    downloads the tag's source tarball to hash it and queries conda-forge."""
    recipe_path = os.path.join(feedstock_dir, "recipe", "meta.yaml")
    try:
        with open(recipe_path, encoding="utf-8") as handle:
            meta = handle.read()
    except FileNotFoundError:
        raise ReleaseInfoError(f"No recipe at {recipe_path}.")
    sets = dict(re.findall(r'{%\s*set\s+(\w+)\s*=\s*"([^"]*)"\s*%}', meta))
    sha_match = re.search(r"sha256:\s*([0-9a-f]{64})", meta)
    build_match = re.search(r"^\s*number:\s*(\d+)", meta, re.M)
    ci_support = {}
    ci_dir = os.path.join(feedstock_dir, ".ci_support")
    for name in sorted(os.listdir(ci_dir)) if os.path.isdir(ci_dir) else []:
        if name.endswith(".yaml"):
            with open(os.path.join(ci_dir, name), encoding="utf-8") as handle:
                match = re.search(
                    r"^python_min:\s*\n-\s*'?([\d.]+)", handle.read(), re.M
                )
            if match:
                ci_support[name] = match.group(1)

    pyproject = git_show(tag, "pyproject.toml") or ""
    requires = re.search(r'requires-python\s*=\s*"([^"]+)"', pyproject)
    tethys_min = min_python(requires.group(1) if requires else "")
    global_min = global_python_min()
    recipe_min = sets.get("python_min", "").rstrip(".*") or None

    run_deps = recipe_run_requirements(meta)
    recipe_names = {package_name(d) for d in run_deps}
    env_deps = environment_run_dependencies(git_show(tag, "environment.yml") or "")
    env_names = {package_name(d) for d in env_deps} - {"python"}
    required = {package_name(d) for d in pyproject_dependencies(pyproject)}

    tarball = f"https://github.com/{REPO}/archive/refs/tags/{tag}.tar.gz"
    content = http_get(tarball)
    actual_sha = hashlib.sha256(content).hexdigest() if content else None
    missing_on_channel = sorted(
        raw_package_name(dep)
        for dep in run_deps
        if package_name(dep) != "python" and not on_conda_forge(dep)
    )

    checks = [
        {
            "check": "version matches tag",
            "ok": sets.get("version") == tag,
            "detail": sets.get("version"),
        },
        {
            "check": "sha256 matches tag tarball",
            "ok": bool(sha_match) and sha_match.group(1) == actual_sha,
            "detail": actual_sha,
        },
        {
            "check": "every run requirement is on conda-forge",
            "ok": not missing_on_channel,
            "detail": missing_on_channel,
        },
        {
            "check": "pyproject's required dependencies are in run",
            "ok": not (required - recipe_names),
            "detail": sorted(required - recipe_names),
        },
    ]
    check, advice, warnings = python_min_verdict(
        recipe_min, ci_support, tethys_min, global_min
    )
    checks.append(check)
    return {
        "feedstock": feedstock_dir,
        "tag": tag,
        "build_number": int(build_match.group(1)) if build_match else None,
        "checks": checks,
        "advice": advice,
        "warnings": warnings,
        "env_not_in_recipe": sorted(env_names - recipe_names),
        "recipe_not_in_env": sorted(recipe_names - env_names - {"python"}),
    }


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


# --------------------------------------------------------------------------
# Packaging consistency
# --------------------------------------------------------------------------


# PyPI names whose conda-forge package is named differently.
CONDA_NAMES = {"docker": "docker-py"}


def python_packages(ref):
    """Top-level ``tethys_*`` Python packages in the tree at a ref."""
    folders = run("git", "ls-tree", "-d", "--name-only", ref).split()
    return sorted(
        folder
        for folder in folders
        if folder.startswith("tethys_")
        and succeeds("git", "cat-file", "-e", f"{ref}:{folder}/__init__.py")
    )


def packaging_check(ref):
    """Files that list Tethys's contents by hand, compared with what they copy.

    CI builds each package without installing it on its own, so a dependency or
    a new package missing from one of these lists ships unnoticed.
    """
    pyproject = git_show(ref, "pyproject.toml")
    if pyproject is None:
        raise ReleaseInfoError(f"pyproject.toml not found at {ref}.")
    required = {package_name(spec) for spec in pyproject_dependencies(pyproject)}
    required = {CONDA_NAMES.get(name, name) for name in required}
    findings = []
    for path in ("environment.yml", "micro_environment.yml"):
        text = git_show(ref, path)
        if text is None:
            findings.append({"file": path, "problem": "file not found"})
            continue
        listed = {package_name(spec) for spec in environment_run_dependencies(text)}
        missing = sorted(required - listed)
        if missing:
            findings.append(
                {
                    "file": path,
                    "problem": "required dependencies of pyproject.toml are missing; "
                    "a package built from this file can't import Tethys",
                    "missing": missing,
                    "note": "Names are compared as written. Before treating one "
                    "as missing, check whether its conda package has another name.",
                }
            )
    packages = python_packages(ref)
    dockerfile = git_show(ref, "Dockerfile")
    if dockerfile is None:
        findings.append({"file": "Dockerfile", "problem": "file not found"})
    else:
        copied = set(
            re.findall(r"^COPY\s+(?:--\S+\s+)*(\S+)\s", dockerfile, re.MULTILINE)
        )
        if not copied & set(packages) and "." not in copied:
            findings.append(
                {
                    "file": "Dockerfile",
                    "problem": "no per-package COPY lines were recognised; check by hand",
                }
            )
        elif "." not in copied:
            missing = [name for name in packages if name not in copied]
            if missing:
                findings.append(
                    {
                        "file": "Dockerfile",
                        "problem": "packages in the repository are not copied into "
                        "the image; a portal that loads them fails to start",
                        "missing": missing,
                    }
                )
    return {
        "ref": ref,
        "ok": not findings,
        "required_dependencies": sorted(required),
        "python_packages": packages,
        "findings": findings,
    }


# --------------------------------------------------------------------------
# Release announcement
# --------------------------------------------------------------------------


def docs_inventory(base=DOCS_STABLE):
    """The published docs' Sphinx inventory: (version, {label or doc: URL})."""
    raw = http_get(base + "objects.inv")
    if raw is None:
        return None, {}
    marker = b"compressed using zlib.\n"
    split = raw.find(marker)
    if split == -1:
        raise ReleaseInfoError(f"{base}objects.inv is not a Sphinx inventory.")
    header = raw[:split].decode(errors="replace")
    version = re.search(r"# Version: (.*)", header)
    targets = {}
    body = zlib.decompress(raw[split + len(marker) :]).decode(errors="replace")
    for line in body.splitlines():
        match = INVENTORY_LINE.match(line)
        if match and match.group(2) in ("std:label", "std:doc"):
            name, uri = match.group(1), match.group(4)
            targets[name.lower()] = base + uri.replace("$", name)
    return (version.group(1).strip() if version else None), targets


def whats_new_sections(text):
    """The current release's sections of whats_new.rst as (heading, body)."""
    section = current_whats_new_section(text)
    matches = list(SECTION_HEADING.finditer(section))
    sections = []
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(section)
        body = section[match.end() : end].strip()
        # A ``.. _label:`` above the next heading belongs to that heading.
        body = re.sub(r"(\n\s*\.\. _[^\n]+:\s*)+$", "", body).strip()
        sections.append((match.group(1).strip(), body))
    return sections


def section_links(body, targets):
    """The :ref: and :doc: targets of a section, with their published URLs."""
    links = []
    for pattern, kind in ((REF_ROLE, "ref"), (DOC_ROLE, "doc")):
        for match in pattern.finditer(body):
            target = (match.group(1) or match.group(2)).strip()
            key = target.lower() if kind == "ref" else target.lstrip("/")
            links.append({kind: target, "url": targets.get(key)})
    return links


def announcement_discussions(line, version):
    """Where an announcement goes, and any that already cover this release."""
    data = gh_json(
        "api",
        "graphql",
        "-f",
        'query=query{repository(owner:"tethysplatform",name:"tethys"){id '
        "hasDiscussionsEnabled discussionCategories(first:50){nodes{id name}}}}",
    )["data"]["repository"]
    category = next(
        (
            node
            for node in data["discussionCategories"]["nodes"]
            if node["name"] == ANNOUNCEMENT_CATEGORY
        ),
        None,
    )
    mentions = re.compile(rf"(?<![\d.]){re.escape(line)}(?![\d])")
    posts = []
    if category:
        # Only this category, so older announcements aren't pushed out of the
        # page by other discussions.
        posts = gh_json(
            "api",
            "graphql",
            "-f",
            "query=query($category:ID!){repository(owner:"
            '"tethysplatform",name:"tethys"){discussions(first:100,'
            "categoryId:$category,orderBy:{field:CREATED_AT,direction:DESC})"
            "{nodes{number title url createdAt}}}}",
            "-f",
            f"category={category['id']}",
        )["data"]["repository"]["discussions"]["nodes"]
    existing = [
        {key: node[key] for key in ("number", "title", "url", "createdAt")}
        for node in posts
        if version in node["title"] or mentions.search(node["title"])
    ]
    result = {
        "enabled": data["hasDiscussionsEnabled"],
        "repository_id": data["id"],
        "category": ANNOUNCEMENT_CATEGORY,
        "category_id": category["id"] if category else None,
        "existing": existing,
    }
    if category:
        result["create_command"] = shlex.join(
            ["gh", "api", "graphql", "-f", f"query={CREATE_DISCUSSION}"]
            + ["-f", f"repo={data['id']}", "-f", f"category={category['id']}"]
            + ["-f", "title=<TITLE>", "-F", "body=@<BODY_FILE>"]
        )
    return result


def announcement_link(title, body_file):
    """A link that opens GitHub's new-discussion form with the draft filled in.

    Discussions have no draft state. The form posts nothing until its author
    presses the button, so it is the closest thing to one.
    """
    try:
        with open(body_file, encoding="utf-8") as handle:
            body = handle.read()
    except OSError as error:
        raise ReleaseInfoError(f"Can't read {body_file}: {error}")
    query = urllib.parse.urlencode(
        {"category": ANNOUNCEMENT_CATEGORY.lower(), "title": title, "body": body}
    )
    url = f"https://github.com/{REPO}/discussions/new?{query}"
    warnings = []
    if len(url) > 8000:
        warnings.append(
            f"The link is {len(url)} characters; GitHub may refuse one that long. "
            "Shorten the text, or post with the create_command instead."
        )
    return {
        "url": url,
        "length": len(url),
        "posts_anything": False,
        "warnings": warnings,
    }


def latest_published(version):
    """Whether each channel a user installs from already serves the version."""
    channels = {}
    pypi = http_get("https://pypi.org/pypi/tethys-platform/json")
    if pypi:
        channels["pypi"] = version in json.loads(pypi).get("releases", {})
    forge = http_get("https://api.anaconda.org/package/conda-forge/tethys-platform")
    if forge:
        channels["conda-forge"] = version in json.loads(forge).get("versions", [])
    return channels


def announcement(prev_tag, version):
    """Facts for drafting the release announcement. Posts nothing."""
    parsed = FINAL_TAG.match(version)
    if not parsed:
        raise ReleaseInfoError(f"{version} is not an X.Y.Z version.")
    major, minor, patch = (int(part) for part in parsed.groups())
    kind = "patch" if patch else ("minor" if minor else "major")
    line = f"{major}.{minor}"
    text = git_show(version, WHATS_NEW)
    if text is None:
        raise ReleaseInfoError(
            f"Tag {version} was not found. Fetch the tags after publishing."
        )
    warnings = []

    release = gh_api_optional(f"repos/{REPO}/releases/tags/{version}")
    if release is None or release.get("draft"):
        warnings.append(f"Release {version} is not published; announce it afterwards.")
    docs_version, targets = docs_inventory()
    if docs_version is None:
        warnings.append(f"Could not read {DOCS_STABLE}objects.inv; links unresolved.")
    elif not docs_version.startswith(line):
        warnings.append(
            f"The stable docs are still version {docs_version}, not {line}: links "
            "in the announcement would show the old pages. Wait for Read the Docs."
        )
    channels = latest_published(version)
    for channel, available in channels.items():
        if not available:
            warnings.append(
                f"{channel} doesn't serve {version} yet; installing from it gives "
                "an older version."
            )

    highlights, upgrade_notes, fixes = [], None, None
    for heading, body in whats_new_sections(text):
        if heading == UPGRADE_HEADING:
            upgrade_notes = {"rst": body, "links": section_links(body, targets)}
        elif heading == "Bug Fixes":
            fixes = body
        elif heading not in RECURRING_HEADINGS:
            highlights.append(
                {"heading": heading, "rst": body, "links": section_links(body, targets)}
            )
    unresolved = sorted(
        {
            link.get("ref") or link.get("doc")
            for item in highlights + ([upgrade_notes] if upgrade_notes else [])
            for link in item["links"]
            if link["url"] is None
        }
    )
    if unresolved and docs_version:
        warnings.append(
            "No published page for: " + ", ".join(unresolved) + ". Link to What's "
            "New for these, or wait for the stable docs to rebuild."
        )

    prs = prs_in_range(prev_tag, version)["prs"]
    authors = sorted(
        {pr["author"] for pr in prs if pr["author"] and "[bot]" not in pr["author"]},
        key=str.lower,
    )
    authors = [author for author in authors if not author.startswith("app/")]
    discussions = announcement_discussions(line, version)
    if discussions["existing"]:
        warnings.append(
            "An announcement may already exist: "
            + ", ".join(item["url"] for item in discussions["existing"])
        )
    if not discussions["category_id"]:
        warnings.append(f"No {ANNOUNCEMENT_CATEGORY} discussion category was found.")

    migration_guide = None
    if kind == "major":
        major = int(version.split(".")[0])
        migration_guide = targets.get(f"migrate_{major - 1}_to_{major}")
        if migration_guide is None:
            warnings.append(
                f"No app migration guide (label migrate_{major - 1}_to_{major}) is "
                "in the published docs; a major release's announcement links one."
            )

    title = f"Tethys Platform {line} is here!"
    if kind == "patch":
        title = f"Tethys Platform {version} released"
    return {
        "version": version,
        "line": line,
        "kind": kind,
        "previous_tag": prev_tag,
        "suggested_title": title,
        "release_url": (release or {}).get("html_url"),
        "docs_stable_version": docs_version,
        "published": channels,
        "links": {
            "whats_new": targets.get("whats_new", DOCS_STABLE + "whats_new.html"),
            "upgrade": targets.get("update_tethys"),
            "installation": targets.get("development_installation"),
            "app_migration": migration_guide,
            "issues": f"https://github.com/{REPO}/issues",
            "discussions": f"https://github.com/{REPO}/discussions",
        },
        "highlights": highlights,
        "upgrade_notes": upgrade_notes,
        "bug_fixes_rst": fixes,
        "contributors": authors,
        "new_contributors": sorted(
            set(NEW_CONTRIBUTOR.findall((release or {}).get("body") or "")),
            key=str.lower,
        ),
        "discussion": discussions,
        "warnings": warnings,
    }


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

    cg = sub.add_parser("coverage-gaps", help="missed lines in a CI run, by PR")
    cg.add_argument("run_id", help="tethys.yml run id (gh run list)")
    cg.add_argument("--job", help="Tests job name (default: the Coveralls job)")

    cr = sub.add_parser("check-refs", help="check :ref:/:doc: targets resolve")
    cr.add_argument("files", nargs="+", help=".rst files (in any worktree)")
    cr.add_argument("--base", default="HEAD", help="check lines added since REF")
    cr.add_argument("--all-lines", action="store_true", help="check every line")

    le = sub.add_parser("lost-entries", help="What's New entries dropped since")
    le.add_argument("prev_tag", help="previous release tag, e.g. 4.6.1")
    le.add_argument("--path", help="worktree to check (default: this one)")
    le.add_argument("--lines", type=int, default=2, help="X.Y lines to check")

    tt = sub.add_parser("tutorial-tags", help="plan the tutorial solution tags")
    tt.add_argument(
        "--ref", default=None, help="ref with the script (default: <up>/main)"
    )
    tt.add_argument("--version", help="X.Y to tag (default: the script's)")

    fc = sub.add_parser("feedstock-check", help="check a conda-forge recipe")
    fc.add_argument("feedstock_dir", help="clone of the feedstock")
    fc.add_argument("tag", help="Tethys release tag, e.g. 4.7.0")

    pc = sub.add_parser("packaging-check", help="hand-kept packaging lists agree")
    pc.add_argument("ref", help="commit, branch or tag to check, e.g. upstream/main")

    al = sub.add_parser(
        "announcement-link", help="prefilled new-discussion form for a draft"
    )
    al.add_argument("title")
    al.add_argument("body_file", help="the Markdown draft")

    an = sub.add_parser("announcement", help="facts for the release announcement")
    an.add_argument("prev_tag", help="previous release tag, e.g. 4.6.1")
    an.add_argument("version", help="the published version, e.g. 4.7.0")

    args = parser.parse_args(argv)
    try:
        if args.command == "next-version":
            output = next_version(args.kind, args.line)
        elif args.command == "prs":
            output = prs_in_range(args.prev_ref, args.target_ref)
        elif args.command == "cherry-check":
            output = cherry_check(args.onto_ref, args.commits)
        elif args.command == "coverage-gaps":
            output = coverage_gaps(args.run_id, args.job)
        elif args.command == "check-refs":
            output = check_refs(args.files, args.base, args.all_lines)
        elif args.command == "lost-entries":
            output = lost_entries_command(args.prev_tag, args.path, args.lines)
        elif args.command == "tutorial-tags":
            remote = upstream_remote()
            ref = args.ref or (f"{remote}/main" if remote else "main")
            output = tutorial_tags(ref, args.version)
        elif args.command == "feedstock-check":
            output = feedstock_check(args.feedstock_dir, args.tag)
        elif args.command == "announcement":
            output = announcement(args.prev_tag, args.version)
        elif args.command == "announcement-link":
            output = announcement_link(args.title, args.body_file)
        elif args.command == "packaging-check":
            output = packaging_check(args.ref)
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
