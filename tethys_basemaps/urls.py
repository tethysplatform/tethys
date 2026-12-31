"""
********************************************************************************
* Name: urls.py
* Author: Jacob Johnson
* Created On: 2026
* Copyright: (c) Aquaveo 2026
********************************************************************************
"""

from django.urls import path

from tethys_basemaps import views

urlpatterns = [
    path(
        "images/<int:image_id>/tiles/<int:z>/<int:x>/<int:y>",
        views.image_tile,
        name="image_tile",
    ),
    path(
        "images/sources/<int:source_id>/",
        views.original_image_source,
        name="original_image_source",
    ),
    path("images/<int:image_id>/cancel/", views.image_cancel, name="image_cancel"),
    path(
        "captures/credentials/", views.capture_credentials, name="capture_credentials"
    ),
    path("captures/upload/", views.capture_upload, name="capture_upload"),
    path("captures/server/", views.capture_server, name="capture_server"),
    path(
        "captures/tiles/<int:z>/<int:x>/<int:y>",
        views.capture_tile_proxy,
        name="capture_tile_proxy",
    ),
    path(
        "captures/<int:capture_id>/cancel/", views.capture_cancel, name="capture_cancel"
    ),
    path(
        "captures/<int:capture_id>/restart/",
        views.capture_restart,
        name="capture_restart",
    ),
    path(
        "captures/<int:capture_id>/tiles/<int:z>/<int:x>/<int:y>",
        views.capture_tile,
        name="capture_tile",
    ),
    path("<int:basemap_id>/status/", views.basemap_status, name="basemap_status"),
    path("jobs/complete/", views.job_complete, name="job_complete"),
]
