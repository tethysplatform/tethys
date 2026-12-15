# Install and upgrade checks

Read this for the candidate checks in phase 1 and before publishing in phase 6, and for the post-release checks in phase 9.

CI tests the source tree in one full conda environment. It never installs a package the way a user does, so a package can be broken while every job is green. The 4.7.0 release showed how far that goes: with CI passing, the PyPI package, the `micro-tethys-platform` package and every Docker image failed to start a portal, each for a different reason, and only the conda-forge package worked. These checks install Tethys from each place users get it, build a portal, and look at it.

Run them twice: on the **release candidate** before the tag exists, when a problem costs one more PR, and on the **published packages** afterwards, when it costs a patch release.

## The two scripts

`scripts/release_info.py packaging-check <ref>` is static and takes a second. It compares the lists that are kept by hand:

- every dependency in `pyproject.toml` must be in `environment.yml` and `micro_environment.yml` (the conda packages are built from those files);
- every `tethys_*` package in the repository must have a `COPY` line in the `Dockerfile`.

`scripts/post_release_check.py` does the real installs. Unlike `release_info.py` it changes things, but only in a work directory you name, in processes it starts, and in Docker containers and a network whose names start with `tethys-prc-` and which it labels with the check's directory (it only stops or removes objects carrying that label). It refuses a work directory inside a git repository, because the environments are large. Use one scratch directory per release, e.g. `<scratch>/checks-<version>`.

```bash
C=.claude/skills/release-tethys/scripts/post_release_check.py
python3 $C fresh   --source {pypi,conda-forge,micro} --version X.Y.Z --workdir <dir> [--tutorials X.Y]
python3 $C fresh   --source git --ref <sha> --workdir <dir> [--tutorials X.Y]     # release candidate
python3 $C docker  --version X.Y.Z --workdir <dir>
python3 $C docker  --image-tag dev-py<py>-dj<dj> --ref <sha> --workdir <dir>      # release candidate
python3 $C upgrade --from <prev> --to X.Y.Z --workdir <dir> [--source conda-forge] [--db postgres] [--tutorials <prev X.Y>]
python3 $C upgrade --from <prev> --source git --ref <sha> --workdir <dir>         # release candidate
python3 $C serve  --workdir <dir> --name <check>
python3 $C stop | clean --workdir <dir> [--name <check>]
python3 $C status --workdir <dir>
```

Run it from the repository root: Python and Django default to the newest versions in the tag's (or commit's) CI matrix. Each check prints a JSON report and saves it as `report.json` beside its logs. Exit status 0 means every step and check passed, 1 means something failed, 2 means it couldn't start.

What a `fresh` check does, in order: create a new environment and install Tethys; `tethys version`; `pip check`; `tethys gen portal_config`; `tethys db configure`; install tutorial solutions with `tethys install -d`; confirm the database is fully migrated and Tethys's models match its migrations; `tethys start`; then log in as the portal admin and load the home page, a static file, the apps library, each app's page and the admin site; and finally scan the server log for errors.

The `docker` check starts a PostgreSQL container and the `tethys-core` image the way `docker/docker-compose.yml` does, waits for the portal, and runs the same page checks. The image is built for `linux/amd64`; on other hosts Docker emulates it, which is slow but works.

The `upgrade` check builds a portal with the previous release and tutorial apps, then does what `docs/installation/update.rst` tells users to do (install the new version, `tethys db migrate`) and checks that the same admin can log in, the same apps load, and no migration is left unapplied. `migrations_applied_by_upgrade` should hold the `tethys_*` migrations that `release_info.py changes` listed as `migrations_added`, and What's New should mention them.

Tools: the PyPI and git checks use `uv` if it's installed, else conda, else `python3 -m venv` when its version matches. The conda-forge and micro checks need conda, mamba or micromamba on the PATH (or `--conda <path>`). The `docker` check and `--db postgres` need a running Docker.

## Candidate checks (before the tag)

Run these on the commit that will be released: `<up>/main` during preflight, and again on the SHA recorded in phase 3 (major/minor) or phase 4 (patch) if anything merged since.

1. `release_info.py packaging-check <sha>`.
2. `post_release_check.py fresh --source git --ref <sha> --tutorials <X.Y>`. This is a plain `pip install` of the commit from GitHub, so the commit must be pushed. It's the install with nothing optional, which is where a new unconditional import of an optional package shows up. Use the previous line's tutorial tags if the new ones don't exist yet.
3. `post_release_check.py upgrade --from <previous_tag> --source git --ref <sha> --tutorials <prev X.Y>`.
4. The Docker image CI built from that commit: `post_release_check.py docker --image-tag dev-py<py>-dj<dj> --ref <sha>`. CI pushes `dev-*` images for every push to `main`, so wait for the commit's `tethys.yml` run. They're built only for the Python and Django combinations in the `docker-build` job's matrix in `.github/workflows/tethys.yml`, which is narrower than the test matrix (no Python 3.13 at the time of writing), so read the tag from there. (For a published version the default tag comes from the test matrix, which matches the release workflow's; pass `--image-tag` if they ever differ.) Remember that a tag that doesn't exist fails at `docker pull` and says nothing about the release. The check confirms the image reports the version a build of that commit has. Release branches don't get `dev-*` images; for a patch, say that the Docker image is unchecked until after publishing.

A failure here is a release blocker, like a red CI run. Report it with the evidence and what it would take to fix; the fix goes in through a normal PR before the tag.

## Post-release checks (phase 9)

Run them once phase 8 says a channel serves the version; the conda-forge check has to wait for the feedstock build.

| Check | Command |
| --- | --- |
| PyPI | `fresh --source pypi --version X.Y.Z --tutorials X.Y` |
| conda-forge | `fresh --source conda-forge --version X.Y.Z --tutorials X.Y` |
| `micro-tethys-platform` | `fresh --source micro --version X.Y.Z --tutorials X.Y` |
| Docker image | `docker --version X.Y.Z` |
| Upgrade, SQLite | `upgrade --from <prev> --to X.Y.Z --source conda-forge --tutorials <prev X.Y>` |
| Upgrade, PostgreSQL | the same with `--db postgres` (needs Docker) |
| Upgrade with pip | `upgrade --from <prev> --to X.Y.Z --tutorials <prev X.Y>`, and `--db postgres` |

The checks are independent, so the pip ones can run while a conda or Docker one is in the background. Together they take roughly 10 to 20 minutes and several gigabytes; `clean` gives the space back.

For a patch, `<prev>` is the previous patch of the same line. Add an upgrade from the last release of the previous line when the patch touches migrations.

If the release's Upgrade Notes give a command to run before migrating, pass it with `--before-migrate '<tethys args>'` so the test follows the notes exactly.

## Reading a report

- `steps` are the commands that ran, each with its log file. A failed step ends the check, and `error` says which.
- `checks` are the things verified. Any failed check fails the report.
- `warnings` never fail the report but have to be read. A requirement of Tethys itself that `pip check` finds unmet is a failed check ("Tethys's own requirements are met"); a disagreement between two other packages lands here.
- `ignored_environment` lists variables the script dropped so the user's shell couldn't leak into the fresh environment.

Show the user a table of the checks with pass or fail, then each failure with its log excerpt. Don't summarise a failure as "the check failed"; quote the error.

## When a check fails

Read the log named in the report before deciding anything. Then work out which of these it is, because each one has a different owner:

| What failed | Usually means | What to do |
| --- | --- | --- |
| A Tethys command (`db configure`, `start`) with `ModuleNotFoundError` | Tethys imports an optional package unconditionally, or a dependency is missing from one environment file | Tethys bug: fix on `main`, then release a patch |
| The Docker portal never answers, container `unhealthy` | The image lacks something the code needs | Tethys bug in the `Dockerfile` or Salt states |
| `tethys install` of a tutorial solution | The solution repository is broken at that tag (invalid `pyproject.toml`, a `setup.py` that imports Tethys) | Fix the solution branch in its repository; the tag is recreated afterwards |
| An app page returns 500 | The app needs data or a service the check doesn't provide, or Tethys broke an API the app uses | Read the traceback in `logs/server.log` to tell which |
| The **previous** version fails in an upgrade check | It no longer installs or runs from today's packages | Not this release's fault; see below |
| The same step fails for every source | Suspect the check or the machine first | Rerun one check with `--replace` and read its first failing log |

`tethys install` prints `ERROR: Application installation failed` and still exits 0, so the script reads its output instead of trusting the exit code.

**Finding everything, not just the first failure.** A failed step hides whatever comes after it. Once the cause is known, rerun under another `--name` with `--also-install <package>` (repeatable) to supply what's missing and see whether the rest works. The report warns that such a run doesn't prove the package works on its own, so keep both runs: the plain one is the verdict, the other one is the list of what else is wrong.

**When the previous version won't install.** Dependencies aren't pinned, so an old release can break as its dependencies move on (4.6.1 fails with `social-auth-core` 6 and newer, and from PyPI it also needs `condorpy`). An existing portal has the older packages, so give the upgrade test the same with `--also-install-before` (repeatable; applies to the previous version only): `--also-install-before 'social-auth-core<6'`. Tell the user: a previous release that can't be installed fresh is worth knowing about even though it doesn't block this one.

**Then fix forward.** A published package that fails for users can't be repaired in place (see "When a release job fails" in `post-release.md`). Report every finding to the user with its evidence, and recommend a patch release when a channel is broken. Hold the announcement (phase 10) or have it name the problem; that's the user's call.

## Tutorial solutions

`--tutorials X.Y` installs the default set at their `<prefix>-X.Y` tags (`DEFAULT_TUTORIALS` in the script). These run with nothing but Tethys:

| Repository | Tag prefix | Why this one |
| --- | --- | --- |
| `tethysapp-dam_inventory` | `intermediate` | The last solution before the app needs a persistent store |
| `tethysapp-bokeh_tutorial` | `solution` | No services |
| `tethysapp-map_layout_tutorial` | `configure-map-layout-solution` | The last solution before sample data has to be downloaded |

Add others with `--app owner/repo@tag` (repeatable), in particular the solution of any tutorial this release added or changed. The report lists the service settings each app declares (`service_settings`). An app that declares any is installed but its pages aren't checked, because Tethys keeps it out of the apps library until the services are assigned. What the other solutions need:

| Repository | Needs |
| --- | --- |
| `tethysapp-dam_inventory` `advanced` and later | A PostGIS persistent store |
| `tethysapp-postgis_app` | A PostGIS persistent store |
| `tethysapp-geoserver_app` | GeoServer |
| `tethysapp-thredds_tutorial` (after `new-app-project`) | A THREDDS server |
| `tethysapp-dask_tutorial` | A Dask scheduler |
| `tethysapp-earth_engine` (after `new-app-project`) | Google Earth Engine credentials |
| `tethysapp-secure_map_tutorial` | A secure map service and a `SALT_KEY` |
| `tethysapp-map_layout_tutorial` `data-prep` and later | The tutorial's sample data in the app workspace |

`release_info.py tutorial-tags` lists every tag. A solution that won't install is a bug in its repository: report it with the error, and after the user fixes the solution branch, recreate that one tag (see "Tutorial solution tags" in `post-release.md`).

## Checks by hand

The scripted checks show that the portal starts and its pages load. They don't show that a feature works. After the scripted checks pass, ask the user whether to keep a portal running for their own look. If they say yes:

1. `post_release_check.py serve --workdir <dir> --name <check>` starts that check's portal again and prints its URL and the admin login (`admin` / `pass`). Pick the check that matches how most users install (conda-forge), or the upgraded portal when the release changed existing behaviour.
2. Give the user a short checklist built from this release, not a generic one:
   - one item for each feature section of What's New, saying where to click and what they should see (for 4.7: "Admin > Tethys Services > Secure Map Services: add a service with an API key and save it"; "Admin > Portal Basemaps: add an external tile service and open a map in an app");
   - one item for each Upgrade Notes entry that changes what users see (for 4.7: "the login page has no 'Forgot your password?' link");
   - the tutorial apps: open each and use its main control once.
3. Record each item as passed, failed or skipped as the user reports it. A failure is handled like any other: reproduce it, read `logs/server.log`, and work out whose bug it is.
4. `post_release_check.py stop --workdir <dir> --name <check>` when they're done. It only stops the server that check started.

## Cleaning up

`post_release_check.py status --workdir <dir>` shows every check, its result, and anything still serving. `clean --workdir <dir>` stops the servers, removes the containers and network the checks created, and deletes their directories; it only touches directories it made. If Docker isn't running it can't remove a check's containers, so it keeps that check's directory and reports `ok: false`: start Docker and run `clean` again. Containers are tied to the check's directory by a label, so don't move or rename the work directory before cleaning; `clean` lists any container it left alone for that reason under `docker_skipped`. Keep the reports until the release summary is written: copy the `report.json` files out first if the user wants them. Pulled Docker images stay in Docker's cache (`docker image rm tethysplatform/tethys-core:<tag>` frees them).

## What these checks don't cover

- Production deployment (the Salt states beyond the image's own start-up, NGINX and Daphne under supervisor outside Docker, `collectstatic`).
- Services: GeoServer, THREDDS, Dask, HTCondor, PostGIS persistent stores, single sign-on.
- Other platforms: the checks run on the release manager's machine. A Windows-only or Linux-only failure needs a run there.
- The user's conda configuration: channels are overridden and `create_default_packages` is ignored, but `pinned_packages` in `.condarc` still apply to the conda checks.
- Windows: the script tracks the server with `ps` and process groups.
- Every Python and Django combination: one of each by default. Pass `--python` and `--django`, or `--image-tag`, with a different `--name` to check another.
