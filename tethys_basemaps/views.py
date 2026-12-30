"""
********************************************************************************
* Name: views.py
* Author: Jacob Johnson
* Created On: 2026
* Copyright: (c) Aquaveo 2026
********************************************************************************
"""

import contextlib
from functools import lru_cache
import json
import logging
import math
import mimetypes
import os
import requests
import uuid

from django.conf import settings
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth import get_user_model
from django.core import signing
from django.core.files.storage import default_storage
from django.http import (
    HttpResponse,
    HttpResponseBadRequest,
    FileResponse,
    HttpResponseNotFound,
    JsonResponse,
)
from django.urls import reverse
from django.views.decorators.debug import sensitive_variables
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from tethys_apps.decorators import login_required
from tethys_apps.models import TethysApp
from tethys_basemaps.capture_sources import BrowserOnlySource, source_tile_templates
from tethys_basemaps.jobs import run_basemap_task
from tethys_basemaps.models import (
    PortalBasemap,
    PortalBasemapSource,
    BasemapCapture,
    BasemapImage,
    BasemapImageSource,
    remove_files,
)
from tethys_basemaps.permissions import (
    can_add_basemap_to_app,
    can_capture,
    can_view_basemap,
    capture_permission_required,
)
from tethys_basemaps.tasks import (
    _scrub,
    build_mbtiles,
    count_tiles,
    fetch_and_build_mbtiles,
    fill_tile_url,
    tile_ranges,
)
from tethys_compute.models import DaskScheduler
from tethys_services.models import SecureMapService

log = logging.getLogger(f"tethys.{__name__}")

MBTILES_MAX_ZOOM = 24
SECURE_CAPTURE_FETCH = {
    "max_requests_per_second": 50,
    "retry_statuses": [403, 429, 500, 502, 503, 504],
    "max_attempts": 8,
    "max_wait": 300,
}
SECURE_MAX_RATE = settings.BASEMAP_CAPTURE_MAX_RATE
PROXY_CAPTURE_MAX_RATE = settings.BASEMAP_CAPTURE_PROXY_MAX_RATE
PROXY_CAPTURE_WARN_TILES = settings.BASEMAP_CAPTURE_PROXY_WARN_TILES
TILE_SECONDS = 0.1
CREDENTIAL_TOKEN_SALT = "tethys_basemaps.capture_credentials"


def _capture_token(capture, user):
    """
    A signed token that lets a capture's dask worker get its credentials.
    """
    return signing.dumps(
        {"capture": capture.pk, "file": capture.mbtiles_file.name, "user": user.pk},
        salt=CREDENTIAL_TOKEN_SALT,
    )


def _get_capture_app(request, package):
    """Get the Tethys app instance for the capture.

    Returns (app or None, error_response or None)
    """
    if not package:
        if (
            request.user.is_staff
        ):  # Staff users can proceed without specifying a package(such as in the admin interface)
            return None, None
        return None, JsonResponse(
            {"error": "Package is required for capture"}, status=400
        )

    app = TethysApp.objects.filter(package=package).first()
    if app is None:
        return None, HttpResponseNotFound(
            "Couldn't find Tethys app with the specified package.", status=404
        )
    if not can_add_basemap_to_app(request.user, app):
        return None, JsonResponse(
            {"error": "You don't have permission to add basemaps to this app"},
            status=403,
        )
    return app, None


def _worker_url(request, path):
    """An absolute Tethys url for Dask workers to use."""
    base = settings.BASEMAP_WORKER_SERVER_URL
    return base.rstrip("/") + path if base else request.build_absolute_uri(path)


def _credential_user(capture, fallback):
    return capture.created_by or fallback


def _capture_from_token(request):
    """
    Get the capture and user a capture token is for.
    Returns either (capture, user, None) if the token is valid, or (None, None, error response) if not.
    """
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    if scheme != "Bearer" or not token:
        return (
            None,
            None,
            JsonResponse({"error": "A capture token is required."}, status=401),
        )
    try:
        # Verify the token and get the claim containing the capture and user info
        claim = signing.loads(
            token,
            salt=CREDENTIAL_TOKEN_SALT,
            max_age=settings.BASEMAP_CAPTURE_CREDENTIAL_MAX_AGE,
        )
    except signing.BadSignature:
        return (
            None,
            None,
            JsonResponse({"error": "Invalid or expired capture token."}, status=401),
        )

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
        return (
            None,
            None,
            JsonResponse(
                {"error": "This capture run is no longer processing."}, status=410
            ),
        )

    user = get_user_model().objects.filter(pk=claim.get("user")).first()
    if not can_capture(user):
        return (
            None,
            None,
            JsonResponse(
                {
                    "error": "The user who started this capture can no longer capture basemaps."
                },
                status=403,
            ),
        )
    if capture.source is None and capture.secure_source is None:
        return (
            None,
            None,
            JsonResponse(
                {
                    "error": "The basemap this capture is downloaded from no longer exists."
                },
                status=409,
            ),
        )
    return capture, user, None


@lru_cache(maxsize=32)
def _open_tile_source(path, mtime):
    from large_image_source_rasterio import open as rio_open

    style = _tile_style(path)
    if style:
        return rio_open(
            path, projection="EPSG:3857", encoding="PNG", style=json.dumps(style)
        )
    return rio_open(path, projection="EPSG:3857", encoding="PNG")


def _get_tile_source(path):
    # mtime in the cache key: a regenerated COG at the same path gets a fresh source
    return _open_tile_source(path, os.path.getmtime(path))


def _tile_style(path):
    """
    Build a style dictionary based on the image's color interpretation.
    """
    import rasterio
    from rasterio.enums import ColorInterp

    palettes = {
        ColorInterp.red: "#f00",
        ColorInterp.green: "#0f0",
        ColorInterp.blue: "#00f",
    }

    with rasterio.open(path) as ds:
        interp = ds.colorinterp

    bands = []
    for index, ci in enumerate(interp, start=1):
        if ci in palettes:
            bands.append({"band": index, "palette": palettes[ci], "min": 0, "max": 255})
        elif ci == ColorInterp.alpha:
            bands.append(
                {
                    "band": index,
                    "palette": ["#ffffff00", "#ffffffff"],
                    "min": 0,
                    "max": 255,
                    "composite": "multiply",
                }
            )

    return {"bands": bands} if bands else None


@sensitive_variables("layer")
def _capture_layer(request, capture, user, rate):
    """
    Build the layer dict the Dask task downloads tiles with.
    - portal basemap sources will get their urls with any necessary headers.
    - Secure Map Services will not include credentials but will have a token
    that the worker can use to get any necessary credentials for the capture
    instead of passing them directly to the worker.
    """
    layer = {"basemap_type": "xyz", "opacity": 1}
    if capture.secure_source is None:
        templates, headers = source_tile_templates(capture.source)
        layer["urls"] = templates
        if headers:
            layer["headers"] = dict(headers)
    elif capture.uses_proxy:
        path = reverse("basemaps:capture_tile_proxy", kwargs={"z": 0, "x": 0, "y": 0})
        suffix = "0/0/0"
        if not path.endswith(suffix):
            raise ValueError(f"Unexpected capture proxy URL shape: {path}")
        layer.update(
            {
                "urls": [_worker_url(request, path[: -len(suffix)]) + "{z}/{x}/{y}"],
                "headers": {"Authorization": f"Bearer {_capture_token(capture, user)}"},
                "cancel_on_gone": True,
                "fetch": dict(
                    getattr(
                        settings, "BASEMAP_SECURE_CAPTURE_FETCH", SECURE_CAPTURE_FETCH
                    )
                ),
            }
        )
    else:
        layer.update(
            {
                "credentials": {
                    "url": _worker_url(
                        request, reverse("basemaps:capture_credentials")
                    ),
                    "token": _capture_token(capture, user),
                },
                "fetch": dict(
                    getattr(
                        settings, "BASEMAP_SECURE_CAPTURE_FETCH", SECURE_CAPTURE_FETCH
                    )
                ),
            }
        )
    if rate:
        layer.setdefault("fetch", {})["max_requests_per_second"] = rate
    return layer


def _concurrency_for(rate):
    """Determine the number of threads needed to reach `rate` or the default if there's no limit."""
    if not rate:
        return settings.BASEMAP_CAPTURE_CONCURRENCY
    return max(2, min(16, math.ceil(rate * TILE_SECONDS)))


@login_required
def image_tile(request, image_id, z, x, y):
    """Serve one XYZ tile rendered from an image's COG."""
    from large_image.exceptions import TileSourceXYZRangeError

    try:
        image = BasemapImage.objects.get(pk=image_id)
    except BasemapImage.DoesNotExist:
        return HttpResponse("Image was not found or not ready.", status=404)

    if not image.has_cog:
        return HttpResponse("Image was not found or not ready.", status=404)

    if not can_view_basemap(request.user, image):
        return HttpResponse(
            "You do not have permission to view this basemap image.", status=403
        )

    try:
        tile = _get_tile_source(image.generated_file.path).getTile(x, y, z)
    except TileSourceXYZRangeError:
        return HttpResponse(status=204)
    except Exception as e:
        log.exception(f"Error fetching tile: {e}")
        return HttpResponse(status=500)

    return HttpResponse(tile, content_type="image/png")


@staff_member_required
def original_image_source(request, source_id):
    """One of an image's original uploaded files, for the georeference map's preview."""
    try:
        source = BasemapImageSource.objects.get(pk=source_id)
    except BasemapImageSource.DoesNotExist:
        return HttpResponse("Image not found.", status=404)
    if not source.source_file:
        return HttpResponse("Image has no source file.", status=404)

    content_type, _ = mimetypes.guess_type(source.source_file.name)
    return FileResponse(
        source.source_file.open("rb"),
        content_type=content_type or "application/octet-stream",
    )


@login_required
def basemap_status(request, basemap_id):
    """Status of a capture or image while it's processing."""
    try:
        basemap = PortalBasemap.objects.select_related(
            "basemapcapture", "basemapimage"
        ).get(pk=basemap_id)
    except PortalBasemap.DoesNotExist:
        return HttpResponse(status=404)

    record = getattr(basemap, "basemapcapture", None) or getattr(
        basemap, "basemapimage", None
    )
    if record is None:
        return HttpResponse("Sources don't have a processing status.", status=404)

    # Only staff users or users with capture permissions can view the status
    if not request.user.is_staff and not (
        isinstance(record, BasemapCapture) and can_capture(request.user)
    ):
        return HttpResponse(status=403)

    status = record.refresh_status()
    data = {"id": record.pk, "status": status, "error": record.error_message}

    # Get specific progress info from the progress file if available
    progress_path = getattr(record, "progress_path", None)
    if status == "processing" and progress_path:
        with contextlib.suppress(OSError, ValueError):
            with open(progress_path) as fh:
                data.update(json.load(fh))

    return JsonResponse(data)


@staff_member_required
@require_POST
def image_cancel(request, image_id):
    """Stop an image generation that is processing on Dask."""
    try:
        image = BasemapImage.objects.get(pk=image_id)
    except BasemapImage.DoesNotExist:
        return HttpResponse("Image not found.", status=404)

    if not image.job_id:
        return HttpResponseBadRequest(
            "Only images processing on Dask can be cancelled."
        )
    if not image.cancel(request.user):
        return JsonResponse(
            {
                "error": f"The image has already finished ({image.get_status_display()}).",
                "status": image.status,
            },
            status=409,
        )
    return JsonResponse({"id": image.pk, "status": image.status})


def _capture_response(capture, tiles):
    """Build a JSON response for a BasemapCapture."""
    return JsonResponse(
        {
            "id": capture.pk,
            "name": capture.name,
            "tiles": tiles,
            "status": capture.status,
            "error": capture.error_message,
            "status_url": reverse("basemaps:basemap_status", args=[capture.pk]),
            "change_url": reverse(
                "admin:tethys_basemaps_basemapcapture_change", args=[capture.pk]
            ),
            "basemap_capture_list_url": reverse(
                "admin:tethys_basemaps_basemapcapture_changelist"
            ),
        },
        status=(
            202 if capture.status == BasemapCapture.StatusChoices.PROCESSING else 200
        ),
    )


@login_required
@require_POST
@capture_permission_required
def capture_upload(request):
    """
    Save tiles fetched in the browser as a BasemapCapture (an MBTiles file).

    The request should include:
        tiles: one packed file, the tile images joined end to end
        index: list of [z, x, y, length] for each tile
        bbox: the bounding box of the capture in EPSG:3857
        name: the capture's name
        source (optional): the name of the portal source or SecureMapService
        area_drawn (option): "true" if the user drew the capture area
    """
    tiles = request.FILES.get("tiles")
    if tiles is None:
        return HttpResponseBadRequest("No tiles were provided.")

    try:
        index = json.loads(request.POST.get("index", ""))
        bbox = [float(v) for v in request.POST.get("bbox", "").split(",")]
    except ValueError:
        return HttpResponseBadRequest("Invalid tile index or bbox.")
    if len(bbox) != 4 or bbox[0] >= bbox[2] or bbox[1] >= bbox[3]:
        return HttpResponseBadRequest("Invalid bbox.")
    if not isinstance(index, list) or not index:
        return HttpResponseBadRequest("No tiles were provided.")

    try:
        entries = [tuple(int(v) for v in entry) for entry in index]
    except (TypeError, ValueError):
        return HttpResponseBadRequest("Invalid tile index.")
    for entry in entries:
        if len(entry) != 4:
            return HttpResponseBadRequest("Invalid tile index.")
        z, x, y, length = entry
        if not (
            0 <= z <= MBTILES_MAX_ZOOM
            and 0 <= x < 2**z
            and 0 <= y < 2**z
            and length > 0
        ):
            return HttpResponseBadRequest("Invalid tile index.")
    if sum(entry[3] for entry in entries) != tiles.size:
        return HttpResponseBadRequest(
            "The tile index does not match the uploaded tiles."
        )

    name = request.POST.get("name", "").strip()[:255]
    if not name:
        return HttpResponseBadRequest("Enter a name for the capture.")

    app, error = _get_capture_app(request, request.POST.get("app", ""))
    if error:
        return error

    # Find the basemap source based on the source label
    source_label = request.POST.get("source", "").strip()
    source = secure_source = None
    if source_label:
        source = PortalBasemapSource.objects.filter(name=source_label).first()
        if source is None:
            secure_source = SecureMapService.objects.filter(name=source_label).first()

    if PortalBasemap.objects.filter(name=name).exists():
        return HttpResponseBadRequest("A basemap with this name already exists.")

    # Stage the packed tiles to use when building the mbtiles file
    staging_name = default_storage.save(
        f"basemaps/captures/staging/{uuid.uuid4().hex}.tiles", tiles
    )

    # Keeps captures with the same names from overwriting each other by generating a unique output name
    output_name = BasemapCapture.unique_output_name(name)

    zooms = [entry[0] for entry in entries]
    capture = BasemapCapture.objects.create(
        name=name,
        source=source,
        secure_source=secure_source,
        status=BasemapCapture.StatusChoices.PROCESSING,
        mbtiles_file=output_name,
        min_zoom=min(zooms),
        max_zoom=max(zooms),
        min_x=bbox[0],
        min_y=bbox[1],
        max_x=bbox[2],
        max_y=bbox[3],
        area_drawn=request.POST.get("area_drawn") == "true",
        created_by=request.user,
    )
    if app:
        capture.apps.add(app)
    try:
        job = run_basemap_task(
            build_mbtiles,
            capture.pk,
            default_storage.path(staging_name),
            [list(entry) for entry in entries],
            bbox,
            name,
            source_label,
            default_storage.path(output_name),
            name=f"Build basemap capture {capture.pk}",
            user=request.user,
            result_path=capture.result_path,
            non_dask_result_handler=capture.apply_build_result,
            cancel_path=capture.cancel_path,
        )
    except Exception as e:
        log.exception("Basemap capture %s failed to build", capture.pk)
        BasemapCapture.objects.filter(pk=capture.pk).update(
            status=BasemapCapture.StatusChoices.FAILED, error_message=str(e)
        )
        job = None

    if job:
        BasemapCapture.objects.filter(pk=capture.pk).update(job=job)
    capture.refresh_from_db()
    return _capture_response(capture, len(entries))


def _proxy_load_warning(user, source, total, rate):
    """Create a awrning message to let the user know before starting a large capture through the proxy."""
    minutes = math.ceil(total / rate / 60)
    warning = (
        f'This capture downloads {total:,} tiles through the Tethys proxy for "{source.name}". '
        f"At {rate} requests per second that takes about {minutes:,} minutes, and every tile "
        "goes through this Tethys server."
    )
    if user.is_staff:
        warning += ' To download straight from the service, check "Download directly (skip the proxy)".'
    return {
        "warning": warning,
        "confirm_field": "acknowledge_proxy_load",
        "tiles": total,
    }


@login_required
@require_POST
@capture_permission_required
@sensitive_variables("templates", "headers", "layer")
def capture_server(request):
    """
    Create a capture to run on a dask worker

    `request` will include a plan, a JSON object containing the following details for the capture:
        name: the capture's name
        source: the name of the portal source or SecureMapService
        bbox: the bounding box of the capture area in EPSG:3857 coordinates
        min_zoom: the minimum zoom level of the capture
        max_zoom: the maximum zoom level of the capture
        tile_size: the size of the tiles (256 or 512)
        dask_scheduler: the ID of the Dask scheduler to use for the capture
        max_requests_per_second: the maximum number of requests per second the capture should make
        area_drawn: true if the user drew the capture area
        skip_proxy: download a proxied Secure Map Service directly without using the proxy (staff only)
        acknowledge_proxy_load: true to start a proxied capture larger than the warning size
    """
    try:
        plan = json.loads(request.body)
    except ValueError:
        return HttpResponseBadRequest("Invalid capture plan.")
    if not isinstance(plan, dict):
        return HttpResponseBadRequest("Invalid capture plan.")

    name = str(plan.get("name", "")).strip()[:255]
    if not name:
        return HttpResponseBadRequest("Enter a name for the capture.")

    app, error = _get_capture_app(request, str(plan.get("app", "")))
    if error:
        return error

    try:
        bbox = [float(v) for v in plan.get("bbox") or []]
        min_zoom = int(plan.get("min_zoom"))
        max_zoom = int(plan.get("max_zoom"))
        tile_size = int(plan.get("tile_size", 256))
    except (TypeError, ValueError):
        return HttpResponseBadRequest("Invalid bbox, zoom range or tile size.")
    if len(bbox) != 4 or bbox[0] >= bbox[2] or bbox[1] >= bbox[3]:
        return HttpResponseBadRequest("Invalid bbox.")
    if not (0 <= min_zoom <= max_zoom <= MBTILES_MAX_ZOOM):
        return HttpResponseBadRequest("Invalid zoom range.")
    if tile_size not in (256, 512):
        return HttpResponseBadRequest("Invalid tile size.")

    scheduler_id = plan.get("dask_scheduler", "")

    try:
        dask_scheduler = DaskScheduler.objects.get(pk=scheduler_id)
    except (DaskScheduler.DoesNotExist, ValueError):
        return HttpResponseBadRequest("Invalid Dask scheduler.")

    source_name = str(plan.get("source", "")).strip()

    source = (
        PortalBasemapSource.objects.filter(name=source_name).first()
        or SecureMapService.objects.filter(name=source_name).first()
    )

    if source is None:
        return JsonResponse(
            {
                "error": "That basemap isn't a valid portal source, so it can't be downloaded on the server.",
                "browser_only": True,
            },
            status=400,
        )
    try:
        templates, headers = source_tile_templates(source, request.user)
    except BrowserOnlySource as e:
        return JsonResponse({"error": str(e), "browser_only": True}, status=400)
    except ValueError as e:
        return HttpResponseBadRequest(str(e))

    total = count_tiles(bbox, min_zoom, max_zoom)
    if not total:
        return HttpResponseBadRequest("The selected area is outside the map.")

    if PortalBasemap.objects.filter(name=name).exists():
        return HttpResponseBadRequest(f'A basemap named "{name}" already exists.')

    is_secure = isinstance(source, SecureMapService)
    skip_proxy = plan.get("skip_proxy") is True
    if skip_proxy and not request.user.is_staff:
        return JsonResponse({"error": "Only staff can skip the proxy."}, status=403)
    skip_proxy = skip_proxy and is_secure and source.use_proxy
    proxied = is_secure and source.use_proxy and not skip_proxy
    max_rate = PROXY_CAPTURE_MAX_RATE if proxied else SECURE_MAX_RATE

    rate = plan.get("max_requests_per_second")
    if rate in (None, ""):
        if proxied:
            rate = PROXY_CAPTURE_MAX_RATE
        elif is_secure:
            rate = SECURE_CAPTURE_FETCH["max_requests_per_second"]
        else:
            rate = None
    else:
        try:
            rate = int(rate)
        except (TypeError, ValueError):
            return HttpResponseBadRequest("Invalid max requests per second.")
        if not 1 <= rate <= max_rate:
            where = " for a capture through the proxy" if proxied else ""
            return HttpResponseBadRequest(
                f"Requests per second must be between 1 and {max_rate}{where}."
            )

    if (
        proxied
        and total > PROXY_CAPTURE_WARN_TILES
        and plan.get("acknowledge_proxy_load") is not True
    ):
        return JsonResponse(
            _proxy_load_warning(request.user, source, total, rate), status=409
        )
    capture = BasemapCapture.objects.create(
        name=name,
        source=None if is_secure else source,
        secure_source=source if is_secure else None,
        status=BasemapCapture.StatusChoices.PROCESSING,
        mbtiles_file=BasemapCapture.unique_output_name(name),
        max_requests_per_second=rate,
        downloaded_on_server=True,
        dask_scheduler=dask_scheduler,
        tile_size=tile_size,
        min_zoom=min_zoom,
        max_zoom=max_zoom,
        min_x=bbox[0],
        min_y=bbox[1],
        max_x=bbox[2],
        max_y=bbox[3],
        area_drawn=plan.get("area_drawn") is True,
        created_by=request.user,
        skip_proxy=skip_proxy,
    )
    if app:
        capture.apps.add(app)
    _submit_server_download(capture, source, request, resume=False)
    return _capture_response(capture, total)


@sensitive_variables("templates", "headers", "layer")
def _submit_server_download(capture, source, request, resume=False):
    """
    Start the Dask job that downloads a capture's tiles, from the plan stored on it.
    """
    rate = capture.max_requests_per_second
    if capture.uses_proxy:
        rate = min(rate or PROXY_CAPTURE_MAX_RATE, PROXY_CAPTURE_MAX_RATE)
    concurrency = _concurrency_for(rate)

    try:
        layer = _capture_layer(
            request, capture, _credential_user(capture, request.user), rate
        )
        job = run_basemap_task(
            fetch_and_build_mbtiles,
            capture.pk,
            [layer],
            [capture.min_x, capture.min_y, capture.max_x, capture.max_y],
            capture.min_zoom,
            capture.max_zoom,
            capture.tile_size,
            capture.name,
            source.name,
            capture.mbtiles_file.path,
            name=f"Download basemap capture {capture.pk}",
            user=request.user,
            result_path=capture.result_path,
            non_dask_result_handler=capture.apply_build_result,
            dask_scheduler=capture.dask_scheduler,
            progress_path=capture.progress_path,
            concurrency=concurrency,
            cancel_path=capture.cancel_path,
            resume=resume,
        )
    except Exception as e:
        log.exception("Could not start server download for capture %s", capture.pk)
        BasemapCapture.objects.filter(pk=capture.pk).update(
            status=BasemapCapture.StatusChoices.FAILED, error_message=str(e)
        )
        job = None

    if job:
        BasemapCapture.objects.filter(pk=capture.pk).update(job=job)
    capture.refresh_from_db()


@staff_member_required
@require_POST
def capture_cancel(request, capture_id):
    """Stop a capture that is processing on a dask worker."""
    try:
        capture = BasemapCapture.objects.get(pk=capture_id)
    except BasemapCapture.DoesNotExist:
        return HttpResponse("Capture not found.", status=404)

    if not capture.job_id:
        return HttpResponseBadRequest(
            "Only captures processing on Dask can be cancelled."
        )
    if not capture.cancel(request.user):
        return JsonResponse(
            {
                "error": f"The capture has already finished ({capture.get_status_display()}).",
                "status": capture.status,
            },
            status=409,
        )
    return JsonResponse({"id": capture.pk, "status": capture.status})


@login_required
def capture_tile(request, capture_id, z, x, y):
    """Retrieve a tile for a basemap capture."""
    try:
        capture = BasemapCapture.objects.get(
            pk=capture_id, status=BasemapCapture.StatusChoices.READY
        )
    except BasemapCapture.DoesNotExist:
        return HttpResponse("Capture not found or not ready.", status=404)

    if not can_view_basemap(request.user, capture):
        return HttpResponse(
            "You do not have permission to view this capture.", status=403
        )

    tile = capture.get_tile(z, x, y)
    if tile is None:
        return HttpResponse(status=204)

    return HttpResponse(tile, content_type=capture.tile_content_type)


@staff_member_required
@require_POST
def capture_restart(request, capture_id):
    """
    Run a cancelled or failed server capture again with its original plan. A failed
    run that kept its partial MBTiles file continues from the tiles it already has.
    """
    try:
        capture = BasemapCapture.objects.select_related("source", "secure_source").get(
            pk=capture_id
        )
    except BasemapCapture.DoesNotExist:
        return HttpResponse("Capture not found.", status=404)

    problem = capture.restart_problem()
    if problem:
        return HttpResponseBadRequest(problem)

    source = capture.source or capture.secure_source
    try:
        source_tile_templates(source, _credential_user(capture, request.user))
    except (BrowserOnlySource, ValueError) as e:
        return HttpResponseBadRequest(str(e))

    resume = capture.can_resume()
    fields = {
        "status": BasemapCapture.StatusChoices.PROCESSING,
        "error_message": "",
        "job": None,
    }
    if not resume:
        # A fresh run gets its own files: a cancelled task may still be shutting down,
        # and one cancelled while queued never removes its cancel flag.
        fields["mbtiles_file"] = capture.unique_output_name(capture.name)

    # Only claim it if it's still in the state we checked: if there is more than one restart,
    # the database lets just one of these updates match, and the other gets a 409
    claimed = BasemapCapture.objects.filter(
        pk=capture.pk, status=capture.status
    ).update(**fields)
    if not claimed:
        return JsonResponse(
            {"error": "The capture changed while restarting. Refresh and try again."},
            status=409,
        )

    capture.refresh_from_db()
    if resume:
        # Clear out any left over files from the last run before starting a new one
        remove_files(capture.result_path, capture.progress_path, capture.cancel_path)
    _submit_server_download(capture, source, request, resume=resume)

    total = count_tiles(
        [capture.min_x, capture.min_y, capture.max_x, capture.max_y],
        capture.min_zoom,
        capture.max_zoom,
    )
    return _capture_response(capture, total)


# csrf_exempt is used here because Dask workers don't get authenticated
@csrf_exempt
@require_POST
@sensitive_variables("templates", "headers")
def capture_credentials(request):
    """
    Give a Dask worker the tile URLs and request headers for the capture it is
    downloading. Asking again later gets fresh credentials, e.g. a refreshed OAuth2 token.
    """
    capture, user, error = _capture_from_token(request)
    if error:
        return error
    if capture.secure_source is None:
        return JsonResponse(
            {"error": "No secure source available for this capture."}, status=409
        )

    if capture.uses_proxy:
        return JsonResponse(
            {"error": "This capture downloads through the Tethys proxy."}, status=409
        )

    try:
        templates, headers = source_tile_templates(capture.secure_source, user)
    except ValueError as e:
        return JsonResponse({"error": str(e)}, status=409)

    response = JsonResponse({"urls": templates, "headers": headers})
    response["Cache-Control"] = "no-store"
    return response


@sensitive_variables("templates", "headers", "url")
def capture_tile_proxy(request, z, x, y):
    """
    Download one tile of a proxied Secure Map Service capture for its Dask worker.
    """
    capture, user, error = _capture_from_token(request)
    if error:
        return error
    if not capture.uses_proxy:
        return JsonResponse(
            {"error": "This capture doesn't download through the proxy."}, status=409
        )

    bbox = [capture.min_x, capture.min_y, capture.max_x, capture.max_y]
    in_capture = capture.min_zoom <= z <= capture.max_zoom and any(
        min_x <= x <= max_x and min_y <= y <= max_y
        for _, min_x, max_x, min_y, max_y in tile_ranges(bbox, z, z)
    )
    if not in_capture:
        return JsonResponse(
            {"error": "That tile isn't part of this capture."}, status=400
        )

    service = capture.secure_source
    try:
        templates, headers = source_tile_templates(service, user)
    except ValueError as e:  # includes BrowserOnlySource
        return JsonResponse({"error": str(e)}, status=409)
    url = fill_tile_url(templates, z, x, y)

    connection_timeout = (
        service.connection_timeout if service.connection_timeout is not None else 10
    )
    read_timeout = service.read_timeout if service.read_timeout is not None else 30
    try:
        upstream_response = requests.get(
            url,
            headers=headers,
            timeout=(connection_timeout, read_timeout),
            allow_redirects=False,
        )
    except requests.Timeout:
        log.error(f'Capture {capture.pk}: request to "{service.name}" timed out.')
        return HttpResponse("The map service timed out.", status=504)
    except requests.RequestException as e:
        log.error(
            f'Capture {capture.pk}: request to "{service.name}" failed: {type(e).__name__}'
        )
        return HttpResponse("The map service request failed.", status=502)

    content_type = upstream_response.headers.get(
        "Content-Type", "application/octet-stream"
    )
    body = upstream_response.content
    if upstream_response.status_code != 200:
        secrets = [
            part
            for value in headers.values()
            for part in (value, value.split(" ", 1)[-1])
        ]
        body = _scrub(upstream_response.text[:2000], url, secrets).encode()
        log.error(
            f'Capture {capture.pk}: "{service.name}" answered HTTP {upstream_response.status_code}.'
        )
    response = HttpResponse(
        body, status=upstream_response.status_code, content_type=content_type
    )
    for header in ("Retry-After", "X-RateLimit-Remaining", "X-RateLimit-Reset"):
        if header in upstream_response.headers:
            response[header] = upstream_response.headers[header]
    response["Cache-Control"] = "no-store"
    return response
