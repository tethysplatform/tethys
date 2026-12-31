.. _admin_pages_basemaps:

********
Basemaps
********

The following guides cover managing basemaps in Tethys Platform. These basemaps can be made available in the maps of any installed app in a portal without modifying the app code.

There are three kinds of basemaps:

* :ref:`Portal Basemaps <admin_pages_basemaps_portal_basemaps>` - Basemaps that are set up once by a portal administrator and can then be made available in the maps of any installed app and can be used as sources for basemap captures.
* :ref:`Basemap Captures <admin_pages_basemaps_basemap_captures>` - Areas of an existing basemap saved from a map and stored on the portal so they can be shown without access to the original tile service.
* :ref:`Basemap Images <admin_pages_basemaps_basemap_image_uploads>` - Images uploaded by an administrator and processed into a basemap.


.. note::

    Basemap image uploads require the optional ``rasterio`` and ``large_image_source_rasterio``
    packages, which are not installed with Tethys Platform by default. Install them with:

    .. code-block:: bash

        pip install tethys-platform[tethys_basemaps]

    or:

    .. code-block:: bash

        conda install -c conda-forge rasterio large_image_source_rasterio

.. _adding-portal-basemaps-to-apps-label:

Adding Portal Basemaps to Apps
==============================

A portal basemap does not appear in any app until it is selected for that app. To select portal basemaps for an app, 
open the app's settings page under ``TETHYS APPS`` > ``Installed Apps`` and choose them in the ``basemaps`` field. 
The selected basemaps are added to the basemap switcher of the app's maps, along with the basemaps the app defines itself.

.. figure:: ../../images/basemaps/app_settings.png
    :width: 1000px
    :align: center

.. note::

    You can stop an individual map from showing portal basemaps by setting ``include_portal_basemaps=False`` on a :ref:`map-view` gizmo or on a :ref:`map_layout`.

.. _admin_pages_basemaps_settings:

Basemap Settings
================

The following settings can be added to the ``settings`` section of the :file:`portal_config.yml` file
(see :ref:`tethys_portal_config_settings`). Edit the file manually, or use the following command:

.. code-block:: bash

    tethys settings --set <SETTING_NAME> <value>

.. list-table::
   :header-rows: 1
   :widths: 35 15 50

   * - Setting
     - Default
     - Description
   * - ``BASEMAP_CAPTURE_MAX_RATE``
     - 100
     - The highest ``max requests per second`` that can be entered for a capture.
   * - ``BASEMAP_CAPTURE_CONCURRENCY``
     - 16
     - The number of tiles a server download fetches at once when it has no request limit.
   * - ``BASEMAP_CAPTURE_PROXY_MAX_RATE``
     - 10
     - The request limit, and the highest value allowed, for captures of Secure Map Services that use the proxy (see :ref:`admin_pages_basemaps_capture_proxy_limits`).
   * - ``BASEMAP_CAPTURE_PROXY_WARN_TILES``
     - 10000
     - Captures through the proxy with more tiles than this ask for confirmation before they start (see :ref:`admin_pages_basemaps_capture_proxy_limits`).
   * - ``BASEMAP_CAPTURE_CREDENTIAL_MAX_AGE``
     - 600000 (about 7 days)
     - How long, in seconds, a server download can keep getting the basemap's credentials from the portal (see :ref:`admin_pages_basemaps_capture_credentials`).
   * - ``BASEMAP_INLINE_MAX_PIXELS``
     - 100000000
     - The largest image that is processed without a Dask scheduler (see :ref:`admin_pages_basemaps_large_images`).
   * - ``BASEMAP_INLINE_RUN_TIMEOUT``
     - 3600
     - Seconds before processing without a Dask scheduler is marked **Failed** (see :ref:`admin_pages_basemaps_large_images`).
   * - ``BASEMAP_WORKER_SERVER_URL``
     - N/A
     - The url Dask workers use to reach the portal, such as ``http://tethys:8000``. Set it if the workers can't reach the portal at the url users open it with. 
       Workers use it to get a server download's credentials and to report that a capture or image has finished processing.
.. toctree::
    :hidden:

    basemaps/portal_basemaps
    basemaps/basemap_captures
    basemaps/basemap_image_uploads