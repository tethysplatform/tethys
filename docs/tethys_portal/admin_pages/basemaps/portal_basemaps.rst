.. _admin_pages_basemaps_portal_basemaps:

***************
Portal Basemaps
***************

A portal basemap shows tiles from an online map service. It can be a public service
(``ESRI``, ``CartoDB``, ``OpenStreetMap``, or ``Azure``) or any ``XYZ`` or ``WMS``
service, including one your organization hosts, such as a GeoServer instance.
Portal basemaps are managed under ``TETHYS BASEMAPS`` > ``Portal Basemaps``.

Adding a Portal Basemap
=======================
Click ``Add Portal Basemap`` and fill in the following fields:

* ``Name`` - The name shown in the basemap switcher of an app's maps. It must be unique among all portal basemaps, including basemap captures and basemap images.

* ``Basemap type`` - The kind of tile service: ``XYZ``, ``WMS``, ``OpenStreetMap``, ``CartoDB``, ``ESRI``, or ``Azure``.

* ``Options`` - A JSON object with the settings for the basemap type (see below). The options
  are passed to the OpenLayers source for the basemap, so any option that source supports,
  such as ``attributions``, can also be used. The basemap's ``Name`` is always used as its
  label in the basemap switcher.

Once saved, the basemap can be selected for apps (see :ref:`admin_pages_basemaps`).

Basemap Types and Options
=========================

XYZ
---
Tiles from a URL template that contains ``{z}``, ``{x}``, and ``{y}``. A range such as
``{a-c}`` can be used for tile servers with several subdomains.

* ``url`` (required) - The tile URL template.

.. code-block:: json

    {
        "url": "https://tiles.example.com/{z}/{x}/{y}.png",
        "attributions": "© Example Organization"
    }

WMS
---
Tiles from a Web Map Service.

* ``url`` (required) - The WMS endpoint.

* ``params`` (required) - WMS request parameters. ``LAYERS`` is required.

.. code-block:: json

    {
        "url": "https://maps.example.com/geoserver/wms",
        "params": {"LAYERS": "workspace:layer_name"}
    }

OpenStreetMap
-------------
The standard OpenStreetMap tiles. No options are needed, so ``Options`` can be ``{}``.

.. note::
    OpenStreetMap's tile usage policy does not allow bulk downloads, so OpenStreetMap
    basemaps cannot be captured (see :ref:`admin_pages_basemaps_basemap_captures`).

CartoDB
-------
CARTO's light and dark basemaps.

* ``style`` - ``light`` or ``dark``. Defaults to ``light``.
* ``labels`` - ``true`` or ``false``. Defaults to ``true``.

.. code-block:: json

    {"style": "dark", "labels": false}
    
ESRI
----
ArcGIS Online basemaps.

* ``layer`` - The ArcGIS map service to use. Defaults to ``World_Street_Map``. Other possible
  values include ``World_Imagery``, ``World_Topo_Map``, ``World_Terrain_Base``, ``World_Shaded_Relief``,
  ``World_Physical_Map``, ``NatGeo_World_Map``, and ``Ocean_Basemap``.

.. code-block:: json

    {"layer": "World_Imagery"}

Azure
-----
Azure Maps tiles. An Azure Maps account is required.

* ``tilesetId`` (required) - The Azure Maps tileset, such as ``microsoft.imagery`` or
  ``microsoft.base.road``.

* ``subscriptionKey`` (required) - The Azure Maps subscription key.

.. code-block:: json

    {"tilesetId": "microsoft.imagery", "subscriptionKey": "<your-key>"}

.. caution::
    Options are sent to the browser of anyone who views a map with the basemap, so any key in
    them, such as an Azure subscription key, is visible to those users.