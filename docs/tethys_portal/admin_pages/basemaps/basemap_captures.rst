.. _admin_pages_basemaps_basemap_captures:

****************
Basemap Captures
****************

A basemap capture is a saved copy of the tiles in one area of a basemap, over a range of
zoom levels. The area is either everything visible on the map when the capture is made, or
a box drawn on the map. Captures are stored on the portal and the portal serves their
tiles itself, so a capture keeps working when the original tile service is slow, changes,
or can't be reached, including when the Tethys Portal runs in offline mode. See
`Offline Mode <https://www.tethysplatform.org/tethysportal-offline/>`_ for more on running
a Tethys Portal offline.

Captures are managed under ``TETHYS BASEMAPS`` > ``Basemap captures``.

Captures can be made in two places:

* From the admin pages (see `Capturing from the Admin Pages`_).
* From a map in an app (see `Capturing from an App`_).


Who Can Capture
===============
Staff users, and users with the ``tethys_basemaps | basemap capture | Can add basemap capture``
permission, can make captures. The permission can be given to users or groups under
``AUTHENTICATION AND AUTHORIZATION``.

Users who aren't staff can only add captures to apps they can access. By default that is every enabled app.
To limit it, make sure ``TETHYS_PORTAL_CONFIG.ENABLE_OPEN_PORTAL`` is ``False``, since open portals override
restricted app access. Then turn on restricted app access with this command and restart Tethys:

.. code-block:: bash

   tethys settings --set TETHYS_PORTAL_CONFIG.ENABLE_RESTRICTED_APP_ACCESS True

.. caution::

   This applies to the whole portal, not just captures. Everyone except superusers loses access to every
   app until they are given permission to access it (see :ref:`assign_app_access_permissions`). To restrict only some apps, instead of setting
   the value of ``TETHYS_PORTAL_CONFIG.ENABLE_RESTRICTED_APP_ACCESS`` to true, set it to a list of app packages instead, such as ``"['my_app']"``.

Downloading in the Browser or on the Server
===========================================
A capture's tiles are downloaded in one of two ways:

* **In the browser** - The user's browser downloads the tiles, then uploads them to the portal.
  The page must stay open until the capture finishes. This works with any basemap the map can
  show, but only if its tile server allows downloads from other sites. Browser captures cannot be restarted.
* **On the server** - A Dask scheduler downloads the tiles, so the page can be closed
  while the capture runs. At least one Dask scheduler must be set up under ``TETHYS COMPUTE`` > ``Dask Schedulers`` (see :ref:`dask-schedulers-label`).
  Server downloads can be cancelled, restarted, and resumed (see `Restarting a Server Download`_), and the request rate can be limited (see `Request Rate`_).
  If the Dask workers can't reach the portal at the address in the browser, set ``BASEMAP_WORKER_SERVER_URL`` (see :ref:`admin_pages_basemaps_settings`).

Server downloads support portal basemaps of type ``XYZ``, ``WMS``, ``ESRI``, ``CartoDB``, and
``Azure``, and Secure Map Services of type ``ImageWMS`` (see :ref:`secure_map_services_api`).
If a server download is chosen for a basemap that the server cannot download, the capture
is done in the browser instead.

.. note::
    OpenStreetMap basemaps cannot be captured either way, because OpenStreetMap's tile usage
    policy does not allow bulk downloads. Check the terms of use of any other tile service
    before capturing it.

.. _admin_pages_basemaps_capture_credentials:

Credentials for Server Downloads
--------------------------------
Dask workers don't use the session of the user who started a capture. Here is how they get access
to the tile service depends on the basemap:

* **Portal basemaps** - Any key in the basemap's settings, such as an Azure subscription
  key, is included in the tile URLs the workers are given.
* **Secure Map Services** - The portal gives the capture a temporary token that works only
  for that capture. The workers use it to get the service's tile URLs and credentials from
  the portal when the capture starts, and again if the service refuses a request, for
  example because an OAuth2 token expired.
* **Secure Map Services that use the proxy** - The workers never get the service's
  credentials. They send the token with each tile request to the portal, and the portal
  adds the credentials before passing the request on (see `Captures Through the Proxy`_).

The token stops working when the capture finishes, fails, or is cancelled, when the user
who started it can no longer make captures, or after ``BASEMAP_CAPTURE_CREDENTIAL_MAX_AGE``
seconds (about 7 days by default), whichever comes first. A leaked token, for example in a
worker's logs, can only be used for that one capture, and only until then. Credentials the
workers already got from the portal keep working until the service expires them.

A proxied capture still running when its token expires fails at its next tile. Like any
failed server download, it can be resumed if it saved any tiles (see
`Restarting a Server Download`_).

Capturing from an App
=====================
The capture button appears on a map only if the app developer turned on captures for
it, with ``basemap_capture=True`` on the :ref:`map-view` gizmo or the :ref:`map_layout`, and
only for users who have permission to capture. See :ref:`permissions_api`.

.. figure:: ../../../images/basemaps/basemap_capture_in_app_button.png
    :width: 1000px
    :align: center

1. Choose the basemap to capture in the map's basemap switcher.

2. Click the ``Save this basemap`` button on the map.

3. Enter a ``Name`` for the capture.

4. Choose the area. The visible map area is used unless you click ``Draw area`` and drag a
   box on the map. ``Use visible area`` switches back.

5. Set the ``Min zoom`` and ``Max zoom``. Each extra zoom level has about four times as many
   tiles as the one before it, so a high max zoom over a large area can take a long time.

6. To download on the server, check ``Download on server``, then choose a
   ``Dask Scheduler`` and, optionally, a ``Max requests per second``.

7. Click ``Save``. A capture made from an app is added to that app's basemaps automatically. Reload the page to
   see it in the basemap switcher.

.. figure:: ../../../images/basemaps/basemap_capture_in_app_modal.png
    :width: 1000px
    :align: center

Capturing from the Admin Pages
==============================
1. Click ``Add Basemap Capture``. The map shows every portal basemap and Secure Map Service.

2. Choose the basemap to capture in the map's basemap switcher.

3. Choose the area. The visible map area is used unless you draw a box with the box tool. Draw only one box; remove extras with the delete tool.

   .. figure:: ../../../images/basemaps/basemap_capture_map_in_admin.png
      :width: 1000px
      :align: center

4. Fill in the fields:
   
   * ``Name`` - The capture's name, shown in the basemap switcher. It must be unique among all portal basemaps.

   * ``Min zoom`` and ``Max zoom`` - The range of zoom levels to capture (up to 24, or the basemap's max zoom level). Min zoom follows the current map zoom level by default.
   
   * ``Dask Scheduler`` - The scheduler that downloads the tiles on the server. Leave it blank to download in the browser.
   
   * ``Max requests per second`` - The request limit for server downloads (see `Request Rate`_).

   .. figure:: ../../../images/basemaps/basemap_capture_fields_in_admin.png
      :width: 1000px
      :align: center

   Below the fields and the map, the page shows how many tiles will be downloaded and about how long it will take.

5. Click ``Save``. A capture made in the admin pages is not added to any app. Select it for apps on their settings pages (see :ref:`adding-portal-basemaps-to-apps-label`).

Request Rate
============
Many tile services limit how fast tiles can be downloaded. For server downloads, use
``Max requests per second`` to stay under the limit; leave it blank for no limit. Captures from
Secure Map Services are limited to 50 requests per second when it is left blank. Captures
from Secure Map Services that use the proxy have a lower limit (see
`Captures Through the Proxy`_).

The highest value that can be entered is set by the ``BASEMAP_CAPTURE_MAX_RATE`` setting
in the ``settings`` section of the :file:`portal_config.yml` file (see
:ref:`tethys_portal_config_settings`). The default is 100. Edit the file manually, or use:

.. code-block:: bash

   tethys settings --set BASEMAP_CAPTURE_MAX_RATE <value>

.. _admin_pages_basemaps_capture_proxy_limits:

Captures Through the Proxy
--------------------------
Some Secure Map Services send their tiles through the portal's proxy, so the service's
credentials stay on the server and never reach the browser. When one of these services is
captured, the portal itself requests every tile from the service and then passes it on.
A server download doesn't take load off the portal here: the Dask workers request each
tile from the portal, and the portal fetches it from the service. The workers send these
requests with a temporary token for the capture, so the service's credentials stay on
the portal (see `Credentials for Server Downloads`_).

Without a limit, a large capture could:

* **Slow down or stop the portal for everyone else.** Every tile request uses part of the
  portal's resources until the service responds. At a high request rate, a capture can use
  all of them, so pages and maps stop loading for other users until it finishes.

* **Get the portal's account throttled or blocked by the service.** All proxied requests
  come from the portal with the same credentials. If a service sees too many requests from
  one account, it can refuse them or suspend the account, and that breaks the service for
  every app that uses it, not just the capture.

For this reason, captures through the proxy are limited to 10 requests per second by
default, and this is also the highest value that can be entered in the UI. Admins can change that
limit with the ``BASEMAP_CAPTURE_PROXY_MAX_RATE`` setting (see
:ref:`admin_pages_basemaps_settings`). Raise it only if the portal has enough resources
to handle the extra load and the service's terms allow faster downloads.

This limit applies to server downloads. A browser capture of one of these services also
sends every tile through the portal, six at a time with no rate limit, so prefer a server
download for large areas.

Staff can check ``Download directly (skip the proxy)`` so the Dask workers download from the
service themselves. The capture then uses the normal limits (see `Request Rate`_), but the
workers get the service's credentials while it runs through the use of a temporary worker
token (see `Credentials for Server Downloads`_).

Captures through the proxy with more than ``BASEMAP_CAPTURE_PROXY_WARN_TILES`` tiles
(10,000 by default) will require confirmation before they start. Server downloads always ask for confirmation;
browser captures ask only on the admin page. At 10 requests per second,
10,000 tiles takes about 17 minutes, and the portal is under constant extra load for that
whole time. To make a large capture, use a smaller area or a lower max zoom, or run it
when few people are using the portal.

Restarting a Server Download
============================
When a server download fails or is cancelled, its page in the admin pages shows a button
for downloading it again with the same area, zoom levels, and request rate. The button's
label depends on whether the download saved any tiles before it stopped:

* ``Resume capture`` - The download failed after saving some tiles. Clicking the button
  keeps those tiles and downloads only the rest, so a download that failed partway, for
  example because the tile service started refusing requests, does not start over. The
  page says how many tiles will be kept.
* ``Restart capture`` - The download was cancelled, or it failed before saving any
  tiles. Clicking the button downloads the capture again from the start.

The button is shown only if the basemap and the Dask scheduler the download used still
exist. If either was deleted, the page shows why the capture can't be restarted instead.
Browser captures never show the button; make a new capture instead.

Capture Status
==============

The following table details each possible status of a basemap capture:

.. list-table::
   :header-rows: 1
   :widths: 15 85

   * - Status
     - Details
   * - **Processing**
     - The tiles are being downloaded or the MBTiles file is being built. The capture's
       page shows the progress, and you can leave the page while a server download runs.
       A browser capture that stops while the portal is building it is marked **Failed**
       after the ``BASEMAP_INLINE_RUN_TIMEOUT`` time limit (see
       :ref:`admin_pages_basemaps_large_images`).
   * - **Ready**
     - The capture can be used. Only ready captures can be selected for apps.
   * - **Failed**
     - The capture could not be made. Its page shows the error message. A failed server
       download can be resumed or restarted (see `Restarting a Server Download`_).
   * - **Cancelled**
     - The capture was stopped before it finished. A server download can be stopped with
       the ``Cancel capture`` button on its page, and the tiles downloaded so far are
       discarded. A cancelled server download can be restarted from the beginning (see
       `Restarting a Server Download`_). To redo a browser capture, make a new capture.