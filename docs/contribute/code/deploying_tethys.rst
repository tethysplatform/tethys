.. _deploying_tethys:

**********************
Deploying New Versions
**********************

**Last Updated:** December 2026

.. tip::

    Claude Code users can run the ``/release-tethys`` skill (in :file:`.claude/skills/release-tethys`) from the repository root. It walks through the process described here for major, minor, and patch releases, drafts the What's New page, tests installing and upgrading the release, drafts the announcement, and stops for confirmation before every step that pushes, publishes, or changes anything on GitHub.

Versioning
==========

The first step to creating a new release of Tethys Platform is to determine what the new version number should be. Tethys Platform uses Semantic Versioning to streamline the version numbers. Semantic Versioning is a versioning scheme that uses a three-part number format: ``MAJOR.MINOR.PATCH``. Each number has a specific meaning:

* ``MAJOR``: Incremented when making incompatible or "breaking" API changes (i.e. existing functionality will not work the same).
* ``MINOR``: Incremented when adding new functionality in a backward-compatible manner (i.e. existing functionality still works the same).
* ``PATCH``: Incremented when adding backward-compatible bug fixes.

This system helps communicate the nature of changes in each release, making it easier for users to understand the impact of updating to a new version. Here are a few additional tips for semantic versioning:

* Whenever a version number is incremented, the release numbers following it should be reset to zero. For example, if the current version is ``1.2.3`` and breaking changes are introduced, the next version should be ``2.0.0``.
* Version numbers are not to be interpreted as decimal numbers and each version number can be incremented beyond 9. For example, ``1.9.9`` -> ``1.10.0``.
* Pre-release versions can be denoted by appending a hyphen and a series of dot-separated identifiers immediately following the patch version. For example, ``1.0.0-alpha.1``, ``1.0.0-beta.1``, ``1.0.0-rc.1``.

Setuptools SCM
--------------

Tethys Platform uses a tool called ``setuptools_scm`` to automatically manage version numbers based on tags in the git repository. This tool reads the version number from the git tags and sets the version number in the package. This means that the version number in the ``pyproject.toml`` file does not need to be manually updated. Instead, the version number should be updated by creating a new git tag (described later in this document).

In addition, ``setuptools_scm`` automatically generates a version number on the main branch for development versions. This version number is based on the next patch version, the number of commits since that tag, the commit hash, and the current workdir state. For example, if the latest tag/last release was ``1.2.3`` and there have been 5 commits since that tag and there are uncommitted changes the version number would be something like this: ``1.2.4.dev5+a1b2c3d4e.d2024.12.30``.

For more information on setuptools SCM, see the `setuptools_scm documentation <https://setuptools-scm.readthedocs.io/en/latest>`_.

Preparing for a Release
=======================

Before creating a new release, there are a few steps that need to be completed to ensure that the release is complete and successful. These steps include the following:

1. Merge Applicable Pull Requests
2. Label All Pull Requests
3. Package New Dependencies on Conda-Forge
4. Update Documentation
5. Update the What's New Page
6. Ensure all Checks are Passing
7. Test Installing the Release Candidate
8. Update Tutorial Solutions

Merge Applicable Pull Requests
------------------------------

Before creating a new release, all applicable Pull Requests should be merged into the ``main`` branch or target release branch. Only code in the ``main`` branch or release branch will be released. This includes Pull Requests that have been approved and are ready to be merged. See :ref:`contribute_development_process` for more information on merging Pull Requests.

Label All Pull Requests
-----------------------

Review all of the merged pull requests that are included in the new release and ensure each one has at least one Label per the best practices outlined in :ref:`Open a Pull Request - Labels <contribute_pull_request_labels>`. These labels are used to group the list of pull request into categories in the automatically generated release notes on GitHub. 

Package New Dependencies on Conda-Forge
---------------------------------------

If new Python dependencies have been added to the project or new versions of existing dependencies are required, they must be packaged on Conda-Forge. The Conda-Forge build will not succeeed if the new dependencies are not available on Conda-Forge. Don't forget to verify that the correct version is available.

To check if a package is available on Conda-Forge, use the ``conda search`` command:

.. code-block:: bash

    conda search -c conda-forge <package-name>

If a required pacakge is not packaged on conda-forge, you will need to add it. This can be done by following the `Contributing packages <https://conda-forge.org/docs/maintainer/adding_pkgs/>`_ guide on the Conda-Forge website.

Update Documentation
--------------------

Before creating a new release, ensure that the documentation is up-to-date with the latest changes. This includes updating the API documentation and tutorials that are affected by the changes in the release. See :ref:`contribute_documentation` for more information on updating the documentation.

.. _contribute_deploy_whats_new:

Update the What's New Page
--------------------------

The `What's New page <https://docs.tethysplatform.org/en/stable/whats_new.html>`_ is a page in the Tethys Platform documentation that lists the changes that have been made in each release. This page is used to communicate the changes to users and developers. The What's New page is located in the ``docs/whats_new.rst`` file. To update the What's New page, follow these steps:

1. Open the ``docs/whats_new.rst`` file in a text editor.
2. Move all the content from the previous release to the top of ``docs/whats_new/prior_releases.rst``, under a heading for the previous ``MAJOR.MINOR`` version (e.g. ``Release 4.6``). Entries for the new release are sometimes written before the previous one ships, so check which release each entry belongs to before moving it.
3. Keep the ``Release |version|`` heading in ``docs/whats_new.rst``. The version number is filled in automatically from the git tag.
4. Add subheadings for each major feature with summary bullets and links to relevant documentation.
5. Update the **Last Updated** date in both files.

Follow these conventions for the content:

* Write for app developers and portal administrators who are upgrading: what changed, why it matters, and anything they need to do.
* Give each feature its own subheading with two or three summary bullets, ending with a ``See:`` line that links to the relevant documentation (``:ref:`` or ``:doc:``) or to the pull request.
* If the release adds database migrations, add a ``.. note::`` telling users to run ``tethys db migrate`` (see :ref:`update_tethys`).
* If support for a Python or Django version is dropped, or an API is removed or deprecated, add a subheading explaining the change and what users should do.
* List bug fixes under a ``Bug Fixes`` subheading and documentation or CI changes under a ``Documentation and CI`` subheading, one bullet per pull request with a link to the pull request.
* For Patch releases, do not move content to ``prior_releases.rst``. Add the fixes to the ``Bug Fixes`` list of the current release on the ``main`` branch. If the patch is for an older line (not the latest ``MAJOR.MINOR``), add them to that line's ``Release MAJOR.MINOR`` section in ``prior_releases.rst`` instead. On the release branch, add the same bullets directly in a separate commit instead of cherry-picking the What's New commit from ``main``, which conflicts once ``main`` contains content for the next release.

Ensure all Checks are Passing
-----------------------------

Before creating a new release, ensure that all GitHub checks are passing on the ``main`` branch. These checks are run on every Pull Request and weekly on Sundays. To review the status of the checks navigate to `Tethys Platform GitHub Actions <https://github.com/tethysplatform/tethys/actions>`_.

The checks that need to be passing before creating a new release include:

* The code has been formatted with Black
* No code style lint is found by Flake8 linter
* Code test coverage is at 100%
* All Tests are passing on all supported configurations
* All Docker image builds succeeed for all supported configurations
* Docker start-up tests pass for all supported configurations
* The Conda package build is successful
* Documentation build is successful

.. note::

    Not all of these are enforced by the GitHub Actions workflow on ``main``. The Coveralls check reports success even when coverage is below 100%, so verify the coverage percentage on `Coveralls <https://coveralls.io/github/tethysplatform/tethys>`_. The documentation is built by Read the Docs, which reports its status on Pull Requests, so check the Read the Docs check on the release preparation Pull Request. Also read the cause of any failed check: a failure caused by an expired secret, such as the Anaconda upload token, will also break the release workflow.

See :ref:`contribute_checks` for more information on the automated GitHub checks.

.. _contribute_deploy_candidate_checks:

Test Installing the Release Candidate
-------------------------------------

The automated checks test the source code in one fully provisioned Conda environment. They do not install Tethys Platform the way a user does, so a release can pass every check and still publish a package that cannot start a portal. Before creating the release, test the commit that will be released:

1. **Compare the lists that are maintained by hand.** Every dependency in :file:`pyproject.toml` must also be listed in :file:`environment.yml` and :file:`micro_environment.yml`, because the Conda packages are built from those files. Every ``tethys_*`` package in the repository must be copied into the image by the :file:`Dockerfile`.
2. **Install the commit with pip into a new environment**, with nothing optional installed, then create a portal and start it:

   .. code-block:: bash

       pip install "tethys-platform @ git+https://github.com/tethysplatform/tethys.git@<commit>"
       tethys gen portal_config
       tethys db configure
       tethys start

   Log in, open the apps library and the admin site, and install one or two of the tutorial solutions.

3. **Upgrade a portal from the previous release.** Install the previous release in a new environment, create a portal and install an app, then install the release candidate over it and follow the steps in :ref:`update_tethys`. The portal should start, and ``tethys db migrate`` should apply the migrations that the What's New page says it will.
4. **Start the development Docker image.** Every push to ``main`` publishes ``tethysplatform/tethys-core:dev-py<python>-dj<django>`` images for the Python and Django versions listed in the ``docker-build`` job of :file:`.github/workflows/tethys.yml`. Start one with a database, as in :file:`docker/docker-compose.yml`, and confirm the portal answers.

Any failure should be fixed with a normal Pull Request before the release is created.

.. tip::

    The scripts that the ``/release-tethys`` skill uses can run these tests on their own. Run them from the repository root, with a scratch directory outside of the repository as the work directory:

    .. code-block:: bash

        python3 .claude/skills/release-tethys/scripts/release_info.py packaging-check <commit>
        python3 .claude/skills/release-tethys/scripts/post_release_check.py fresh --source git --ref <commit> --workdir <scratch dir>
        python3 .claude/skills/release-tethys/scripts/post_release_check.py upgrade --from <previous version> --source git --ref <commit> --workdir <scratch dir>
        python3 .claude/skills/release-tethys/scripts/post_release_check.py docker --image-tag dev-py<python>-dj<django> --ref <commit> --workdir <scratch dir>

Update Tutorial Solutions
-------------------------

Each tutorial in the Tethys Platform documentation is accompanied by a solution repository on GitHub that contains the completed code for each step of the tutorial. Before creating a new release, these repositories need to be updated with the latest solution code. To update the tutorial solutions, follow these steps:

1. Complete the tutorial steps on your local development environment. You may want to use Git to commit the changes for each tutorial step to separate branches, mimicking the solution repository.
2. Clone the tutorial solution repository from GitHub.
3. Checkout each branch in the solution repository, delete the existing code, and copy the new code from your updated local development environment.
4. Commit and push the changes.

Solution Repositories
+++++++++++++++++++++

The tutorial repositories are located in the Tethys Platform GitHub organization:

* Key Concepts: `tethysplatform/tethysapp-dam_inventory <https://github.com/tethysplatform/tethysapp-dam_inventory>`_
* WebSockets Concepts: `tethysplatform/tethysapp-dam_inventory (websocket-solution branch) <https://github.com/tethysplatform/tethysapp-dam_inventory/tree/websocket-solution>`_
* Quota Concepts: `tethysplatform/tethysapp-dam_inventory (quotas-solution branch) <https://github.com/tethysplatform/tethysapp-dam_inventory/tree/quotas-solution>`_
* Map Layout: `tethysplatform/tethysapp-map_layout_tutorial <https://github.com/tethysplatform/tethysapp-map_layout_tutorial>`_
* GeoServer: `tethysplatform/tethysapp-geoserver_app <https://github.com/tethysplatform/tethysapp-geoserver_app>`_
* THREDDS: `tethysplatform/tethysapp-thredds_tutorial <https://github.com/tethysplatform/tethysapp-thredds_tutorial>`_
* Google Earth Engine: `tethysplatform/tethysapp-earth_engine <https://github.com/tethysplatform/tethysapp-earth_engine>`_
* Dask Tutorial: `tethysplatform/tethysapp-dask_tutorial <https://github.com/tethysplatform/tethysapp-dask_tutorial>`_
* Bokeh Integration Concepts: `tethysplatform/bokeh_tutorial <https://github.com/tethysplatform/tethysapp-bokeh_tutorial>`_

Update Tutorial Solution Tags
+++++++++++++++++++++++++++++

For major and minor version release updates, use the ``scripts/update_tutorial_tags.py`` script to update the tags in each tutorial solution repository. The script creates a tag and a GitHub release named for the new version (e.g. ``beginner-4.7``) on each solution branch, as a snapshot of each tutorial's solution code at the time of the release. The tutorials themselves link to the solution branches, so add a new tutorial's repository to the script in the release that first includes that tutorial.

.. important::

    This process will only work if you have write permissions on all of the tutorial repositories. If you do not have write permissions, you will need to ask a Tethys Platform GitHub Organization admin to grant you access.

1. Obtain a GitHub personal access token with the ``read`` and ``write`` scope on all of the tutorial repositories. For more details, see: `GitHub Docs | Managining your personal access tokens <https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens>`_.

    a. Login to GitHub and Navigate to https://github.com/settings/tokens.
    b. Click on **Generate new token** and select **Generate new token (classic)**.
    c. Enter a note for the token (e.g. "Tethys 4.3 Tutorial Solutions Update").
    d. Set an expiration date for the token (e.g. 7 days).
    e. Under **Select scopes**, select the ``repo`` scope.
    f. Click **Generate token**.
    g. Copy the token to a secure location.

2. Install the GitHub Python package:

.. code-block:: bash

    pip install PyGithub

3. Update version in the ``scripts/update_tutorial_tags.py`` script to the new version number:

.. code-block:: python

    # Tethys Version to Tag For
    tethys_version = "4.3"

.. important::

    The version number should only contain the ``MAJOR`` and ``MINOR`` version numbers. The ``PATCH`` version number should be omitted.

4. Run the script and provide the GitHub personal access token when prompted:

.. code-block:: bash

    cd scripts
    python update_tutorial_tags.py

.. note::

    The :file:`scripts` directory is located at the root of the Tethys Platform repository.

Creating a Release
==================

The release process varies slightly depending on the type of release being made: Major or Minor Release vs. Patch Release. In both cases, use the Release functionality in GitHub.

* **Major or Minor Release**: Create the GitHub Release for ``MAJOR.MINOR.0`` with the ``main`` branch as the target, which creates the tag on ``main``. Then create the ``release-<MAJOR.MINOR>`` branch from that tag (see :ref:`contribute_deploy_release_branch`). Never create the release branch before the tag exists.
* **Patch Release**: Merge the fixes into ``main`` first, then cherry-pick them onto the ``release-<MAJOR.MINOR>`` branch (see :ref:`contribute_deploy_patch_release`). Create the GitHub Release with the release branch as the target.

.. _contribute_deploy_github_release:

Create GitHub Release
---------------------

First create a new GitHub Release for the new version. This will create a new tag in the repository and generate a release page with the release notes. To create a new GitHub Release, follow these steps:

1. Navigate to the `Tethys Platform Releases <https://github.com/tethysplatform/tethys/releases>`_ page on GitHub.
2. Click on the **Draft a new release** button.
3. Click on **Choose a tag** and enter for the new version in the **Find or create a new tag** field (e.g. ``4.3.0``). 
4. Select the **Create a new tag: <version> on publish** option.
5. Set the **Target branch**:
    * For Major or Minor releases, set the **Target** to be the ``main`` branch.
    * For Patch releases, set the **Target** to be the ``release-<MAJOR.MINOR>`` branch (e.g. ``release-4.3``; see :ref:`contribute_deploy_release_branch`).
6. Set the **Previous tag** field:
    * For Major or Minor releases, leave it set to ``auto``.
    * For Patch releases, select the previous release in the same line (e.g. ``4.3.0`` for ``4.3.1``).
7. Write the release notes:
    * For Major or Minor releases, press the **Generate release notes** button to generate the release notes.
    * For Patch releases, write the release notes by hand. Generated notes credit cherry-picked commits to the patch Pull Request instead of the original fix Pull Requests. Use the same format as the generated notes, with a ``Bug Fixes`` list linking to the original Pull Requests.
8. Verify that the title of the release is set to the new version number (e.g. ``4.3.0``).
9. Review the release notes and make any necessary adjustments. For Major and Minor releases, compare the changes with the updated What's New page to ensure that all changes are included.
10. Click the **Publish release** button.

.. _contribute_deploy_release_branch:

Create a Release Branch
-----------------------

For Major and Minor releases, a new release branch should be created to manage the release. This branch will be used to manage any bugfixes/patches that are made to the release. Create the release branch *after* the GitHub Release has been published, from the new ``MAJOR.MINOR.0`` tag, so that the branch starts at exactly the released code. To create a new release branch, follow these steps:

1. Navigate to the `Tethys Platform Repository <https://github.com/tethysplatform/tethys>`_.
2. Click on the branch selector, select the **Tags** tab, and select the new release tag (e.g. ``4.3.0``).
3. Click on the branch selector again and enter the new release branch name following the pattern ``release-<MAJOR.MINOR>`` (e.g. ``release-4.3``).
4. Click on the **Create branch release-<MAJOR.MINOR> from '<MAJOR.MINOR.0>'** button.

Alternatively, push the branch from the tag using git, where ``<remote>`` is the name of your remote for ``tethysplatform/tethys``:

.. code-block:: bash

    git fetch <remote> --tags
    git push <remote> 4.3.0^{commit}:refs/heads/release-4.3

.. _contribute_deploy_patch_release:

Prepare a Patch Release
-----------------------

Patch releases are made from the ``release-<MAJOR.MINOR>`` branch so that they contain only the fixes, not new features that have since been merged into ``main``. To prepare the release branch for a patch release:

1. Merge each fix into ``main`` through the normal pull request process, including its ``Bug Fixes`` entry on the What's New page.
2. If the ``release-<MAJOR.MINOR>`` branch does not exist yet, create it from the *newest* tag in the line, after confirming that the tag is on ``main``. Some older lines (e.g. 4.4 through 4.6) were patched by tagging ``main``, so branching from the ``MAJOR.MINOR.0`` tag would drop the fixes from those patches. For example, if ``4.6.1`` is the newest tag in the 4.6 line:

   .. code-block:: bash

       git fetch <remote> --tags
       git merge-base --is-ancestor 4.6.1 <remote>/main && \
           git push <remote> 4.6.1^{commit}:refs/heads/release-4.6

3. Create a new branch from ``release-<MAJOR.MINOR>`` and cherry-pick the fix commits from ``main``, oldest first. Use the ``-x`` option so each commit records its origin, and ``-m 1`` for fixes that were merged with a merge commit. Then add the fixes to the ``Bug Fixes`` list of the release branch's What's New page in a separate commit (see :ref:`contribute_deploy_whats_new`):

   .. code-block:: bash

       git switch -c patch-4.6.2 <remote>/release-4.6
       git cherry-pick -x <commit-sha>

   If a fix does not apply cleanly, check whether the bug exists in this line at all. A fix for code that was added after the line was released belongs in the next Major or Minor release instead.

4. Push the branch and open a Pull Request with ``release-<MAJOR.MINOR>`` as the base branch. Merge it with a merge commit or by rebasing, not by squashing, so the cherry-pick references are kept. Merge it once the checks pass.
5. Create the GitHub Release with the release branch as the target (see :ref:`contribute_deploy_github_release`).

Verify Builds Pass
------------------

When a new release is created, GitHub Actions will automatically run the  builds for the new version. Navigate to `Tethys Platform Actions <https://github.com/tethysplatform/tethys/actions>`_ and monitor the GitHub actions to ensure the Docker and Conda packages are built and uploaded. If any checks fail, investigate the cause and make any necessary fixes. This may result in the creation of a new patch release.

A successful build only shows that a package was built and uploaded. See :ref:`contribute_deploy_verify_release` for testing that the packages install and run.

Updating Release Packages
-------------------------

Publishing the GitHub Release creates the new tag, which triggers the ``.github/workflows/tethys-release.yml`` GitHub Actions workflow. This workflow builds and uploads the Docker images, the Anaconda Cloud packages, and the PyPI packages automatically. The Conda-Forge package is built separately by the Conda-Forge build system. The following sections describe how each of these packages is updated and how to verify them.

.. _contribute_deploy_conda_forge:

Conda Forge
+++++++++++

The Conda-Forge package for Tethys Platform is semi-automatically built by the Conda-Forge build system. Conda-Forge bots monitor the Tethys Platform GitHub repository for new versions and will automatically create a pull request to the `Tethys Platform Conda-Forge Feedstock <https://github.com/conda-forge/tethys-platform-feedstock>`_ when a new version tag is detected. This pull request will need to be reviewed and merged by one of the Feedstock Maintainers. Once the pull request is merged, the Conda-Forge build system will automatically build the new package and upload it to the `conda-forge channel`.

This semi-automated approach can take several days to resolve. If you need the Conda-Forge package to be built and uploaded immediately, you can manually create a new feedstock pull request. To do this, follow these steps:

1. Navigate to the `Tethys Platform Conda-Forge Feedstock <https://github.com/conda-forge/tethys-platform-feedstock>`_ repository.
2. Create a Fork of the repository to your personal GitHub account (the process won't work on the main repository or Organization repositories).
3. Clone the forked repository to your local machine and make a new feature branch.
4. Make the necessary changes to the ``recipe/meta.yaml`` file:

    * Update the ``version`` number to the new version.
    * Update the ``sha256`` hash to match that of the ``Source code (tar.gz)`` release package found on the `GitHub Release page <https://github.com/tethysplatform/tethys/releases>`_ for that version. The ``sha256`` can be computed by downloadig the tar.gz file and running the following command:

    .. code-block:: bash

        sha256sum tethys-<version>.tar.gz

    * Reset the build ``number`` to ``0``.

5. Commit the changes and push the branch to your forked repository.
6. Create a new Pull Request from your forked repository to the main feedstock repository.

.. important::

    The Conda-Forge bot only updates the ``version`` and ``sha256``. Whether the pull request was made by the bot or manually, review the recipe for changes it does not make:

    * Check the minimum Python version if it changed. Conda-Forge provides a global ``python_min`` (in the `conda-forge-pinning <https://github.com/conda-forge/conda-forge-pinning-feedstock>`_ ``conda_build_config.yaml``). If ``requires-python`` in :file:`pyproject.toml` is at or below the global value, the recipe should not set its own ``python_min``; if it is higher, set ``{% set python_min = "3.X.*" %}`` in the recipe.
    * Rerender the feedstock whenever ``python_min`` or another pinned variable changes, by commenting ``@conda-forge-admin, please rerender`` on the pull request. The build reads these values from the committed :file:`.ci_support` files, which are only updated by a rerender.
    * Update the ``run`` requirements if dependencies were added, removed, or re-pinned in this release, including the Django version range. Compare them with :file:`environment.yml`, not just with the release's changes: every dependency in :file:`pyproject.toml` must be listed.

Anaconda Cloud
++++++++++++++

The release workflow also builds the ``tethys-platform`` and ``micro-tethys-platform`` Conda packages and uploads them to the `tethysplatform channel on Anaconda Cloud <https://anaconda.org/tethysplatform/tethys-platform>`_. Pre-release versions are uploaded with the ``dev`` label. These packages are a convenient alternative while the Conda-Forge build is pending (see :ref:`code_ci`).

Docker
++++++

Docker images for Linux are automatically built by the GitHub actions that are triggered when a new release is created. This process will create an image for each combination of supported Python version and Django version. These images are pushed to the `Tethys Platform Docker Hub Organization <https://hub.docker.com/r/tethysplatform>`_ in the `tethysplaform/tethys-core <https://hub.docker.com/r/tethysplatform/tethys-core>`_ repository.

Python Package Index (PyPI)
+++++++++++++++++++++++++++

The `Tethys Platform PyPI package <https://pypi.org/project/tethys-platform/#description>`_ is built and published automatically by the ``pypi-build`` and ``pypi-publish`` jobs of the release workflow. Publishing uses `PyPI Trusted Publishing <https://docs.pypi.org/trusted-publishers/>`_, so no API token or manual upload is needed. After the workflow finishes, verify that the new version is listed on the `PyPI release history page <https://pypi.org/project/tethys-platform/#history>`_.

If the PyPI jobs fail because of a temporary problem (e.g. a PyPI outage), re-run the failed jobs from the workflow run page on GitHub. If a manual upload is unavoidable, it can be done from a checkout of the release tag by someone with maintainer permissions on the PyPI project:

.. code-block:: bash

    git checkout <version>
    pip install build twine
    python -m build
    twine upload dist/*

.. note::

    You will need to have a PyPI account with necessary permissions to upload to the Tethys Platform package. Contact a Tethys Platform admin for more information (see :ref:`contribute_intro_communication`).

.. tip::

    For more information on building and uploading packages to PyPI, see the `Python Packaging User Guide <https://packaging.python.org/en/latest/tutorials/packaging-projects/>`_.

.. _contribute_deploy_verify_release:

Verify the Released Packages
----------------------------

Once the packages are published, confirm that each one works for someone installing it for the first time, and that an existing portal can be upgraded. Use a new environment for every test so that nothing already installed hides a missing dependency.

1. **Install each package** and create a portal with it (``tethys gen portal_config``, ``tethys db configure``, ``tethys start``):

   * ``pip install tethys-platform==<version>`` from PyPI
   * ``conda install -c conda-forge tethys-platform=<version>`` (after the Conda-Forge build finishes)
   * ``conda install -c tethysplatform -c conda-forge micro-tethys-platform=<version>``
   * the ``tethysplatform/tethys-core:<version>-py<python>-dj<django>`` Docker image, started with a database as in :file:`docker/docker-compose.yml`

2. **Check the portal.** Log in as the portal admin and open the home page, the apps library, and the admin site. Confirm that ``tethys version`` reports the new version.
3. **Install tutorial solutions** at their new ``<prefix>-<MAJOR.MINOR>`` tags with ``tethys install -d`` and open each app. The ``intermediate`` solution of the Key Concepts tutorial, the Bokeh tutorial solution, and the ``configure-map-layout-solution`` of the Map Layout tutorial need no other services.
4. **Test the upgrade.** Install the previous release in a new environment, create a portal and install an app, then follow :ref:`update_tethys` to upgrade it to the new version. Do this with the default SQLite database and with PostgreSQL. The portal should start, the same admin should be able to log in, the apps should still load, and ``tethys db migrate`` should leave no unapplied migrations.
5. **Try the new features.** Work through the features and the upgrade notes listed on the What's New page in the running portal.

A package that fails for users cannot be repaired in place. Fix the problem on ``main`` and release a patch (see :ref:`contribute_deploy_patch_release`).

.. tip::

    ``post_release_check.py`` runs steps 1 through 4. For example:

    .. code-block:: bash

        python3 .claude/skills/release-tethys/scripts/post_release_check.py fresh --source conda-forge --version <version> --tutorials <MAJOR.MINOR> --workdir <scratch dir>
        python3 .claude/skills/release-tethys/scripts/post_release_check.py docker --version <version> --workdir <scratch dir>
        python3 .claude/skills/release-tethys/scripts/post_release_check.py upgrade --from <previous version> --to <version> --db postgres --workdir <scratch dir>
        python3 .claude/skills/release-tethys/scripts/post_release_check.py clean --workdir <scratch dir>

    The ``fresh`` command also accepts ``--source pypi`` and ``--source micro``. Each command prints a report and keeps a log of every step in the work directory.

.. _contribute_deploy_announce:

Announce the Release
--------------------

Announce Major and Minor releases in the `Announcements category of the Tethys Platform Discussions <https://github.com/tethysplatform/tethys/discussions/categories/announcements>`_. Post the announcement after the packages have been verified and the stable documentation shows the new version, so that the links in it lead to the new documentation. A good announcement is short and written for app developers and portal administrators:

* a few highlights of the release, each with a link to its documentation;
* the steps required to upgrade an existing portal, with the exact commands, taken from the upgrade notes on the What's New page;
* links to the What's New page, the installation instructions, and the GitHub Release notes;
* where to report problems;
* thanks to the contributors of the release.

GitHub Discussions cannot be saved as drafts. To review an announcement in GitHub's editor before posting it, open the new discussion form with the text already filled in. ``release_info.py announcement-link "<title>" <file>`` (in :file:`.claude/skills/release-tethys/scripts`) builds a link that does this.

Patch releases are usually not announced, unless the patch fixes a problem that an earlier announcement described.
