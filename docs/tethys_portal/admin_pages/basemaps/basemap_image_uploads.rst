.. _admin_pages_basemaps_basemap_image_uploads:

*********************
Basemap Image Uploads
*********************

A basemap image turns one or more uploaded images, such as aerial photos or scanned maps, into a basemap. 
The images are reprojected to Web Mercator and the portal serves tiles from the result. Basemap images 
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
     :ref:`dask-schedulers-label`). If it is left blank, the images are processed on the server while the page saves, which is fine for small images. Choose a scheduler for large ones (see `Large Images`_).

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

While a basemap image is processed again, apps keep showing its previous version until the
new one is ready. If processing fails or is cancelled, the previous version stays in use.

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
       ``Cancel processing`` on the image's page. Processing without a Dask scheduler that
       stops partway is marked **Failed** after a time limit (see `Large Images`_).
   * - **Ready**
     - It has been processed and can be used. Only basemap images that have been processed at least once can be selected for apps.
   * - **Failed**
     - Processing failed, or the image is too large to process without a Dask scheduler.
       Its page shows the error message.Fix the problem, for example by choosing a Dask scheduler, and save it again to
       process it from the start.
   * - **Cancelled**
     - Processing was stopped. Save it again to process it from the start.

.. _admin_pages_basemaps_large_images:

Large Images
============
Without a Dask scheduler, the web server processes the images while the page saves.
Processing reads each image fully into memory, roughly 12 bytes for every pixel of the
reprojected image, so a large image can take longer than the web server allows for a
request, or use more memory than it has. Choose a Dask scheduler for large images. A Dask
worker runs outside the web server, so the portal keeps working even if the worker runs
out of memory.

To protect the web server, an image whose largest file has more pixels than the
``BASEMAP_INLINE_MAX_PIXELS`` setting is not processed without a Dask scheduler. It is
marked **Failed** with a message letting you know it is too large to process without a Dask scheduler. Choose a Dask scheduler and save again.
The default is 100,000,000 pixels (for example, 10,000 × 10,000), which needs about 1.2 GB
of memory.

If processing without a Dask scheduler stops partway, for example because the web server
timed out, ran out of memory, or restarted, the basemap image is marked **Failed** once it
has been processing longer than the ``BASEMAP_INLINE_RUN_TIMEOUT`` setting, in seconds.
The default is 3600 (60 minutes). Keep it higher than the web server's request timeout,
or processing that is still running may be marked failed.

Both settings are in the ``settings`` section of the :file:`portal_config.yml` file (see
:ref:`tethys_portal_config_settings`). Edit the file manually, or use:

.. code-block:: bash

   tethys settings --set BASEMAP_INLINE_MAX_PIXELS <pixels>
   tethys settings --set BASEMAP_INLINE_RUN_TIMEOUT <seconds>