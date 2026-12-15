"""
********************************************************************************
* Name: tokens.py
* Author: Jacob Johnson
* Created On: 2026
* Copyright: (c) Aquaveo 2026
********************************************************************************
"""

from django.conf import settings
from django.core import signing

CREDENTIAL_TOKEN_SALT = "tethys_basemaps.capture_credentials"
COMPLETION_TOKEN_SALT = "tethys_basemaps.job_complete"


def get_worker_url(request, path):
    """An absolute Tethys url for Dask workers to use."""
    base = settings.BASEMAP_WORKER_SERVER_URL
    if base:
        return base.rstrip("/") + path
    if request is not None:
        return request.build_absolute_uri(path)
    return None


def create_capture_credential_token(capture, user):
    return signing.dumps(
        {"capture": capture.pk, "file": capture.run_id, "user": user.pk},
        salt=CREDENTIAL_TOKEN_SALT,
    )


def create_completion_token(basemap):
    return signing.dumps(
        {"type": basemap._meta.model_name, "id": basemap.pk, "run": basemap.run_id},
        salt=COMPLETION_TOKEN_SALT,
    )


def build_completion_details(basemap, request=None):
    from django.urls import reverse

    url = get_worker_url(request, reverse("basemaps:job_complete"))
    if not url:
        return None
    return {"url": url, "token": create_completion_token(basemap)}


def get_basemap_from_completion_token(token):
    from .models import BasemapCapture, BasemapImage

    try:
        claim = signing.loads(token, salt=COMPLETION_TOKEN_SALT)
    except signing.BadSignature:
        return None

    basemap_model = {
        BasemapCapture._meta.model_name: BasemapCapture,
        BasemapImage._meta.model_name: BasemapImage,
    }.get(claim.get("type"))
    if basemap_model is None:
        return None

    basemap = basemap_model.objects.filter(
        pk=claim.get("id"), status=basemap_model.StatusChoices.PROCESSING
    ).first()
    if basemap is None or basemap.run_id != claim.get("run"):
        return None
    return basemap


def get_capture_from_credential_token(token):
    from django.contrib.auth import get_user_model
    from tethys_basemaps.models import BasemapCapture
    from tethys_basemaps.permissions import can_capture

    try:
        claim = signing.loads(
            token,
            salt=CREDENTIAL_TOKEN_SALT,
            max_age=settings.BASEMAP_CAPTURE_CREDENTIAL_MAX_AGE,
        )
    except signing.BadSignature:
        return None, None, "Invalid or expired capture token.", 401

    capture = (
        BasemapCapture.objects.select_related("source", "secure_source")
        .filter(pk=claim.get("capture"))
        .first()
    )
    if (
        capture is None
        or capture.status != BasemapCapture.StatusChoices.PROCESSING
        or capture.mbtiles_file.name != claim.get("file")
    ):
        return None, None, "This capture run is no longer processing.", 410

    user = get_user_model().objects.filter(pk=claim.get("user")).first()
    if not can_capture(user):
        return (
            None,
            None,
            "The user who started this capture can no longer capture basemaps.",
            403,
        )

    if capture.source is None and capture.secure_source is None:
        return (
            None,
            None,
            "The basemap this capture is downloaded from no longer exists.",
            409,
        )

    return capture, user, None, None
