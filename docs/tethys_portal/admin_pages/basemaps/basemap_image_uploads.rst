.. _admin_pages_basemaps_basemap_image_uploads:

*********************
Basemap Image Uploads
*********************

A basemap image turns one or more uploaded images, such as aerial photos or scanned maps, into a basemap. 
The images are reprojected to Web Mercator and the portal serves tiles from it. Basemap images 
are managed under ``TETHYS BASEMAPS`` > ``Basemap images``.

Requirements
============
Basemap image uploads require the optional ``rasterio`` and 
``large_image_source_rasterio``
packages. Until they are installed, the ``Basemap images`` page shows an error and images
cannot be added. Install them with:

.. code-block:: bash

    pip install tethys-platform[tethys_basemaps]

or:

.. code-block:: bash

    conda install -c conda-forge rasterio large_image_source_rasterio

Adding a Basemap Image
======================
1. Click ``Add Basemap Image`` and fill in the fields:

   * ``Name`` - The name shown in the basemap switcher. It must be unique among all portal basemaps.
   * ``Attribution`` - Optional credit text shown on the map, such as the image's source.
   * ``Dask Scheduler`` - Optional. The Dask scheduler that processes the images (see
     :ref:`schedulers-label`). If it is left blank, the images are processed on the server while the page saves, which can take a long time for large images.

    .. figure:: ../../../images/basemaps/basemap_image_upload_fields.png
        :width: 1000px
        :align: center

2. Under ``Images``, add one or more images. Each image has:
   
   * ``Source file`` - A GeoTIFF, PNG, JPEG, or WebP file.
   * ``Order`` - Images with a higher order are drawn on top of images they overlap.
   * Use ``Add another Image`` to add more.

    .. figure:: ../../../images/basemaps/basemap_image_uploaded_image.png
        :width: 1000px
        :align: center

3. Place each image on the map below the images:
   
   * GeoTIFFs that include a coordinate system are placed automatically.
   * PNG, JPEG, and WebP images have no location, so place them by hand: drag the image to
     move it, and drag a corner to resize it.

4. Click ``Save``.
The image is then processed. If it is still processing when the page saves, the page stays
open and shows its progress. Any space between images is filled with white, and 
transparent parts of images are blended onto white.

Editing a Basemap Image
=======================
Adding, replacing, reordering, moving, or deleting images processes the basemap image again
when you save. A basemap image must always have
at least one image.

Status
======
The following table details each possible status of a basemap image:

.. list-table::
   :header-rows: 1
   :widths: 15 85

   * - Status
     - Details
   * - **Pending**
     - It has not been processed yet.
   * - **Processing**
     - The images are being processed. Processing on a Dask scheduler can be stopped with
       ``Cancel processing`` on the image's page.
   * - **Ready**
     - It can be used. Only ready basemap images can be selected for apps.
   * - **Failed**
     - Processing failed. Its page shows the error message.
   * - **Cancelled**
     - Processing was stopped. Save it again to process it from the start.
