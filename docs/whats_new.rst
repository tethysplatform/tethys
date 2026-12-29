.. _whats_new:

**********
What's New
**********

**Last Updated:** December 2026

Refer to this article for information about each new release of Tethys Platform.

Release |version|
=================

Upgrade Notes
-------------

Existing portals need the following steps when upgrading to this release:

* **Python 3.11 or later is required.** Python 3.10 is no longer supported (see :ref:`whats_new_python_310_dropped`).
* **Apply database migrations.** This release adds tables for Secure Map Services and Portal Basemaps. Run ``tethys db migrate`` (step 4 of :ref:`update_tethys`) before serving with the new code.
* **Set a** ``SALT_KEY`` **before using Secure Map Services.** API keys for Secure Map Services are encrypted before they're stored, and Tethys won't save them unless ``SALT_KEY`` is set in :file:`portal_config.yml`. Portals created with an earlier ``tethys gen portal_config`` don't have one. Generate one with ``tethys settings --generate-salt-key``.
* **Password reset is now off by default.** The "Forgot your password?" link and the password reset pages are only available when ``ENABLE_PASSWORD_RESET`` is ``True`` and email is configured. Portals that use email password reset must turn it back on with ``tethys settings --set TETHYS_PORTAL_CONFIG.ENABLE_PASSWORD_RESET True`` (see :ref:`setup_email_capabilities`).
* **4.7.1:** ``tethys install`` **now exits with an error when the app fails to install.** It used to exit with status 0, so CI jobs, Docker builds and scripts carried on after a failed install. They now stop at that step.
* **4.7.1: Single sign-on on a pip or** ``micro-tethys-platform`` **install needs** ``social-auth-app-django``. If ``AUTHENTICATION_BACKENDS`` lists a social auth backend and the package isn't installed, the portal now stops at start-up with an error that says how to install it (see :ref:`single_sign_on_config`).

Secure Map Services
-------------------

* Apps can now display map and image services that require authentication without exposing credentials to the browser. Services can authenticate with an API key, which is stored encrypted, or with OAuth2 through the user's linked social account.
* Requests can optionally be proxied through the Tethys Portal, so credentials never reach the client. Apps can retrieve a secure service as a map layer, as an endpoint, or as a server-side response, and can update its parameters from app code.
* Portal administrators register a service once in the admin pages, and apps use it through the new ``SecureMapServiceSetting`` app setting.

See: :ref:`secure_map_services_api` and :ref:`secure_map_services_tutorial`

Portal Basemaps
---------------

* Portal administrators can now manage basemaps for the whole portal and choose which ones each app gets. The chosen basemaps appear automatically in that app's ``MapView`` and ``MapLayout`` maps, without any change to the app's code.
* There are three kinds of basemaps: external tile services (including services backed by a Secure Map Service), uploaded georeferenced images served as tiles, and offline captures of an area over a range of zoom levels, which can be shown without access to the original service.
* Basemap image uploads need the optional ``rasterio`` and ``large_image_source_rasterio`` packages: ``pip install tethys-platform[tethys_basemaps]``.

See: :ref:`admin_pages_basemaps`

Tethys Run (Express Mode)
-------------------------

* The new ``tethys run`` command runs a single-file component app with zero configuration — no portal configuration, no database setup, no ``pip install``, and no login required.
* Inspired by tools like Shiny and Streamlit, it lowers the barrier to entry for building Tethys apps: write one Python file and run it with one command.
* Apps developed this way run on the standard portal machinery and can be installed in a full Tethys Portal without modification.

See: :ref:`tethys_run_cmd`

Next.js App Template (Experimental)
-----------------------------------

* ``tethys scaffold -t nextjs <name>`` creates a Tethys app with a Next.js frontend. This template is experimental and may change in future releases.
* The frontend is built as a static export and served by the app itself, so production needs no Node server. In development, ``npm run dev`` gives hot reload and forwards everything else to Tethys.

See: :ref:`tethys_scaffold_cmd` and `PR 1324 <https://github.com/tethysplatform/tethys/pull/1324>`_

Fully Self-Hosted JavaScript Dependencies
-----------------------------------------

* When ``STATICFILES_USE_NPM`` is ``True``, the portal and its layouts no longer request anything from a CDN, so Tethys can run on networks with no internet access.
* The new ``{% dependency_script %}`` and ``{% dependency_link %}`` template tags load a dependency from the app's local ``node_modules`` when ``STATICFILES_USE_NPM`` is ``True`` and from the CDN otherwise, so app templates no longer need to check the setting themselves.

See: :ref:`self_hosted_deps_config` and :ref:`templating_dependency_tags`

Password Reset Controls
-----------------------

* The "Forgot your password?" link is now hidden, and the password reset pages redirect to the login page, when no email service is configured to send the reset link.
* The new ``ENABLE_PASSWORD_RESET`` portal setting turns email password reset on or off. It defaults to ``False`` (see `Upgrade Notes`_).

See: :ref:`setup_email_capabilities` and :ref:`tethys_portal_config_settings`

.. _whats_new_python_310_dropped:

Python 3.10 Support Dropped
---------------------------

* Tethys Platform now requires Python 3.11 or later. Python 3.10 reached end of life in October 2026.
* Upgrade your environment's Python before installing this release.

See: `PR 1309 <https://github.com/tethysplatform/tethys/pull/1309>`_

Deprecations and Compatibility
------------------------------

* The ``show_link`` argument of the ``PlotlyView`` gizmo is deprecated. It no longer has any effect and raises a ``DeprecationWarning`` when used: `PR 1303 <https://github.com/tethysplatform/tethys/pull/1303>`_
* Social login now works with both social-auth-core 5 and 6: `PR 1306 <https://github.com/tethysplatform/tethys/pull/1306>`_

Bug Fixes
---------

* The 4.7.0 PyPI, ``micro-tethys-platform`` and Docker packages can start a portal again: ``social-auth-app-django`` is optional again as documented, ``micro-tethys-platform`` installs its missing dependencies, and the Docker image includes the ``tethys_basemaps`` and ``tethys_tenants`` packages and reports the correct version: `PR 1334 <https://github.com/tethysplatform/tethys/pull/1334>`_
* ``tethys install`` now exits with a non-zero status when installing the app fails, so scripts and Docker builds stop at a failed install instead of carrying on: `PR 1334 <https://github.com/tethysplatform/tethys/pull/1334>`_
* Node statuses of finished condor workflows are served from the database instead of expiring: `PR 1298 <https://github.com/tethysplatform/tethys/pull/1298>`_
* Component app fixes for very large event data and for maps with no layers: `PR 1320 <https://github.com/tethysplatform/tethys/pull/1320>`_
* ``SALT_KEY`` warning is no longer shown before :file:`portal_config.yml` is created: `PR 1316 <https://github.com/tethysplatform/tethys/pull/1316>`_
* ``tethys quickstart`` no longer fails when ``condorpy`` isn't installed: `PR 1308 <https://github.com/tethysplatform/tethys/pull/1308>`_
* MapLayout spacing fixes for the zoom controls and for titles with a subtitle: `PR 1299 <https://github.com/tethysplatform/tethys/pull/1299>`_
* ``tethys db configure`` UTF8 encoding fix on Windows: `PR 1280 <https://github.com/tethysplatform/tethys/pull/1280>`_

Documentation and CI
--------------------

* Added a guide to container orchestration deployment options (Kubernetes and AWS ECS): `PR 1312 <https://github.com/tethysplatform/tethys/pull/1312>`_
* Added a recipe for running the development server over HTTPS: `PR 1277 <https://github.com/tethysplatform/tethys/pull/1277>`_

Prior Release Notes
===================

.. toctree::
   :maxdepth: 2

   whats_new/prior_releases
