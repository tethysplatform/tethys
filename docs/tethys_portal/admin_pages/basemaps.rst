.. _admin_pages_basemaps:

********
Basemaps
********

The following guides cover managing basemaps in Tethys Platform. These basemaps can be made available in the maps of any installed app in a portal without modifying the app code.

There are three kinds of basemaps: 

* **Portal Basemaps** - Basemaps that are set up once by a portal administrator and can then be made available in the maps of any installed app and can be used as sources for basemap captures.
* **Basemap Captures** - Areas of an existing basemap saved from a map and stored on the portal so they can be shown without access to the original tile service.
* **Basemap Images** - Images uploaded by an administrator and processed into a basemap.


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

.. toctree::
    :maxdepth: 1

    basemaps/portal_basemaps
    basemaps/basemap_captures
    basemaps/basemap_image_uploads