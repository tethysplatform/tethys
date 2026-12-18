#!/usr/bin/env python3
"""Post-release checks for a published Tethys Platform version.

Installs a published package the way a user would, builds a portal with it and
checks that the portal works. Unlike release_info.py this script changes
things, but only in these places:

* the work directory named with ``--workdir`` (environments, portals, app
  clones, logs). It refuses a work directory inside a git repository;
* local processes it starts (the development server), stopped by process id;
* Docker containers and one network per check. Their names start with
  ``tethys-prc-`` and they carry a label naming the check's directory; the
  script only starts, stops or removes an object that has that label.

It never touches the repository, GitHub or a published package.

    post_release_check.py fresh   --source {pypi,conda-forge,micro} --version X.Y.Z --workdir DIR
    post_release_check.py docker  --version X.Y.Z --workdir DIR
    post_release_check.py upgrade --from X.Y.Z --to X.Y.Z --workdir DIR [--db {sqlite,postgres}]
    post_release_check.py smoke   --url URL [--username NAME] [--password PASSWORD]
    post_release_check.py serve   --workdir DIR --name NAME
    post_release_check.py stop    --workdir DIR [--name NAME]
    post_release_check.py clean   --workdir DIR [--name NAME]
    post_release_check.py status  --workdir DIR

Each command prints JSON to stdout and progress to stderr. A check also saves
its report as ``report.json`` in its directory. Exit status: 0 when every step
and check passed, 1 when one failed, 2 for a usage or setup error.

Python and Django versions default to the newest ones in the release tag's CI
matrix, so run it from a clone of tethysplatform/tethys with the tags fetched,
or pass ``--python`` and ``--django``.
"""

import argparse
import hashlib
import http.cookiejar
import json
import os
import re
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

MARKER = "tethys-post-release-check"
DOCKER_PREFIX = "tethys-prc-"
DOCKER_LABEL = "org.tethysplatform.post-release-check"
CHECK_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")
ANSI = re.compile(r"\x1b\[[0-9;]*m")
VERSION = re.compile(r"\d+\.\d+\.\d+\S*")
ADMIN_USER = "admin"
ADMIN_PASSWORD = "pass"
DB_NAME = "tethys_platform"
DB_USER = "tethys_default"
DB_PASSWORD = "pass"
PYPI_INDEX = "https://pypi.org/simple"
GITHUB = "https://github.com/"
TETHYS_REPO = "tethysplatform/tethys"
# Variables that would make the check use something other than the fresh
# environment: another interpreter's packages, another portal, another index.
DROPPED_ENV = (
    "PYTHONPATH",
    "PYTHONHOME",
    "PYTHONSTARTUP",
    "VIRTUAL_ENV",
    "CONDA_PREFIX",
    "CONDA_DEFAULT_ENV",
    "CONDA_PROMPT_MODIFIER",
    "DYLD_LIBRARY_PATH",
    "DYLD_FALLBACK_LIBRARY_PATH",
    "LD_LIBRARY_PATH",
    "DJANGO_SETTINGS_MODULE",
    "CONDARC",
)
DROPPED_ENV_PREFIXES = ("TETHYS_", "PIP_", "UV_", "GIT_", "PG")
SERVICE_SETTING_METHODS = (
    "persistent_store_settings",
    "spatial_dataset_service_settings",
    "dataset_service_settings",
    "web_processing_service_settings",
    "scheduler_settings",
    "secure_map_service_settings",
)
# Tutorial solutions that run with nothing but Tethys: no service to assign and
# no data to download. --tutorials X.Y installs each at its <prefix>-X.Y tag.
DEFAULT_TUTORIALS = (
    ("tethysplatform/tethysapp-dam_inventory", "intermediate"),
    ("tethysplatform/tethysapp-bokeh_tutorial", "solution"),
    ("tethysplatform/tethysapp-map_layout_tutorial", "configure-map-layout-solution"),
)
LOG_PROBLEMS = re.compile(r"Traceback \(most recent call last\)|Internal Server Error")
ERROR_LINE = re.compile(r"\b\w*(Error|Exception)\b: ")
INSTALL_FAILED = re.compile(r"installation failed", re.IGNORECASE)
MIGRATION_LINE = re.compile(r"^\[([ X])\]\s+(\S+)")
APP_LINK = re.compile(r'href="(/apps/[A-Za-z0-9_-]+/)"')
CSRF_INPUT = re.compile(r'name="csrfmiddlewaretoken" value="([^"]+)"')
STATIC_LINK = re.compile(r'(?:href|src)="(/static/[^"?#]+)')


class CheckError(Exception):
    """A usage or setup problem: nothing could be checked."""


class StepFailed(Exception):
    """A step of a check failed: the report says which."""


def say(message):
    print(f"[{time.strftime('%H:%M:%S')}] {message}", file=sys.stderr, flush=True)


def tail(text, lines=25):
    return "\n".join(text.strip().splitlines()[-lines:])


def reported_version(output):
    """The version ``tethys version`` printed, ignoring warnings around it."""
    lines = [ANSI.sub("", line).strip() for line in output.splitlines()]
    for line in reversed(lines):
        if VERSION.fullmatch(line):
            return line
    found = VERSION.search(lines[-1]) if lines else None
    return found.group(0) if found else tail(output, 3)


# ---------------------------------------------------------------------------
# Environment, tools and versions
# ---------------------------------------------------------------------------


def clean_environ():
    """The caller's environment without what would leak into a fresh install."""
    env = {}
    ignored = []
    for key, value in os.environ.items():
        if key in DROPPED_ENV or key.startswith(DROPPED_ENV_PREFIXES):
            ignored.append(key)
        else:
            env[key] = value
    # An index or channel set in the user's own configuration is not what a
    # new user gets, so pip reads no configuration file and uses PyPI.
    env["PIP_CONFIG_FILE"] = os.devnull
    # Packages in the user's own site directory aren't part of the environment.
    env["PYTHONNOUSERSITE"] = "1"
    env["PIP_INDEX_URL"] = PYPI_INDEX
    env["PIP_NO_INPUT"] = "1"
    env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    return env, sorted(ignored)


def find_conda(explicit):
    """A conda-compatible program: --conda, then the PATH, then the shell's."""
    if explicit:
        if not Path(explicit).is_file():
            raise CheckError(f"--conda {explicit} is not a file.")
        return explicit
    for name in ("mamba", "micromamba", "conda"):
        found = shutil.which(name)
        if found:
            return found
    for variable in ("MAMBA_EXE", "CONDA_EXE"):
        found = os.environ.get(variable)
        if found and Path(found).is_file():
            return found
    return None


def conda_create(conda):
    """``conda create`` that ignores the user's create_default_packages."""
    command = [conda, "create", "-y", "--override-channels"]
    if Path(conda).name.split(".")[0] == "conda":
        command.append("--no-default-packages")
    return command


def require_tools(source, python, conda):
    """Fail before anything is created or replaced if a tool is missing."""
    if shutil.which("ps") is None:
        raise CheckError("The ps program is needed to track the server process.")
    if source in ("conda-forge", "micro"):
        if conda is None:
            raise CheckError(
                "The conda-forge and micro checks need conda, mamba or micromamba. "
                "Put one on the PATH or pass --conda <path>."
            )
        return
    current = f"{sys.version_info.major}.{sys.version_info.minor}"
    if shutil.which("uv") is None and conda is None and current != python:
        raise CheckError(
            f"Need Python {python} for this check, but this is Python {current} "
            "and neither uv nor conda is available to provide it."
        )


def require_docker():
    if shutil.which("docker") is None:
        raise CheckError("Docker is not installed or not on the PATH.")
    result = subprocess.run(
        ["docker", "info", "--format", "{{.ServerVersion}}"],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise CheckError(f"Docker is not running: {tail(result.stderr, 3)}")


def version_key(text):
    return tuple(int(part) for part in re.findall(r"\d+", text))


def ci_matrix(version):
    """Python and Django versions the release tag's CI tests, newest last."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import release_info

        matrix = release_info.support_matrix(version)
    except Exception as error:  # the tag isn't here, or this isn't a clone
        raise CheckError(
            f"Can't read the CI matrix of tag {version} ({error}). Run from a clone "
            "of tethysplatform/tethys with the tags fetched, or pass --python and "
            "--django."
        )
    pythons = sorted(matrix["ci_python"], key=version_key)
    djangos = sorted(matrix["ci_django"], key=version_key)
    if not pythons or not djangos:
        raise CheckError(
            f"No CI matrix found at tag {version}; pass --python and --django."
        )
    return pythons, djangos


def pick_versions(args, versions):
    """--python/--django, or the newest ones every given tag tests."""
    python, django = args.python, args.django
    if python and django:
        return python, django
    pythons, djangos = None, None
    for version in versions:
        tag_pythons, tag_djangos = ci_matrix(version)
        pythons = (
            tag_pythons if pythons is None else [p for p in pythons if p in tag_pythons]
        )
        djangos = (
            tag_djangos if djangos is None else [d for d in djangos if d in tag_djangos]
        )
    if not pythons or not djangos:
        raise CheckError(
            f"Tags {versions} share no tested Python or Django version; pass "
            "--python and --django."
        )
    return python or pythons[-1], django or djangos[-1]


def published(version):
    """What to install: a published version."""
    return {"version": version, "sha": None, "label": version, "matrix_ref": version}


def install_target(args):
    """What to check: a published --version, or a release candidate --ref."""
    source = getattr(args, "source", None)  # the docker check has no source
    if source == "git" and not args.ref:
        raise CheckError("--source git needs --ref <commit, branch or tag>.")
    if not args.ref:
        if not args.version:
            raise CheckError("Pass the published version to check, or --ref.")
        return published(args.version)
    if source not in ("git", None):
        raise CheckError(f"--ref doesn't apply to --source {source}; use --source git.")
    result = subprocess.run(
        ["git", "rev-parse", "--verify", f"{args.ref}^{{commit}}"],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise CheckError(
            f"{args.ref} is not a commit in this clone. Run from a clone of "
            "tethysplatform/tethys that has it."
        )
    sha = result.stdout.strip()
    return {
        "version": None,
        "sha": sha,
        "expected": development_version(sha),
        "label": f"commit {sha[:9]}",
        "matrix_ref": sha,
    }


def development_version(sha):
    """The version setuptools_scm gives a build of the commit, if it can be told.

    Tethys builds without the commit in the version, so a build of a commit N
    past tag X.Y.Z reports X.Y.(Z+1).devN, and a build of the tag reports X.Y.Z.
    """
    described = subprocess.run(
        ["git", "describe", "--tags", "--long", "--match", "[0-9]*.[0-9]*.[0-9]*", sha],
        capture_output=True,
        text=True,
    ).stdout.strip()
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)-(\d+)-g[0-9a-f]+", described)
    if not match:
        return None
    major, minor, patch, distance = (int(part) for part in match.groups())
    if distance == 0:
        return f"{major}.{minor}.{patch}"
    return f"{major}.{minor}.{patch + 1}.dev{distance}"


def record_build(check, reported, target, what):
    """Check that what runs was built from the candidate commit."""
    if target["expected"] is None:
        check.warn(
            f"Couldn't work out the version a build of {target['label']} reports, "
            f"so it isn't confirmed that {what} ({reported}) was built from it."
        )
        return
    check.record(
        f"{what} was built from {target['label']} ({target['expected']})",
        reported == target["expected"],
        reported,
    )


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


# ---------------------------------------------------------------------------
# Check directories and state
# ---------------------------------------------------------------------------


def workdir_path(text):
    path = Path(text).expanduser().resolve()
    probe = path
    while not probe.exists():
        probe = probe.parent
    inside = subprocess.run(
        ["git", "-C", str(probe), "rev-parse", "--is-inside-work-tree"],
        capture_output=True,
        text=True,
    )
    if inside.returncode == 0 and inside.stdout.strip() == "true":
        raise CheckError(
            f"{path} is inside a git repository. Use a scratch directory outside "
            "it: the environments are large and must not end up in a commit."
        )
    return path


def read_state(check_dir):
    state_file = check_dir / "state.json"
    if not state_file.is_file():
        return None
    try:
        state = json.loads(state_file.read_text())
    except json.JSONDecodeError:
        return None
    if not isinstance(state, dict) or state.get("marker") != MARKER:
        return None
    return state


def check_dirs(workdir, name=None):
    """Directories of earlier checks in the work directory (by state file)."""
    if not workdir.is_dir():
        return []
    found = []
    for child in sorted(workdir.iterdir()):
        if child.is_dir() and read_state(child) and name in (None, child.name):
            found.append(child)
    if name and not found:
        raise CheckError(f"No check named {name} in {workdir}.")
    return found


class Check:
    """One check: its directory, its state, its report and its steps."""

    def __init__(self, workdir, name, replace):
        if not CHECK_NAME.fullmatch(name):
            raise CheckError(
                f"{name!r} can't be a check name: use letters, digits, '.', '_' "
                "and '-', starting with a letter or digit."
            )
        self.name = name
        self.dir = workdir / name
        if self.dir.exists():
            if read_state(self.dir) is None:
                raise CheckError(
                    f"{self.dir} exists and wasn't made by this script. Choose "
                    "another --name or --workdir."
                )
            if not replace:
                raise CheckError(
                    f"{self.dir} already holds a check. Pass --replace to stop "
                    "and delete it first, or choose another --name."
                )
            removed = remove_check(self.dir)
            if not removed["ok"]:
                raise CheckError(
                    f"Couldn't replace {self.dir}: {removed['kept_because']}"
                )
        self.logs = self.dir / "logs"
        self.logs.mkdir(parents=True)
        self.env_dir = self.dir / "env"
        self.home = self.dir / "tethys_home"
        self.state = {"marker": MARKER, "name": name}
        self.environ, ignored = clean_environ()
        self.environ["TETHYS_HOME"] = str(self.home)
        self.report = {
            "check": name,
            "ok": False,
            "directory": str(self.dir),
            "ignored_environment": ignored,
            "steps": [],
            "checks": [],
            "warnings": [],
        }
        self.save_state()

    def save_state(self):
        (self.dir / "state.json").write_text(json.dumps(self.state, indent=2))

    def docker_name(self, suffix=""):
        """A Docker name for this check that no other work directory shares."""
        digest = hashlib.sha1(str(self.dir).encode()).hexdigest()[:8]
        return f"{DOCKER_PREFIX}{self.name}-{digest}{suffix}"

    def docker_label(self):
        return ["--label", f"{DOCKER_LABEL}={self.dir}"]

    def use_env(self):
        """Put the environment's programs first on the PATH."""
        folders = [self.env_dir / "bin", self.env_dir / "Scripts", self.env_dir]
        present = [str(folder) for folder in folders if folder.is_dir()]
        self.environ["PATH"] = os.pathsep.join(present + [self.environ.get("PATH", "")])

    def program(self, name):
        for folder in ("bin", "Scripts", ""):
            for suffix in ("", ".exe"):
                candidate = self.env_dir / folder / (name + suffix)
                if candidate.is_file():
                    return str(candidate)
        raise StepFailed(f"{name} is not in the environment {self.env_dir}.")

    def step(self, title, cmd, cwd=None, timeout=3600, required=True, advisory=False):
        """Run a command, log its output, record it, and return (ok, output).

        A failed step ends the check unless ``required`` is False. An
        ``advisory`` step never fails the check: its caller turns a failure
        into a warning.
        """
        number = len(self.report["steps"]) + 1
        slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
        log_file = self.logs / f"{number:02d}-{slug}.log"
        say(f"{self.name}: {title}")
        started = time.time()
        command = shlex.join(str(part) for part in cmd)
        try:
            result = subprocess.run(
                [str(part) for part in cmd],
                # Never the caller's directory: from a Tethys checkout, Python
                # would import the checkout instead of the installed package.
                cwd=cwd or self.dir,
                env=self.environ,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                text=True,
                errors="replace",
                timeout=timeout,
            )
            output, code = result.stdout, result.returncode
        except subprocess.TimeoutExpired as error:
            output = (error.stdout or "") if isinstance(error.stdout, str) else ""
            output += f"\nTimed out after {timeout} seconds."
            code = -1
        except FileNotFoundError:
            output, code = f"{cmd[0]} was not found.", -1
        log_file.write_text(f"$ {command}\n{output}\n[exit {code}]\n")
        record = {
            "step": title,
            "ok": code == 0,
            "seconds": round(time.time() - started, 1),
            "command": command,
            "log": str(log_file),
        }
        if code != 0:
            record["output_tail"] = tail(output)
        if advisory:
            record["advisory"] = True
        self.report["steps"].append(record)
        if code != 0 and required and not advisory:
            raise StepFailed(f"{title} failed (exit {code}). See {log_file}.")
        return code == 0, output

    def record(self, name, ok, detail=""):
        self.report["checks"].append(
            {"check": name, "ok": bool(ok), "detail": str(detail)}
        )
        if not ok:
            say(f"{self.name}: FAILED check: {name} ({detail})")

    def warn(self, message):
        if message not in self.report["warnings"]:
            self.report["warnings"].append(message)

    def finish(self):
        steps_ok = all(
            step["ok"] for step in self.report["steps"] if not step.get("advisory")
        )
        checks_ok = all(check["ok"] for check in self.report["checks"])
        self.report["ok"] = bool(
            steps_ok and checks_ok and not self.report.get("error")
        )
        (self.dir / "report.json").write_text(json.dumps(self.report, indent=2))
        return self.report


# ---------------------------------------------------------------------------
# Building an environment and a portal
# ---------------------------------------------------------------------------


def create_python_env(check, python, conda):
    """A bare Python environment with pip, for the PyPI install."""
    uv = shutil.which("uv")
    if uv:
        check.step(
            f"Create a Python {python} environment (uv)",
            [uv, "venv", "--seed", "--python", python, check.env_dir],
        )
    elif conda:
        check.step(
            f"Create a Python {python} environment (conda)",
            conda_create(conda)
            + ["-p", check.env_dir, "-c", "conda-forge", f"python={python}", "pip"],
        )
    else:
        current = f"{sys.version_info.major}.{sys.version_info.minor}"
        if current != python:
            raise CheckError(
                f"Need Python {python} for the PyPI check, but this is Python "
                f"{current} and neither uv nor conda is available to provide it."
            )
        check.step(
            f"Create a Python {python} environment (venv)",
            [sys.executable, "-m", "venv", check.env_dir],
        )
    check.use_env()


def install_package(check, source, target, python, django, conda, extra=()):
    """Create the environment and install Tethys from the given source."""
    if source in ("pypi", "git"):
        create_python_env(check, python, conda)
        pip_install(check, target, django, extra)
        return
    if conda is None:
        raise CheckError(
            "The conda-forge and micro checks need conda, mamba or micromamba. "
            "Put one on the PATH or pass --conda <path>."
        )
    check.step(
        f"Create the environment from {source}",
        conda_create(conda)
        + ["-p", check.env_dir]
        + conda_specs(source, target["version"], python, django)
        + list(extra),
    )
    check.use_env()


def conda_specs(source, version, python, django):
    if source == "micro":
        channels = ["-c", "tethysplatform", "-c", "conda-forge"]
        package = f"micro-tethys-platform={version}"
    else:
        channels = ["-c", "conda-forge"]
        package = f"tethys-platform={version}"
    return channels + [package, f"django={django}", f"python={python}"]


def pip_install(check, target, django, extra=()):
    if target["sha"]:
        # The commit must be on GitHub: pip builds it from there, as a user
        # installing a development version would.
        requirement = f"tethys-platform @ git+{GITHUB}{TETHYS_REPO}.git@{target['sha']}"
    else:
        requirement = f"tethys-platform=={target['version']}"
    check.step(
        f"pip install Tethys ({target['label']})",
        [check.program("python"), "-m", "pip", "install"]
        + [requirement, f"django=={django}.*", *extra],
    )


def confirm_version(check, target):
    ok, output = check.step("tethys version", [check.program("tethys"), "version"])
    reported = reported_version(output)
    if target["sha"]:
        record_build(check, reported, target, "tethys")
    else:
        check.record(
            f"tethys version is {target['version']}",
            reported == target["version"],
            reported,
        )
    # A requirement of Tethys itself that isn't met is a packaging gap. Other
    # packages' metadata can disagree too; that is a warning to read.
    ok, output = check.step(
        "pip check", [check.program("python"), "-m", "pip", "check"], advisory=True
    )
    lines = output.splitlines()
    own = [line for line in lines if re.match(r"tethys[-_]platform\b", line, re.I)]
    check.record(
        f"Tethys's own requirements are met ({target['label']})",
        not own,
        "; ".join(own),
    )
    others = [line for line in lines if line not in own]
    if not ok and others:
        check.warn(
            f"pip check reports unmet requirements: {tail(chr(10).join(others), 8)}"
        )


def create_portal(check):
    tethys = check.program("tethys")
    check.step("tethys gen portal_config", [tethys, "gen", "portal_config"])
    check.step(
        "tethys db configure",
        [tethys, "db", "configure", "-y"]
        + ["--portal-superuser-name", ADMIN_USER]
        + ["--portal-superuser-password", ADMIN_PASSWORD],
    )


def manage_py(check):
    """The installed package's manage.py (and proof that it is the installed one)."""
    ok, output = check.step(
        "Locate manage.py",
        [
            check.program("python"),
            "-c",
            "import tethys_portal; print(tethys_portal.__file__)",
        ],
    )
    package = Path(output.strip().splitlines()[-1]).resolve().parent
    if check.env_dir.resolve() not in package.parents:
        raise StepFailed(
            f"tethys_portal was imported from {package}, which is outside the "
            f"environment {check.env_dir}."
        )
    return str(package / "manage.py")


def applied_migrations(check, manage, title):
    ok, output = check.step(
        title, [check.program("python"), manage, "showmigrations", "--plan"]
    )
    applied, pending = [], []
    for line in output.splitlines():
        match = MIGRATION_LINE.match(line.strip())
        if match:
            (applied if match.group(1) == "X" else pending).append(match.group(2))
    return applied, pending


def django_checks(check, manage):
    """The database is fully migrated and Tethys's models match its migrations.

    Returns the applied migrations.
    """
    applied, pending = applied_migrations(check, manage, "List migrations")
    labels = sorted(
        {name.split(".")[0] for name in applied + pending if name.startswith("tethys_")}
    )
    check.record(
        "database has no unapplied migrations",
        bool(labels) and not pending,
        ", ".join(pending) if labels else "no Tethys migrations were listed",
    )
    # Other packages answer for their own migrations; a release can only fix
    # Tethys's, so only those are checked.
    ok, output = check.step(
        "Tethys models match migrations",
        [check.program("python"), manage, "makemigrations", "--check", "--dry-run"]
        + labels,
        required=False,
    )
    check.record(
        "Tethys models have no changes missing from the migrations",
        ok and bool(labels),
        tail(output, 12) if not ok else ", ".join(labels),
    )
    return applied


# ---------------------------------------------------------------------------
# Tutorial solution apps
# ---------------------------------------------------------------------------


def parse_app(spec):
    """``owner/repo@tag`` -> (repo, tag)."""
    repo, _, tag = spec.partition("@")
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo) or not tag:
        raise CheckError(
            f"--app {spec}: expected owner/repo@tag, e.g. "
            "tethysplatform/tethysapp-bokeh_tutorial@solution-4.7"
        )
    return repo, tag


def describe_app(clone):
    """What the cloned app declares: package, URL and service settings."""
    app_files = sorted(clone.glob("tethysapp/*/app.py"))
    if not app_files:
        return {"package": None, "root_url": None, "service_settings": []}
    text = app_files[0].read_text(errors="replace")
    root_url = re.search(r"""root_url\s*=\s*["']([^"']+)["']""", text)
    package = app_files[0].parent.name
    return {
        "package": package,
        "root_url": root_url.group(1) if root_url else package.replace("_", "-"),
        "service_settings": [
            name
            for name in SERVICE_SETTING_METHODS
            if re.search(rf"def {name}\b", text)
        ],
    }


def app_specs(args):
    """--tutorials X.Y expands to the default set; --app adds to it."""
    specs = []
    if args.tutorials:
        specs = [
            f"{repo}@{prefix}-{args.tutorials}" for repo, prefix in DEFAULT_TUTORIALS
        ]
    specs += [spec for spec in args.app if spec not in specs]
    for spec in specs:
        parse_app(spec)  # a malformed --app is a usage error, found up front
    return specs


def install_apps(check, specs):
    """Clone each tutorial solution at its tag and ``tethys install -d`` it."""
    apps = []
    for spec in specs:
        repo, tag = parse_app(spec)
        clone = check.dir / "apps" / f"{repo.split('/')[-1]}@{tag}"
        check.step(
            f"Clone {repo}@{tag}",
            [
                "git",
                "clone",
                "--depth",
                "1",
                "--branch",
                tag,
                f"{GITHUB}{repo}.git",
                clone,
            ],
        )
        app = {"repo": repo, "tag": tag, **describe_app(clone)}
        if app["package"] is None:
            check.record(
                f"{repo}@{tag} is a Tethys app", False, "no tethysapp/*/app.py"
            )
            continue
        if app["service_settings"]:
            check.warn(
                f"{repo}@{tag} declares {', '.join(app['service_settings'])}. Its "
                "pages aren't checked: it stays out of the apps library until "
                "those services are assigned."
            )
        ok, output = check.step(
            f"tethys install {app['package']}",
            [check.program("tethys"), "install", "-d", "-q", "-v"],
            cwd=clone,
            required=False,
        )
        # tethys install reports a failed pip install and still exits 0.
        ok = ok and not INSTALL_FAILED.search(ANSI.sub("", output))
        app["installed"] = ok
        check.record(
            f"{app['package']} installs", ok, tail(output, 6) if not ok else tag
        )
        apps.append(app)
    if apps:
        ok, output = check.step("tethys list", [check.program("tethys"), "list"])
        for app in apps:
            listed = bool(
                re.search(rf"^\s*{re.escape(app['package'])}\b", output, re.M)
            )
            check.record(f"{app['package']} is listed by tethys list", listed)
    return apps


# ---------------------------------------------------------------------------
# The development server
# ---------------------------------------------------------------------------


def process_field(pid, field):
    try:
        result = subprocess.run(
            ["ps", "-p", str(pid), "-o", f"{field}="],
            capture_output=True,
            text=True,
            env={**os.environ, "LC_ALL": "C", "TZ": "UTC"},
        )
    except FileNotFoundError:
        raise CheckError("The ps program is needed to track the server process.")
    return result.stdout.strip() if result.returncode == 0 else ""


def process_command(pid):
    return process_field(pid, "command")


def server_alive(check_dir, state):
    """Whether the recorded pid is still the server this check started.

    The server runs the environment's own programs, so its command line holds
    the check directory, and it started when the state says it did. Anything
    else that has the pid now is not ours.
    """
    pid = state.get("server_pid")
    if not pid:
        return False
    if f"{check_dir}{os.sep}" not in process_command(pid):
        return False
    started = state.get("server_started")
    return not started or process_field(pid, "lstart") == started


def forget_server(check_dir, state):
    state.pop("server_pid", None)
    state.pop("server_started", None)
    if (check_dir / "state.json").is_file():
        (check_dir / "state.json").write_text(json.dumps(state, indent=2))


def start_server(check_dir, environ, tethys, port):
    """Start ``tethys start`` in its own process group; return its pid."""
    log_file = check_dir / "logs" / "server.log"
    with open(log_file, "a") as log:
        log.write(f"\n--- tethys start on port {port} ---\n")
        log.flush()
        process = subprocess.Popen(
            [tethys, "start", "-p", f"127.0.0.1:{port}"],
            cwd=check_dir,
            env=environ,
            stdout=log,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
        )
    return process.pid, log_file


def stop_server(check_dir, state):
    """Stop the server this check started, and nothing else."""
    pid = state.get("server_pid")
    if not pid:
        return "no server recorded"
    if not server_alive(check_dir, state):
        forget_server(check_dir, state)
        return f"pid {pid} is not this check's server any more"
    outcome = "stopped"
    try:
        os.killpg(os.getpgid(pid), signal.SIGTERM)
        for _ in range(20):
            if not process_command(pid):
                break
            time.sleep(0.5)
        else:
            os.killpg(os.getpgid(pid), signal.SIGKILL)
            outcome = "killed"
    except ProcessLookupError:
        outcome = "already stopped"
    forget_server(check_dir, state)
    return outcome


def wait_for_http(url, timeout, still_running):
    """Poll until the URL answers below 500, or raise StepFailed."""
    deadline = time.time() + timeout
    last = "no answer"
    while time.time() < deadline:
        problem = still_running()
        if problem:
            raise StepFailed(problem)
        try:
            request = urllib.request.Request(url, headers={"User-Agent": MARKER})
            with urllib.request.urlopen(request, timeout=10) as response:
                if response.status < 500:
                    return
        except urllib.error.HTTPError as error:
            if error.code < 500:
                return
            last = f"HTTP {error.code}"
        except (urllib.error.URLError, OSError) as error:
            last = str(error)
        time.sleep(2)
    raise StepFailed(f"{url} didn't answer within {timeout} seconds ({last}).")


def serve_env(check_dir, state, environ, timeout=180):
    """Start the dev server of an environment check and wait until it answers."""
    tethys = state["tethys"]
    port = free_port()
    pid, log_file = start_server(check_dir, environ, tethys, port)
    state.update(
        {
            "server_pid": pid,
            "server_started": process_field(pid, "lstart"),
            "port": port,
        }
    )
    (check_dir / "state.json").write_text(json.dumps(state, indent=2))
    url = f"http://127.0.0.1:{port}"

    def still_running():
        if not process_command(pid):
            return f"tethys start exited. See {log_file}:\n{tail(log_file.read_text())}"
        return None

    wait_for_http(url + "/", timeout, still_running)
    return url, log_file


def run_server_checks(check, apps, label=""):
    """Start the server, run the page checks, stop it, and read its log."""
    say(f"{check.name}: starting the development server")
    started = time.time()
    # From before start-up, so an app that fails to load is seen too.
    server_log = check.logs / "server.log"
    offset = server_log.stat().st_size if server_log.is_file() else 0
    try:
        url, log_file = serve_env(check.dir, check.state, check.environ)
    except StepFailed as error:
        check.report["steps"].append(
            {"step": f"{label}tethys start", "ok": False, "output_tail": str(error)}
        )
        stop_server(check.dir, check.state)
        raise
    check.report["steps"].append(
        {
            "step": f"{label}tethys start",
            "ok": True,
            "seconds": round(time.time() - started, 1),
            "command": f"tethys start -p 127.0.0.1:{check.state['port']}",
            "log": str(log_file),
        }
    )
    try:
        results = smoke(url, ADMIN_USER, ADMIN_PASSWORD, apps)
    finally:
        stop_server(check.dir, check.state)
    for result in results:
        check.record(label + result["check"], result["ok"], result["detail"])
    with open(log_file, errors="replace") as log:
        log.seek(offset)
        problems = [line.strip() for line in log if LOG_PROBLEMS.search(line)]
    check.record(
        f"{label}server log has no errors",
        not problems,
        f"{len(problems)} problem line(s) in {log_file}" if problems else "",
    )
    return results


# ---------------------------------------------------------------------------
# Page checks
# ---------------------------------------------------------------------------


class Browser:
    """A cookie-keeping HTTP client: enough to log in and fetch pages."""

    def __init__(self, base):
        self.base = base.rstrip("/")
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.jar)
        )

    def fetch(self, path, data=None):
        url = self.base + path
        headers = {"User-Agent": MARKER, "Referer": url}
        body = urllib.parse.urlencode(data).encode() if data is not None else None
        request = urllib.request.Request(url, data=body, headers=headers)
        try:
            with self.opener.open(request, timeout=120) as response:
                text = response.read().decode(errors="replace")
                return response.status, response.geturl(), text
        except urllib.error.HTTPError as error:
            return error.code, url, error.read().decode(errors="replace")
        except (urllib.error.URLError, OSError) as error:
            return 0, url, str(error)


def smoke(base, username, password, apps=()):
    """Page checks against a running portal. Returns a list of check results."""
    results = []

    def add(name, ok, detail=""):
        results.append({"check": name, "ok": bool(ok), "detail": str(detail)})

    browser = Browser(base)
    status, url, body = browser.fetch("/")
    add("home page answers", status == 200, f"HTTP {status} at {url}")

    status, url, body = browser.fetch("/accounts/login/")
    token = CSRF_INPUT.search(body)
    add("login page renders", status == 200 and token, f"HTTP {status}")

    static = STATIC_LINK.search(body)
    if static:
        static_status, _, _ = browser.fetch(static.group(1))
        add(
            "static files are served",
            static_status == 200,
            f"HTTP {static_status} {static.group(1)}",
        )
    else:
        add("static files are served", False, "no /static/ link on the login page")

    if token:
        form = {
            "username": username,
            "password": password,
            "csrfmiddlewaretoken": token.group(1),
            "login-submit": "",
        }
        status, url, body = browser.fetch("/accounts/login/", form)
        has_session = any(cookie.name == "sessionid" for cookie in browser.jar)
        logged_in = status == 200 and has_session and "/accounts/login" not in url
        add(f"{username} can log in", logged_in, f"HTTP {status} at {url}")

    status, url, body = browser.fetch("/apps/")
    links = sorted(set(APP_LINK.findall(body)))
    add("apps library renders", status == 200, f"HTTP {status}, {len(links)} app(s)")
    for app in apps:
        if app.get("installed") and not app.get("service_settings"):
            link = f"/apps/{app['root_url']}/"
            add(f"{app['package']} is in the apps library", link in links, link)
            if link not in links:
                links.append(link)
    for link in links:
        status, url, body = browser.fetch(link)
        add(f"app page {link} loads", status == 200, f"HTTP {status}")

    status, url, body = browser.fetch("/admin/")
    add(
        "admin site opens for the superuser",
        status == 200 and "/admin/login" not in url,
        f"HTTP {status} at {url}",
    )
    return results


# ---------------------------------------------------------------------------
# Docker helpers
# ---------------------------------------------------------------------------


def docker(*args, check=False):
    try:
        result = subprocess.run(["docker", *args], capture_output=True, text=True)
    except FileNotFoundError:
        result = subprocess.CompletedProcess(args, 127, "", "docker was not found")
    if check and result.returncode != 0:
        raise StepFailed(f"docker {' '.join(args)} failed: {tail(result.stderr, 5)}")
    return result


def docker_owner(check_dir, name, network=False):
    """Whether a Docker object is this check's: ours, foreign, absent or unknown.

    Names are global to the Docker host and the state file can be edited, so
    the label put on the object when it was created is what decides.
    """
    if not name.startswith(DOCKER_PREFIX):
        return "foreign"
    # A network's labels are at the top level; a container's are in its config.
    labels = ".Labels" if network else ".Config.Labels"
    result = docker(
        "network" if network else "container",
        "inspect",
        "-f",
        f'{{{{index {labels} "{DOCKER_LABEL}"}}}}',
        name,
    )
    if result.returncode == 0:
        return "ours" if result.stdout.strip() == str(check_dir) else "foreign"
    # Only Docker's own answer about this object counts as "it doesn't exist".
    # A daemon that can't be reached also says "no such file" (its socket).
    gone = re.search(
        rf"no such (container|network|object): {re.escape(name)}\b"
        rf"|network {re.escape(name)} not found",
        result.stderr,
        re.IGNORECASE,
    )
    return "absent" if gone else "unknown"


def own_containers(check_dir, state):
    return [
        name
        for name in state.get("containers", [])
        if docker_owner(check_dir, name) == "ours"
    ]


def remove_docker_objects(check_dir, state):
    """Remove the check's containers and network.

    Returns (removed, remaining, skipped). ``remaining`` holds what may still
    exist: a removal that failed, or an object Docker couldn't be asked about.
    ``skipped`` holds objects that exist under a recorded name without this
    check's label (another check's, or this one's if its directory was moved).
    """
    removed, remaining, skipped = [], [], []
    objects = [(name, False) for name in state.get("containers", [])]
    if state.get("network"):
        objects.append((state["network"], True))
    for name, network in objects:
        owner = docker_owner(check_dir, name, network)
        if owner == "unknown":
            remaining.append(name)
        elif owner == "foreign":
            skipped.append(name)
        elif owner == "ours":
            command = ["network", "rm", name] if network else ["rm", "-f", "-v", name]
            (removed if docker(*command).returncode == 0 else remaining).append(name)
    return removed, remaining, skipped


def container_exit(container):
    """None while the container runs and isn't unhealthy, else what went wrong."""
    result = docker(
        "inspect",
        "-f",
        "{{.State.Running}} {{.State.ExitCode}} "
        "{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}",
        container,
    )
    if result.returncode != 0:
        return f"container {container} is gone"
    running, code, health = result.stdout.split()
    if running == "true" and health != "unhealthy":
        return None
    logs = docker("logs", "--tail", "400", container)
    text = logs.stdout + logs.stderr
    # The last error line says more than the tail of a crash loop.
    errors = [line.strip() for line in text.splitlines() if ERROR_LINE.search(line)]
    reason = errors[-1] if errors else tail(text, 15)
    state = "is unhealthy" if running == "true" else f"exited ({code})"
    return f"container {container} {state}: {reason}"


def start_postgres(check, user, password, database, publish):
    """A PostgreSQL container for the check; returns its published host port."""
    name = check.docker_name("-db")
    # Recorded first so a container that was created but failed to start is
    # still cleaned up; the label decides whether a recorded name is ours.
    check.state.setdefault("containers", []).append(name)
    check.save_state()
    command = ["docker", "run", "-d", "--name", name, *check.docker_label()]
    port = None
    if publish:
        port = free_port()
        command += ["-p", f"127.0.0.1:{port}:5432"]
    else:
        command += ["--network", check.state["network"], "--network-alias", "db"]
    command += ["-e", f"POSTGRES_USER={user}", "-e", f"POSTGRES_PASSWORD={password}"]
    if database:
        command += ["-e", f"POSTGRES_DB={database}"]
    check.step(
        "Start a PostgreSQL container", command + [check.state["postgres_image"]]
    )
    ready = ["docker", "exec", name, "pg_isready", "-U", user]
    for _ in range(60):
        if subprocess.run(ready, capture_output=True).returncode == 0:
            # The image restarts the server once after initialising it.
            time.sleep(3)
            if subprocess.run(ready, capture_output=True).returncode == 0:
                return port
        time.sleep(2)
    raise StepFailed(f"PostgreSQL in {name} didn't become ready.")


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------


def run_check(check, body):
    """Run a check's body; always write the report and stop what it started."""
    try:
        body()
    except (StepFailed, CheckError) as error:
        check.report["error"] = str(error)
        say(f"{check.name}: {error}")
    finally:
        stop_server(check.dir, check.state)
        for container in own_containers(check.dir, check.state):
            docker("stop", container)
    report = check.finish()
    say(f"{check.name}: {'PASSED' if report['ok'] else 'FAILED'}")
    return report


def note_extra_packages(check, packages, before=()):
    """Say plainly that the run had help a new user doesn't get."""
    if packages:
        check.report["also_installed"] = list(packages)
        check.warn(
            f"Installed {', '.join(packages)} as well as Tethys. A new user doesn't "
            "get these, so this run doesn't show that the package works on its own."
        )
    if before:
        check.report["also_installed_before"] = list(before)
        check.warn(
            f"The previous version was installed with {', '.join(before)}. Without "
            "it that version no longer installs or runs from today's packages."
        )


def fresh(args):
    workdir = workdir_path(args.workdir)
    target = install_target(args)
    python, django = pick_versions(args, [target["matrix_ref"]])
    conda = find_conda(args.conda)
    require_tools(args.source, python, conda)
    specs = app_specs(args)
    check = Check(workdir, args.name or f"fresh-{args.source}", args.replace)
    note_extra_packages(check, args.also_install)
    check.state.update({"kind": "env"})
    check.report.update(
        {
            "source": args.source,
            "target": target["label"],
            "python": python,
            "django": django,
        }
    )

    def body():
        install_package(
            check, args.source, target, python, django, conda, args.also_install
        )
        check.state["tethys"] = check.program("tethys")
        check.save_state()
        confirm_version(check, target)
        create_portal(check)
        apps = install_apps(check, specs)
        check.report["apps"] = apps
        django_checks(check, manage_py(check))
        run_server_checks(check, apps)

    return run_check(check, body)


def record_image_version(check, reported, target):
    """The image holds the release, allowing for how the image is built.

    The Dockerfile copies .git but only part of the tree, so setuptools_scm
    sees a modified checkout and reports the next development version: an
    image of tag X.Y.Z says X.Y.(Z+1).dev0.
    """
    expected = target["version"] or target["expected"]
    if expected is None:
        record_build(check, reported, target, "the image")
        return
    accepted = [expected]
    release = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", expected)
    if release:
        major, minor, patch = (int(part) for part in release.groups())
        accepted.append(f"{major}.{minor}.{patch + 1}.dev0")
    check.record(
        f"the image was built from {target['label']}",
        reported in accepted,
        f"tethys version reports {reported}",
    )
    if reported in accepted and reported != expected:
        check.warn(
            f"tethys version in the image reports {reported}, not {expected}. The "
            "image copies .git without the whole tree, so the version is computed "
            "as if the checkout were modified. The code is the release's; the "
            "reported version is wrong for users."
        )


def docker_check(args):
    workdir = workdir_path(args.workdir)
    require_docker()
    if args.image_tag:
        tag = args.image_tag
    elif args.version:
        python, django = pick_versions(args, [args.version])
        tag = f"{args.version}-py{python}-dj{django}"
    else:
        raise CheckError("Pass --version, or --image-tag for a development image.")
    target = install_target(args)
    image = f"{args.image}:{tag}"
    check = Check(workdir, args.name or f"docker-{tag}", args.replace)
    network = check.docker_name()
    portal = check.docker_name("-portal")
    check.state.update(
        {
            "kind": "docker",
            "network": network,
            "containers": [],
            "postgres_image": args.postgres_image,
            "portal": portal,
        }
    )
    check.save_state()
    check.report.update({"image": image, "target": target["label"]})

    def body():
        # The release builds the image for one platform; naming it lets Docker
        # emulate it on other hosts (an Apple Silicon Mac, for example).
        check.step(
            f"docker pull {image}",
            ["docker", "pull", "--platform", args.platform, image],
            timeout=7200,
        )
        check.step(
            "Create a Docker network",
            ["docker", "network", "create", *check.docker_label(), network],
        )
        start_postgres(check, "postgres", "pass", None, publish=False)
        # Chosen after the pull, which can take long enough for a port to go.
        port = free_port()
        url = f"http://127.0.0.1:{port}"
        origins = f'"[http://localhost:{port}, http://127.0.0.1:{port}]"'
        check.state["port"] = port
        check.state["containers"].append(portal)
        check.save_state()
        check.step(
            "Start the portal container",
            ["docker", "run", "-d", "--name", portal, "--network", network]
            + check.docker_label()
            + ["--platform", args.platform]
            + ["-p", f"127.0.0.1:{port}:80"]
            + ["-e", "POSTGRES_PASSWORD=pass", "-e", "TETHYS_DB_HOST=db"]
            + ["-e", f"PORTAL_SUPERUSER_NAME={ADMIN_USER}"]
            + ["-e", f"PORTAL_SUPERUSER_PASSWORD={ADMIN_PASSWORD}"]
            + ["-e", f"CSRF_TRUSTED_ORIGINS={origins}", image],
        )
        say(f"{check.name}: waiting for the portal (the image configures itself)")
        try:
            wait_for_http(url + "/", args.boot_timeout, lambda: container_exit(portal))
            for result in smoke(url, ADMIN_USER, ADMIN_PASSWORD):
                check.record(result["check"], result["ok"], result["detail"])
            ok, output = check.step(
                "tethys version in the container",
                ["docker", "exec", portal, "bash", "-lc", "tethys version"],
                required=False,
            )
            record_image_version(check, reported_version(output), target)
        finally:
            # Kept whether the portal came up or not: it is the evidence.
            logs = docker("logs", portal)
            log_file = check.logs / "portal-container.log"
            log_file.write_text(logs.stdout + logs.stderr)
            problems = [
                line
                for line in (logs.stdout + logs.stderr).splitlines()
                if LOG_PROBLEMS.search(line)
            ]
            check.record(
                "container log has no errors",
                not problems,
                f"{len(problems)} problem line(s) in {log_file}" if problems else "",
            )

    return run_check(check, body)


def configure_postgres_portal(check, port):
    """Point the portal at the PostgreSQL container and create its tables."""
    tethys = check.program("tethys")
    settings = {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": DB_NAME,
        "USER": DB_USER,
        "PASSWORD": DB_PASSWORD,
        "HOST": "127.0.0.1",
        "PORT": port,
    }
    command = [tethys, "settings"]
    for key, value in settings.items():
        command += ["--set", f"DATABASES.default.{key}", value]
    check.step("tethys gen portal_config", [tethys, "gen", "portal_config"])
    check.step("Point the portal at PostgreSQL", command)
    check.step("tethys db migrate", [tethys, "db", "migrate"])
    check.step(
        "tethys db createsuperuser",
        [tethys, "db", "createsuperuser"]
        + ["--portal-superuser-name", ADMIN_USER]
        + ["--portal-superuser-password", ADMIN_PASSWORD],
    )


def upgrade(args):
    workdir = workdir_path(args.workdir)
    if args.db == "postgres":
        require_docker()
    target = install_target(args)
    previous = published(args.previous)
    python, django = pick_versions(args, [args.previous, target["matrix_ref"]])
    conda = find_conda(args.conda)
    require_tools(args.source, python, conda)
    specs = app_specs(args)
    check = Check(
        workdir, args.name or f"upgrade-{args.source}-{args.db}", args.replace
    )
    check.state.update({"kind": "env", "postgres_image": args.postgres_image})
    check.report.update(
        {
            "source": args.source,
            "from": args.previous,
            "to": target["label"],
            "database": args.db,
            "python": python,
            "django": django,
        }
    )
    note_extra_packages(check, args.also_install, args.also_install_before)
    with_pip = args.source in ("pypi", "git")
    driver = ["psycopg2-binary"] if args.db == "postgres" and with_pip else []
    extra_before = args.also_install_before + driver
    extra = args.also_install + driver

    def body():
        # 1. The previous release, with a portal and apps, as a user has it.
        # The previous release is always the published one (PyPI for git).
        install_package(
            check,
            "pypi" if with_pip else args.source,
            previous,
            python,
            django,
            conda,
            extra_before,
        )
        check.state["tethys"] = check.program("tethys")
        check.save_state()
        confirm_version(check, previous)
        if args.db == "postgres":
            port = start_postgres(check, DB_USER, DB_PASSWORD, DB_NAME, publish=True)
            configure_postgres_portal(check, port)
        else:
            create_portal(check)
        apps = install_apps(check, specs)
        check.report["apps"] = apps
        manage = manage_py(check)
        before, _ = applied_migrations(check, manage, "Migrations before the upgrade")
        run_server_checks(check, apps, label=f"{args.previous}: ")

        # 2. The documented upgrade: install the new version, then migrate.
        if with_pip:
            pip_install(check, target, django, extra)
        else:
            check.step(
                f"conda install tethys-platform={target['version']}",
                [conda, "install", "-y", "-p", check.env_dir, "--override-channels"]
                + conda_specs(args.source, target["version"], python, django)
                + extra,
            )
        confirm_version(check, target)
        tethys = check.program("tethys")
        for extra_step in args.before_migrate:
            check.step(f"tethys {extra_step}", [tethys, *shlex.split(extra_step)])
        check.step("tethys db migrate", [tethys, "db", "migrate"])

        # 3. The upgraded portal still works, with the same data.
        after = django_checks(check, manage_py(check))
        check.report["migrations_applied_by_upgrade"] = [
            name for name in after if name not in before
        ]
        run_server_checks(check, apps, label=f"{target['label']}: ")

    return run_check(check, body)


def smoke_command(args):
    results = smoke(args.url, args.username, args.password)
    return {"url": args.url, "ok": all(r["ok"] for r in results), "checks": results}


def environ_for(check_dir, state):
    environ, _ = clean_environ()
    environ["TETHYS_HOME"] = str(check_dir / "tethys_home")
    environ["PATH"] = os.pathsep.join(
        [str(Path(state["tethys"]).parent), environ.get("PATH", "")]
    )
    return environ


def serve(args):
    """Start a finished check's portal again, for checks by hand."""
    check_dir = check_dirs(workdir_path(args.workdir), args.name)[0]
    state = read_state(check_dir)
    containers = state.get("containers", [])
    lost = [name for name in containers if docker_owner(check_dir, name) != "ours"]
    if lost:
        raise CheckError(
            f"{check_dir.name} can't be served: its container(s) {', '.join(lost)} "
            "are gone or Docker isn't running. Run the check again with --replace."
        )
    if state.get("kind") == "docker":
        if "port" not in state:
            raise CheckError(f"{check_dir.name} never started a portal to serve.")
        for container in containers:
            docker("start", container, check=True)
        url = f"http://127.0.0.1:{state['port']}"
        wait_for_http(
            url + "/", args.boot_timeout, lambda: container_exit(state["portal"])
        )
        log = f"docker logs {state['portal']}"
    else:
        if "tethys" not in state:
            raise CheckError(f"{check_dir.name} failed before Tethys was installed.")
        stop_server(check_dir, state)
        for container in containers:
            docker("start", container, check=True)
        if containers:
            time.sleep(5)
        url, log_file = serve_env(check_dir, state, environ_for(check_dir, state))
        log = str(log_file)
    return {
        "check": check_dir.name,
        "ok": True,
        "url": url,
        "username": ADMIN_USER,
        "password": ADMIN_PASSWORD,
        "log": log,
        "stop_with": f"post_release_check.py stop --workdir {args.workdir} --name {check_dir.name}",
    }


def stop_check(check_dir):
    state = read_state(check_dir)
    stopped = {"check": check_dir.name, "server": stop_server(check_dir, state)}
    stopped["containers_stopped"] = [
        container
        for container in own_containers(check_dir, state)
        if docker("stop", container).returncode == 0
    ]
    return stopped


def remove_check(check_dir):
    state = read_state(check_dir)
    result = {"check": check_dir.name, "server": stop_server(check_dir, state)}
    removed, remaining, skipped = remove_docker_objects(check_dir, state)
    result["docker_removed"] = removed
    if skipped:
        # Not removed: nothing proves they are this check's. Named so that a
        # moved work directory doesn't leave containers behind unnoticed.
        result["docker_skipped"] = skipped
    if remaining:
        # The state file is the only record of these, so it has to stay.
        result["ok"] = False
        result["kept_because"] = (
            f"{', '.join(remaining)} couldn't be removed or confirmed gone (is "
            "Docker running?). The directory is kept; run clean again."
        )
        return result
    shutil.rmtree(check_dir)
    result["ok"] = True
    result["directory_removed"] = str(check_dir)
    return result


def stop(args):
    dirs = check_dirs(workdir_path(args.workdir), args.name)
    return {"ok": True, "stopped": [stop_check(check_dir) for check_dir in dirs]}


def clean(args):
    dirs = check_dirs(workdir_path(args.workdir), args.name)
    removed = [remove_check(check_dir) for check_dir in dirs]
    return {"ok": all(item["ok"] for item in removed), "removed": removed}


def status(args):
    checks = []
    for check_dir in check_dirs(workdir_path(args.workdir)):
        state = read_state(check_dir)
        report_file = check_dir / "report.json"
        report = json.loads(report_file.read_text()) if report_file.is_file() else {}
        running = server_alive(check_dir, state)
        if state.get("kind") == "docker" and state.get("portal"):
            running = (
                docker_owner(check_dir, state["portal"]) == "ours"
                and container_exit(state["portal"]) is None
            )
        checks.append(
            {
                "check": check_dir.name,
                "ok": report.get("ok"),
                "error": report.get("error"),
                "failed_checks": [
                    item["check"] for item in report.get("checks", []) if not item["ok"]
                ],
                "warnings": report.get("warnings", []),
                "serving": f"http://127.0.0.1:{state.get('port')}" if running else None,
            }
        )
    return {
        "ok": all(item["ok"] for item in checks) if checks else None,
        "checks": checks,
    }


def add_common(parser, flag="--version", version_help="published version, e.g. 4.7.0"):
    parser.add_argument(flag, dest="version", help=version_help)
    parser.add_argument(
        "--ref",
        help="release candidate commit, branch or tag, instead of a published "
        "version (with --source git, or with docker --image-tag)",
    )
    parser.add_argument("--workdir", required=True, help="scratch directory")
    parser.add_argument("--name", help="check name (default: from the options)")
    parser.add_argument("--python", help="Python X.Y (default: newest in CI)")
    parser.add_argument("--django", help="Django X.Y (default: newest in CI)")
    parser.add_argument(
        "--replace", action="store_true", help="delete an earlier check of this name"
    )


def add_env_options(parser):
    parser.add_argument("--conda", help="path to conda, mamba or micromamba")
    parser.add_argument(
        "--also-install",
        action="append",
        default=[],
        metavar="PACKAGE",
        help="extra package to install with Tethys, to get past a known failure "
        "(repeatable; the report warns that a new user doesn't get it)",
    )
    parser.add_argument(
        "--tutorials",
        metavar="X.Y",
        help="install the default no-service tutorial solutions at their X.Y tags",
    )
    parser.add_argument(
        "--app",
        action="append",
        default=[],
        metavar="OWNER/REPO@TAG",
        help="another tutorial solution to install (repeatable)",
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)

    fr = sub.add_parser("fresh", help="install a package and check a new portal")
    fr.add_argument(
        "--source", required=True, choices=["pypi", "conda-forge", "micro", "git"]
    )
    add_common(fr)
    add_env_options(fr)

    dk = sub.add_parser("docker", help="run the tethys-core image and check it")
    add_common(dk)
    dk.add_argument("--image", default="tethysplatform/tethys-core")
    dk.add_argument("--image-tag", help="default: <version>-py<python>-dj<django>")
    dk.add_argument("--platform", default="linux/amd64", help="image platform")
    dk.add_argument("--postgres-image", default="postgres")
    dk.add_argument("--boot-timeout", type=int, default=1800)

    up = sub.add_parser("upgrade", help="upgrade a portal from the previous version")
    up.add_argument("--from", dest="previous", required=True, help="e.g. 4.6.1")
    add_common(up, "--to", "version to upgrade to, e.g. 4.7.0")
    add_env_options(up)
    up.add_argument("--source", default="pypi", choices=["pypi", "conda-forge", "git"])
    up.add_argument("--db", default="sqlite", choices=["sqlite", "postgres"])
    up.add_argument("--postgres-image", default="postgres")
    up.add_argument(
        "--also-install-before",
        action="append",
        default=[],
        metavar="PACKAGE",
        help="extra package to install with the previous version only (repeatable)",
    )
    up.add_argument(
        "--before-migrate",
        action="append",
        default=[],
        metavar="'TETHYS ARGS'",
        help="extra tethys command from the upgrade notes, run before migrating",
    )

    sm = sub.add_parser("smoke", help="page checks against a running portal")
    sm.add_argument("--url", required=True)
    sm.add_argument("--username", default=ADMIN_USER)
    sm.add_argument("--password", default=ADMIN_PASSWORD)

    sv = sub.add_parser("serve", help="start a finished check's portal again")
    sv.add_argument("--workdir", required=True)
    sv.add_argument("--name", required=True)
    sv.add_argument("--boot-timeout", type=int, default=1800)

    for name, help_text in (
        ("stop", "stop servers and containers of checks"),
        ("clean", "stop and delete checks"),
        ("status", "summarise the checks in a work directory"),
    ):
        cmd = sub.add_parser(name, help=help_text)
        cmd.add_argument("--workdir", required=True)
        if name != "status":
            cmd.add_argument("--name", help="one check (default: all)")

    args = parser.parse_args(argv)
    commands = {
        "fresh": fresh,
        "docker": docker_check,
        "upgrade": upgrade,
        "smoke": smoke_command,
        "serve": serve,
        "stop": stop,
        "clean": clean,
        "status": status,
    }
    try:
        output = commands[args.command](args)
    except (CheckError, StepFailed) as error:
        print(json.dumps({"ok": False, "error": str(error)}, indent=2))
        return 2
    except (OSError, KeyError, AttributeError, ValueError) as error:
        # Not a verdict on the release: the script itself couldn't go on.
        problem = f"{type(error).__name__}: {error}"
        print(json.dumps({"ok": False, "error": problem}, indent=2))
        return 2
    print(json.dumps(output, indent=2))
    return 0 if output.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
