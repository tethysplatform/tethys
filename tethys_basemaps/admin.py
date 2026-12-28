"""
********************************************************************************
* Name: admin.py
* Author: Jacob Johnson
* Created On: 2026
* Copyright: (c) Aquaveo 2026
********************************************************************************
"""

from pathlib import Path

from django.conf import settings
from django.contrib import admin, messages
from django.db import transaction
from django.db.models import JSONField
from django.http import HttpResponseRedirect
from django.urls import reverse

from tethys_basemaps.forms import (
    BasemapCaptureForm,
    BasemapImageForm,
    BasemapImageSourceForm,
)
from tethys_basemaps.models import (
    PortalBasemapSource,
    BasemapCapture,
    BasemapImage,
    BasemapImageSource,
)
from tethys_basemaps.tasks import count_tiles
from tethys_basemaps.utilities import refresh_processing_basemaps
from tethys_gizmos.gizmo_options import MapView, MVView, MVDraw
from tethys_portal.dependencies import vendor_static_dependencies
from tethys_portal.optional_dependencies import has_module, optional_import
from tethys_services.models import SecureMapService

BROWSER_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".webp"}
OPENLAYERS = vendor_static_dependencies["openlayers"]

JSONEditorWidget = optional_import(
    "JSONEditorWidget", from_module="django_json_widget.widgets"
)


def _format_secure_service_as_basemap(service):
    """Format a SecureMapService as a basemap entry for a MapView gizmo."""
    return {
        "WMS": {
            "control_label": service.name,
            "url": service._generate_request(),
        }
    }


@admin.register(PortalBasemapSource)
class PortalBasemapSourceAdmin(admin.ModelAdmin):
    list_display = ("name", "basemap_type")
    search_fields = ("name", "basemap_type")
    fields = ("name", "basemap_type", "options")
    if has_module("django_json_widget"):
        formfield_overrides = {
            JSONField: {"widget": JSONEditorWidget},
        }


class BasemapImageSourceInline(admin.TabularInline):
    model = BasemapImageSource
    form = BasemapImageSourceForm
    fields = ("source_file", "order", "georeference")
    extra = 0
    min_num = 1

    def get_formset(self, request, obj=None, **kwargs):
        # Django doesn't pass validate_min on from the inline, and without it
        # every image could be deleted, leaving nothing to build the mosaic from
        kwargs.setdefault("validate_min", True)
        return super().get_formset(request, obj, **kwargs)


@admin.register(BasemapImage)
class BasemapImageAdmin(admin.ModelAdmin):
    form = BasemapImageForm
    inlines = (BasemapImageSourceInline,)
    change_form_template = "tethys_basemaps/admin/basemap_image_change_form.html"
    list_display = ("name", "status")
    list_filter = ("status",)
    search_fields = ("name",)
    fields = (
        "name",
        "attribution",
        "dask_scheduler",
        "status",
        "error_message",
    )
    readonly_fields = ("status", "error_message")

    class Media:
        css = {
            "all": (
                OPENLAYERS.get_custom_version_url(
                    url_type="css", version=OPENLAYERS.version
                ),
            )
        }
        js = (
            OPENLAYERS.get_custom_version_url(
                url_type="js", version=OPENLAYERS.version
            ),
        )

    def _check_for_imagery_packages(self):
        return has_module("rasterio") and has_module("large_image_source_rasterio")

    def _images_changes(self, formsets):
        for formset in formsets:
            if formset.model is not BasemapImageSource:
                continue
            if formset.deleted_objects:
                return True
            for row in formset.forms:
                if row in formset.forms:
                    if row in formset.deleted_forms:
                        continue
                    if row.needs_regeneration:
                        return True
        return False

    def save_related(self, request, form, formsets, change):
        # The images are saved with the inlines, so the mosaic is built after them
        super().save_related(request, form, formsets, change)
        obj = form.instance
        restart = change and obj.status in (
            BasemapImage.StatusChoices.CANCELLED,
            BasemapImage.StatusChoices.FAILED,
        )
        if not (self._images_changes(formsets) or restart):
            return

        dask_scheduler = form.cleaned_data.get("dask_scheduler")
        limit = settings.BASEMAP_INLINE_MAX_PIXELS
        if dask_scheduler is None and obj.get_largest_source_pixel_amount() > limit:
            BasemapImage.objects.filter(pk=obj.pk).update(
                status=BasemapImage.StatusChoices.FAILED,
                error_message="This image is too large to build during a save. "
                "Choose a Dask scheduler and save again.",
            )
            obj.refresh_from_db()
            self.message_user(
                request,
                "The image is too large to build without Dask. Choose a Dask scheduler and save again.",
                level=messages.ERROR,
            )
            return
        try:
            obj.start_generation(request.user, request, dask_scheduler)
        except Exception:
            # Refresh the object from the database to get the latest status and error message set in start_generation
            obj.refresh_from_db()
            self.message_user(
                request,
                "There was an error processing the uploaded image. See its error message for more details.",
                level=messages.ERROR,
            )
            return
        if obj.status == BasemapImage.StatusChoices.PROCESSING:
            request._submitted_image = obj
            if dask_scheduler is not None:
                transaction.on_commit(
                    lambda: self._report_failed_submission(request, obj)
                )

    def _report_failed_submission(self, request, obj):
        """Tell the user if the image couldn't be submitted to Dask."""
        if obj.status == BasemapImage.StatusChoices.FAILED:
            self.message_user(
                request,
                "The image was saved, but could not be submitted to Dask. "
                "See its error message for more details.",
                level=messages.ERROR,
            )

    def response_add(self, request, obj, post_url_continue=None):
        response = super().response_add(request, obj, post_url_continue)
        return self._stay_while_processing(request, obj, response)

    def response_change(self, request, obj):
        response = super().response_change(request, obj)
        return self._stay_while_processing(request, obj, response)

    def _stay_while_processing(self, request, obj, response):
        """If the image is still processing, redirect back to its change page."""
        if (
            obj.status == BasemapImage.StatusChoices.PROCESSING
            and isinstance(response, HttpResponseRedirect)
            and "_addanother" not in request.POST
        ):
            response["Location"] = reverse(
                "admin:tethys_basemaps_basemapimage_change", args=[obj.pk]
            )
        return response

    def message_user(self, request, message, level=messages.INFO, *args, **kwargs):
        from django.utils.html import format_html

        send = super().message_user
        image = getattr(request, "_submitted_image", None)
        if image is None or level != messages.SUCCESS:
            send(request, message, level, *args, **kwargs)
            return

        def send_if_submitted():
            if image.status != BasemapImage.StatusChoices.FAILED:
                note = format_html("{} It is being processed.", message)
                send(request, note, level, *args, **kwargs)

        # Hold Django's "added successfully" message until the Dask submission has run
        transaction.on_commit(send_if_submitted)

    def changelist_view(self, request, extra_context=None):
        if not self._check_for_imagery_packages():
            messages.error(
                request,
                "Basemap image uploads require the optional 'rasterio' and "
                "'large_image_source_rasterio' packages. Install them to upload images.",
            )
        refresh_processing_basemaps(
            BasemapImage.objects.all(),
        )
        return super().changelist_view(request, extra_context=extra_context)

    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        if not self._check_for_imagery_packages():
            return HttpResponseRedirect(
                reverse("admin:tethys_basemaps_basemapimage_changelist")
            )

        overlay = {"sources": [], "tile_url": None, "bounds": None}
        image_urls = {"status": None, "cancel": None}
        # Check if this is an existing image object being edited
        image = self.get_object(request, object_id) if object_id else None
        if image is not None:
            status = image.refresh_status()
            if status == BasemapImage.StatusChoices.PROCESSING:
                image_urls["status"] = reverse(
                    "basemaps:basemap_status", args=[image.pk]
                )
                if image.job_id:  # only a Dask run can be stopped from here
                    image_urls["cancel"] = reverse(
                        "basemaps:image_cancel", args=[image.pk]
                    )
            for source in image.sources.all():
                entry = {
                    "id": source.pk,
                    "bounds": None,
                    "epsg": 3857,
                    "image_url": None,
                }
                if source.georeference_bounds:
                    entry["bounds"] = source.georeference_bounds
                    entry["epsg"] = source.georeference_epsg or 3857
                if (
                    source.source_file
                    and Path(source.source_file.name).suffix.lower()
                    in BROWSER_IMAGE_EXTENSIONS
                ):
                    # Use the original file to adjust its placement, not the mosaic
                    entry["image_url"] = reverse(
                        "basemaps:original_image_source", args=[source.pk]
                    )
                overlay["sources"].append(entry)

            if None not in (image.min_x, image.min_y, image.max_x, image.max_y):
                # The finished mosaic's extent, in EPSG:3857
                overlay["bounds"] = [image.min_x, image.min_y, image.max_x, image.max_y]
            if image.has_cog:
                # Shows images that browsers can't display (ex: GeoTIFF) and the white fill background
                overlay["tile_url"] = str(image.as_basemap()["XYZ"]["url"])

        extra_context = {
            **(extra_context or {}),
            "image_overlay": overlay,
            "image_urls": image_urls,
        }
        return super().changeform_view(request, object_id, form_url, extra_context)


@admin.register(BasemapCapture)
class BasemapCaptureAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "status",
    )
    search_fields = ("name",)
    change_form_template = "tethys_basemaps/admin/basemapcapture_change_form.html"
    fields = ("name", "min_zoom", "max_zoom")
    form = BasemapCaptureForm

    class Media:
        js = ("tethys_sdk/js/csrf.js",)

    def get_fields(self, request, obj=None):
        fields = list(self.fields)
        if obj is None:
            fields += ["dask_scheduler", "max_requests_per_second", "skip_proxy"]
        else:
            fields += ["status"]
            if obj.error_message:
                fields += ["error_message"]
            if obj.dask_scheduler is not None:
                fields += ["dask_scheduler", "rate_limit"]
            if obj.secure_source is not None and obj.secure_source.use_proxy:
                fields += ["skip_proxy"]
        return fields

    def get_readonly_fields(self, request, obj=None):
        if obj is None:
            return ()
        return (
            "min_zoom",
            "max_zoom",
            "dask_scheduler",
            "rate_limit",
            "status",
            "error_message",
            "skip_proxy",
        )

    @admin.display(description="Max requests per second")
    def rate_limit(self, obj):
        rate = obj.max_requests_per_second
        if rate is None:
            return "No limit"
        return f"{rate:g} per second"

    def _get_portal_basemaps(self):
        """Get all basemaps that a new capture can be downloaded from."""
        basemaps = [
            source.format_options()
            for source in PortalBasemapSource.objects.order_by("name")
        ]
        basemaps += [
            _format_secure_service_as_basemap(service)
            for service in SecureMapService.objects.order_by("name")
        ]
        return basemaps

    def _get_capture_basemaps(self, capture, status):
        """
        Get all the basemaps to show on a capture's admin page.
        If there should be no map, returns []
        """
        if status == BasemapCapture.StatusChoices.READY:
            return [capture.as_basemap()]

        if capture.restart_problem() is None:
            if capture.source is not None:
                return [capture.source.format_options()]
            return [_format_secure_service_as_basemap(capture.secure_source)]

        return []

    def changelist_view(self, request, extra_context=None):
        refresh_processing_basemaps(BasemapCapture.objects.all())
        return super().changelist_view(request, extra_context)

    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        capture = self.get_object(request, object_id) if object_id else None
        if object_id and capture is None:
            return super().changeform_view(request, object_id, form_url, extra_context)

        status = capture.refresh_status() if capture else None

        # Get the urls the frontend needs for getting status, cancelling the capture, and restarting it
        status_url = cancel_url = restart_url = None
        restart_info = restart_problem = None

        if status == BasemapCapture.StatusChoices.PROCESSING:
            status_url = reverse("basemaps:basemap_status", args=[capture.pk])
            if capture.job_id:  # only a Dask job can be stopped from here
                cancel_url = reverse("basemaps:capture_cancel", args=[capture.pk])
        elif capture is not None and capture.restart_problem() is None:
            restart_url = reverse("basemaps:capture_restart", args=[capture.pk])

            restart_info = {
                "status": status,
                "kept": capture.resumable_tiles(),
                "total": count_tiles(
                    [capture.min_x, capture.min_y, capture.max_x, capture.max_y],
                    capture.min_zoom,
                    capture.max_zoom,
                ),
            }
        elif (
            capture is not None
            and capture.downloaded_on_server
            and status
            in (
                BasemapCapture.StatusChoices.FAILED,
                BasemapCapture.StatusChoices.CANCELLED,
            )
        ):
            restart_problem = capture.restart_problem()

        if capture is None:
            basemaps = self._get_portal_basemaps()
            proxied_sources = list(
                SecureMapService.objects.filter(use_proxy=True).values_list(
                    "name", flat=True
                )
            )
        else:
            basemaps = self._get_capture_basemaps(capture, status)
            proxied_sources = []

        capture_map = None
        if basemaps:
            capture_map = MapView(
                height="60vh",
                width="100%",
                basemap=basemaps,
                view=MVView(projection="EPSG:4326", center=[-98.5, 39.8], zoom=4),
                draw=(
                    MVDraw(
                        controls=["Pan", "Box", "Delete"],
                        initial="Pan",
                        output_format="GeoJSON",
                    )
                    if capture is None
                    else None
                ),
            )

        capture_view = {
            "show_map": capture_map is not None,
            "extent": None,
            "restart": restart_info,
            "restart_problem": restart_problem,
        }
        if capture is not None:
            bounds = [capture.min_x, capture.min_y, capture.max_x, capture.max_y]
            if None not in bounds:
                capture_view.update(
                    extent=bounds,
                    min_zoom=capture.min_zoom,
                    max_zoom=capture.max_zoom,
                    outline=capture.area_drawn,
                )

        extra_context = {
            **(extra_context or {}),
            "capture_map": capture_map,
            "capture_view": capture_view,
            "capture_urls": {
                "upload": reverse("basemaps:capture_upload"),
                "server": reverse("basemaps:capture_server"),
                "status": status_url,
                "cancel": cancel_url,
                "restart": restart_url,
            },
            "gizmos_rendered": [],
            "proxied_sources": proxied_sources,
            "proxy_warn_tiles": settings.BASEMAP_CAPTURE_PROXY_WARN_TILES,
        }

        return super().changeform_view(request, object_id, form_url, extra_context)
