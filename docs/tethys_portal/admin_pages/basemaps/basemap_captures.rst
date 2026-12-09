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

Downloading in the Browser or on the Server
===========================================
A capture's tiles are downloaded in one of two ways:

* **In the browser** - The user's browser downloads the tiles, then uploads them to the portal.
  The page must stay open until the capture finishes. This works with any basemap the map can
  show, but only if its tile server allows downloads from other sites. Browser captures cannot be restarted.
* **On the server** - A Dask scheduler downloads the tiles, so the page can be closed
  while the capture runs. At least one Dask scheduler must be set up under ``TETHYS COMPUTE`` > ``Dask Schedulers`` (see :ref:`dask-schedulers-label`).  
  Server downloads can be cancelled, restarted, and resumed (see `Restarting a Server Download`_), and the request rate can be limited (see `Request Rate`_).

Server downloads support portal basemaps of type ``XYZ``, ``WMS``, ``ESRI``, ``CartoDB``, and
``Azure``, and Secure Map Services of type ``ImageWMS`` (see :ref:`secure_map_services_api`).
If a server download is chosen for a basemap that the server cannot download, the capture
is done in the browser instead.

.. note::
    OpenStreetMap basemaps cannot be captured either way, because OpenStreetMap's tile usage
    policy does not allow bulk downloads. Check the terms of use of any other tile service
    before capturing it.

Capturing from an App
=====================
The capture button appears on a map only if the app developer turned on captures for 
it, with ``basemap_capture=True`` on the :ref:`map-view` gizmo or the :ref:`map_layout`, and 
only for users who can capture.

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
Secure Map Services are limited to 50 requests per second when it is left blank.
The highest value that can be entered is set by the ``BASEMAP_CAPTURE_MAX_RATE`` setting
in the ``settings`` section of the :file:`portal_config.yml` file (see
:ref:`tethys_portal_config_settings`). The default is 100. Edit the file manually, or use:

.. code-block:: bash

   tethys settings --set BASEMAP_CAPTURE_MAX_RATE <value>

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