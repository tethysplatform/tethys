from unittest import mock

import pytest
from django import forms
from django.contrib import admin
from django.contrib import messages as django_messages
from django.core.files.uploadedfile import SimpleUploadedFile
from django.templatetags.static import static
from django.test import override_settings
from django.urls import reverse

from tethys_services.models import SecureMapService
from tethys_apps.admin import TethysAppAdmin
from tethys_apps.models import TethysApp
from tethys_basemaps.admin import (
    OPENLAYERS,
    BasemapCaptureAdmin,
    BasemapImageAdmin,
    _get_openlayers_url,
)
from tethys_basemaps.forms import BasemapImageSourceForm
from tethys_basemaps.models import (
    BasemapCapture,
    BasemapImage,
    BasemapImageSource,
    PortalBasemapSource,
)
from tethys_compute.models import DaskJob, DaskScheduler


@mock.patch("tethys_basemaps.admin.has_module", return_value=True)
def test__check_for_imagery_packages_not_installed(mock_has_module):
    mock_has_module.return_value = False
    image_admin = BasemapImageAdmin(BasemapImage, admin.site)
    result = image_admin._check_for_imagery_packages()
    assert result is False


@override_settings(SHOW_PUBLIC_IF_NO_TENANT_FOUND=True)
@pytest.mark.django_db
def test_admin_portal_basemap_source_list(admin_client):
    PortalBasemapSource.objects.create(name="Test Source", basemap_type="XYZ")
    response = admin_client.get("/admin/tethys_basemaps/portalbasemapsource/")
    assert response.status_code == 200
    assert b"Test Source" in response.content


@override_settings(SHOW_PUBLIC_IF_NO_TENANT_FOUND=True)
@pytest.mark.django_db
def test_admin_portal_basemap_source_add(admin_client):
    response = admin_client.get("/admin/tethys_basemaps/portalbasemapsource/add/")
    assert response.status_code == 200


@override_settings(SHOW_PUBLIC_IF_NO_TENANT_FOUND=True)
@pytest.mark.django_db
def test_admin_basemap_image_list(admin_client):
    BasemapImage.objects.create(name="Test Image")
    response = admin_client.get("/admin/tethys_basemaps/basemapimage/")
    assert response.status_code == 200
    assert b"Test Image" in response.content


@override_settings(SHOW_PUBLIC_IF_NO_TENANT_FOUND=True)
@pytest.mark.django_db
@mock.patch.object(BasemapImageAdmin, "_check_for_imagery_packages", return_value=False)
def test_admin_basemap_image_list_missing_packages(mock_check, admin_client):
    BasemapImage.objects.create(name="Test Image")
    response = admin_client.get("/admin/tethys_basemaps/basemapimage/")

    # The list still renders, with an error message on top
    assert response.status_code == 200
    assert b"Test Image" in response.content
    errors = [
        str(m)
        for m in django_messages.get_messages(response.wsgi_request)
        if m.level == django_messages.ERROR
    ]
    assert len(errors) == 1
    assert "rasterio" in errors[0]
    assert "large_image_source_rasterio" in errors[0]


@override_settings(SHOW_PUBLIC_IF_NO_TENANT_FOUND=True)
@mock.patch.object(BasemapImageAdmin, "_check_for_imagery_packages", return_value=True)
@pytest.mark.django_db
def test_admin_basemap_image_add(mock_check, admin_client):
    response = admin_client.get("/admin/tethys_basemaps/basemapimage/add/")
    assert response.status_code == 200
    assert response.context["image_overlay"] == {
        "sources": [],
        "tile_url": None,
        "bounds": None,
    }


@override_settings(STATICFILES_USE_NPM=True, STATIC_URL="/static/")
def test_openlayers_media_local():
    media = str(
        forms.Media(
            css={"all": (_get_openlayers_url("css"),)},
            js=(_get_openlayers_url("js"),),
        )
    )

    assert 'href="/static/openlayers-dist/ol.css"' in media
    assert 'src="/static/openlayers-dist/ol.js"' in media


@override_settings(STATICFILES_USE_NPM=True, STATIC_URL="/custom/prefix/static/")
def test_openlayers_media_local_custom_static_url():
    media = str(
        forms.Media(
            css={"all": (_get_openlayers_url("css"),)},
            js=(_get_openlayers_url("js"),),
        )
    )

    assert 'href="/custom/prefix/static/openlayers-dist/ol.css"' in media
    assert 'src="/custom/prefix/static/openlayers-dist/ol.js"' in media


@override_settings(STATICFILES_USE_NPM=False, STATIC_URL="/custom/prefix/static/")
def test_openlayers_media_cdn():
    media = str(
        forms.Media(
            css={"all": (_get_openlayers_url("css"),)},
            js=(_get_openlayers_url("js"),),
        )
    )

    cdn_url = f"https://cdn.jsdelivr.net/npm/openlayers-dist@{OPENLAYERS.version}"
    assert f'href="{cdn_url}/ol.css"' in media
    assert f'src="{cdn_url}/ol.js"' in media


def test_basemap_image_admin_media_uses_openlayers_urls():
    assert BasemapImageAdmin.Media.css == {"all": (_get_openlayers_url("css"),)}
    assert BasemapImageAdmin.Media.js == (_get_openlayers_url("js"),)


@override_settings(SHOW_PUBLIC_IF_NO_TENANT_FOUND=True, STATICFILES_USE_NPM=True)
@mock.patch.object(BasemapImageAdmin, "_check_for_imagery_packages", return_value=True)
@pytest.mark.django_db
def test_admin_basemap_image_offline_basemap(mock_check, admin_client):
    response = admin_client.get("/admin/tethys_basemaps/basemapimage/add/")

    assert response.status_code == 200
    assert response.context["use_offline_basemap"] is True
    image_url = static("tethys_basemaps/images/natural_earth.jpg")
    assert f'data-basemap-url="{image_url}"' in response.content.decode()


@override_settings(SHOW_PUBLIC_IF_NO_TENANT_FOUND=True, STATICFILES_USE_NPM=False)
@mock.patch.object(BasemapImageAdmin, "_check_for_imagery_packages", return_value=True)
@pytest.mark.django_db
def test_admin_basemap_image_online_basemap(mock_check, admin_client):
    response = admin_client.get("/admin/tethys_basemaps/basemapimage/add/")

    assert response.status_code == 200
    assert response.context["use_offline_basemap"] is False
    assert b"data-basemap-url" not in response.content


@override_settings(SHOW_PUBLIC_IF_NO_TENANT_FOUND=True, STATICFILES_USE_NPM=True)
@mock.patch.object(BasemapImageAdmin, "_check_for_imagery_packages", return_value=True)
@pytest.mark.django_db
def test_admin_basemap_image_use_offline_basemap_true(mock_check, admin_client):
    response = admin_client.get("/admin/tethys_basemaps/basemapimage/add/")
    assert response.context["use_offline_basemap"] is True


@override_settings(SHOW_PUBLIC_IF_NO_TENANT_FOUND=True, STATICFILES_USE_NPM=False)
@mock.patch.object(BasemapImageAdmin, "_check_for_imagery_packages", return_value=True)
@pytest.mark.django_db
def test_admin_basemap_image_use_offline_basemap_false(mock_check, admin_client):
    response = admin_client.get("/admin/tethys_basemaps/basemapimage/add/")
    assert response.context["use_offline_basemap"] is False


@override_settings(SHOW_PUBLIC_IF_NO_TENANT_FOUND=True)
@mock.patch.object(BasemapImageAdmin, "_check_for_imagery_packages", return_value=True)
@pytest.mark.django_db
def test_admin_basemap_image_change_georeference(mock_check, admin_client):
    image = BasemapImage.objects.create(name="Test Image")
    source = BasemapImageSource.objects.create(
        basemap=image, georeference_bounds=[0, 0, 1, 1]
    )
    response = admin_client.get(
        f"/admin/tethys_basemaps/basemapimage/{image.id}/change/"
    )
    assert response.status_code == 200
    assert response.context["image_overlay"]["sources"] == [
        {"id": source.pk, "bounds": [0, 0, 1, 1], "epsg": 3857, "image_url": None}
    ]


@override_settings(SHOW_PUBLIC_IF_NO_TENANT_FOUND=True)
@mock.patch.object(BasemapImageAdmin, "_check_for_imagery_packages", return_value=True)
@pytest.mark.django_db
def test_admin_basemap_image_change_generated_bounds(mock_check, admin_client):
    image = BasemapImage.objects.create(
        name="Test Image", min_x=0, min_y=0, max_x=1, max_y=1
    )
    response = admin_client.get(
        f"/admin/tethys_basemaps/basemapimage/{image.id}/change/"
    )
    assert response.status_code == 200
    assert response.context["image_overlay"] == {
        "sources": [],
        "tile_url": None,
        "bounds": [0, 0, 1, 1],
    }


@override_settings(SHOW_PUBLIC_IF_NO_TENANT_FOUND=True)
@mock.patch.object(BasemapImageAdmin, "_check_for_imagery_packages", return_value=True)
@pytest.mark.django_db
def test_admin_basemap_image_change_browser_image(mock_check, admin_client):
    image = BasemapImage.objects.create(name="Test Image")
    source = BasemapImageSource.objects.create(
        basemap=image, source_file="basemaps/images/original/test/test.png"
    )
    response = admin_client.get(
        f"/admin/tethys_basemaps/basemapimage/{image.id}/change/"
    )
    assert response.status_code == 200
    assert response.context["image_overlay"]["sources"][0]["image_url"] == reverse(
        "basemaps:original_image_source", args=[source.id]
    )


@override_settings(SHOW_PUBLIC_IF_NO_TENANT_FOUND=True)
@mock.patch.object(BasemapImageAdmin, "_check_for_imagery_packages", return_value=True)
@pytest.mark.django_db
def test_admin_basemap_image_change_geotiff_ready(mock_check, admin_client):
    image = BasemapImage.objects.create(
        name="Test Image",
        status=BasemapImage.StatusChoices.READY,
        generated_file="test/path/test_generated.tif",
    )
    BasemapImageSource.objects.create(
        basemap=image, source_file="basemaps/images/original/test/test.tif"
    )
    response = admin_client.get(
        f"/admin/tethys_basemaps/basemapimage/{image.id}/change/"
    )
    assert response.status_code == 200
    overlay = response.context["image_overlay"]
    assert overlay["tile_url"].endswith("/{z}/{x}/{y}")
    assert overlay["sources"][0]["image_url"] is None


@override_settings(SHOW_PUBLIC_IF_NO_TENANT_FOUND=True)
@mock.patch.object(BasemapImageAdmin, "_check_for_imagery_packages", return_value=True)
@pytest.mark.django_db
def test_admin_basemap_image_change_processing(mock_check, admin_client, admin_user):
    job = DaskJob.objects.create(name="image job", user=admin_user)
    image = BasemapImage.objects.create(
        name="Test Image", status=BasemapImage.StatusChoices.PROCESSING, job=job
    )
    with mock.patch.object(
        BasemapImage,
        "refresh_status",
        return_value=BasemapImage.StatusChoices.PROCESSING,
    ):
        response = admin_client.get(
            f"/admin/tethys_basemaps/basemapimage/{image.id}/change/"
        )
    assert response.status_code == 200
    assert response.context["image_urls"] == {
        "status": reverse("basemaps:basemap_status", args=[image.id]),
        "cancel": reverse("basemaps:image_cancel", args=[image.id]),
    }


@override_settings(SHOW_PUBLIC_IF_NO_TENANT_FOUND=True)
@mock.patch.object(BasemapImageAdmin, "_check_for_imagery_packages", return_value=True)
@pytest.mark.django_db
def test_admin_basemap_image_save_change_while_processing(mock_check, admin_client):
    image = BasemapImage.objects.create(
        name="Test Image", status=BasemapImage.StatusChoices.PROCESSING
    )
    source = BasemapImageSource.objects.create(
        basemap=image, source_file="basemaps/images/original/test/test.png"
    )
    with mock.patch.object(BasemapImage, "start_generation"):
        response = admin_client.post(
            f"/admin/tethys_basemaps/basemapimage/{image.id}/change/",
            {
                "name": "Test Image",
                "attribution": "",
                "dask_scheduler": "",
                "sources-TOTAL_FORMS": "1",
                "sources-INITIAL_FORMS": "1",
                "sources-MIN_NUM_FORMS": "1",
                "sources-MAX_NUM_FORMS": "1000",
                "sources-0-id": str(source.pk),
                "sources-0-order": "0",
                "sources-0-georeference": "",
            },
        )
    assert response.status_code == 302
    assert response["Location"] == reverse(
        "admin:tethys_basemaps_basemapimage_change", args=[image.id]
    )


@override_settings(SHOW_PUBLIC_IF_NO_TENANT_FOUND=True)
@mock.patch.object(BasemapImageAdmin, "_check_for_imagery_packages", return_value=True)
@pytest.mark.django_db
def test_admin_basemap_image_upload_starts_generation(
    mock_check, admin_client, settings, tmp_path
):
    settings.MEDIA_ROOT = str(tmp_path)

    def start_generation(image, user, dask_scheduler=None):
        image.status = BasemapImage.StatusChoices.PROCESSING

    with (
        mock.patch.object(
            BasemapImage,
            "start_generation",
            autospec=True,
            side_effect=start_generation,
        ) as mock_start,
        mock.patch.object(
            BasemapImageSourceForm,
            "clean_source_file",
            lambda form: form.cleaned_data["source_file"],
        ),
    ):
        response = admin_client.post(
            "/admin/tethys_basemaps/basemapimage/add/",
            {
                "name": "Test Image",
                "dask_scheduler": "",
                "sources-TOTAL_FORMS": "1",
                "sources-INITIAL_FORMS": "0",
                "sources-MIN_NUM_FORMS": "1",
                "sources-MAX_NUM_FORMS": "1000",
                "sources-0-source_file": SimpleUploadedFile("test.png", b"image bytes"),
                "sources-0-order": "0",
                "sources-0-georeference": "",
            },
            follow=True,
        )
    assert response.status_code == 200
    mock_start.assert_called_once()
    assert b"It is being processed." in response.content


@override_settings(SHOW_PUBLIC_IF_NO_TENANT_FOUND=True)
@mock.patch.object(BasemapImageAdmin, "_check_for_imagery_packages", return_value=True)
@pytest.mark.django_db
def test_admin_basemap_image_upload_generation_error(
    mock_check, admin_client, settings, tmp_path
):
    settings.MEDIA_ROOT = str(tmp_path)
    with (
        mock.patch.object(
            BasemapImage, "start_generation", side_effect=Exception("Test error")
        ),
        mock.patch.object(
            BasemapImageSourceForm,
            "clean_source_file",
            lambda form: form.cleaned_data["source_file"],
        ),
    ):
        response = admin_client.post(
            "/admin/tethys_basemaps/basemapimage/add/",
            {
                "name": "Test Image",
                "dask_scheduler": "",
                "sources-TOTAL_FORMS": "1",
                "sources-INITIAL_FORMS": "0",
                "sources-MIN_NUM_FORMS": "1",
                "sources-MAX_NUM_FORMS": "1000",
                "sources-0-source_file": SimpleUploadedFile("test.png", b"image bytes"),
                "sources-0-order": "0",
                "sources-0-georeference": "",
            },
            follow=True,
        )
    assert response.status_code == 200
    assert b"There was an error processing the uploaded image." in response.content


@override_settings(SHOW_PUBLIC_IF_NO_TENANT_FOUND=True)
@mock.patch.object(BasemapImageAdmin, "_check_for_imagery_packages", return_value=True)
@pytest.mark.django_db
def test_admin_basemap_image_upload_too_large_without_dask(
    mock_check, admin_client, settings, tmp_path
):
    settings.MEDIA_ROOT = str(tmp_path)
    settings.BASEMAP_INLINE_MAX_PIXELS = 100
    with (
        mock.patch.object(BasemapImage, "start_generation") as mock_start,
        mock.patch.object(
            BasemapImage, "get_largest_source_pixel_amount", return_value=101
        ),
        mock.patch.object(
            BasemapImageSourceForm,
            "clean_source_file",
            lambda form: form.cleaned_data["source_file"],
        ),
    ):
        response = admin_client.post(
            "/admin/tethys_basemaps/basemapimage/add/",
            {
                "name": "Test Image",
                "dask_scheduler": "",
                "sources-TOTAL_FORMS": "1",
                "sources-INITIAL_FORMS": "0",
                "sources-MIN_NUM_FORMS": "1",
                "sources-MAX_NUM_FORMS": "1000",
                "sources-0-source_file": SimpleUploadedFile("test.png", b"image bytes"),
                "sources-0-order": "0",
                "sources-0-georeference": "",
            },
            follow=True,
        )
    assert response.status_code == 200
    mock_start.assert_not_called()
    assert b"The image is too large to build without Dask." in response.content
    image = BasemapImage.objects.get(name="Test Image")
    assert image.status == BasemapImage.StatusChoices.FAILED
    assert image.error_message.startswith("This image is too large to build")


@override_settings(SHOW_PUBLIC_IF_NO_TENANT_FOUND=True)
@pytest.mark.django_db
def test_admin_basemap_capture_list(admin_client):
    BasemapCapture.objects.create(name="Test Capture", min_zoom=0, max_zoom=5)
    response = admin_client.get("/admin/tethys_basemaps/basemapcapture/")
    assert response.status_code == 200
    assert b"Test Capture" in response.content


@override_settings(SHOW_PUBLIC_IF_NO_TENANT_FOUND=True)
@pytest.mark.django_db
def test_admin_basemap_capture_add(admin_client):
    PortalBasemapSource.objects.create(
        name="Test Source",
        basemap_type="XYZ",
        options={"url": "https://tile.example.com/{z}/{x}/{y}.png"},
    )
    response = admin_client.get("/admin/tethys_basemaps/basemapcapture/add/")
    assert response.status_code == 200
    assert response.context["capture_map"]["basemap"] == [
        {
            "XYZ": {
                "url": "https://tile.example.com/{z}/{x}/{y}.png",
                "control_label": "Test Source",
            }
        }
    ]
    urls = response.context["capture_urls"]
    assert urls["upload"] == reverse("basemaps:capture_upload")
    assert urls["server"] == reverse("basemaps:capture_server")
    assert urls["status"] is None
    assert urls["cancel"] is None
    assert urls["restart"] is None


@override_settings(SHOW_PUBLIC_IF_NO_TENANT_FOUND=True)
@pytest.mark.django_db
def test_admin_basemap_capture_change_processing(admin_client):
    capture = BasemapCapture.objects.create(
        name="Test Capture",
        min_zoom=0,
        max_zoom=5,
        status=BasemapCapture.StatusChoices.PROCESSING,
    )
    with mock.patch.object(
        BasemapCapture,
        "refresh_status",
        return_value=BasemapCapture.StatusChoices.PROCESSING,
    ):
        response = admin_client.get(
            f"/admin/tethys_basemaps/basemapcapture/{capture.id}/change/"
        )
    assert response.status_code == 200
    urls = response.context["capture_urls"]
    assert urls["status"] == reverse("basemaps:basemap_status", args=[capture.id])
    assert urls["cancel"] is None  # no Dask job
    assert urls["restart"] is None


@override_settings(SHOW_PUBLIC_IF_NO_TENANT_FOUND=True)
@pytest.mark.django_db
def test_admin_basemap_capture_change_ready(admin_client):
    capture = BasemapCapture.objects.create(
        name="Test Capture",
        min_zoom=0,
        max_zoom=5,
        status=BasemapCapture.StatusChoices.READY,
    )
    response = admin_client.get(
        f"/admin/tethys_basemaps/basemapcapture/{capture.id}/change/"
    )
    assert response.status_code == 200
    urls = response.context["capture_urls"]
    assert urls["status"] is None
    assert urls["cancel"] is None
    assert urls["restart"] is None


def test_basemap_capture_admin_get_fields_add():
    capture_admin = BasemapCaptureAdmin(BasemapCapture, admin.site)

    assert capture_admin.get_fields(None) == [
        "name",
        "min_zoom",
        "max_zoom",
        "dask_scheduler",
        "max_requests_per_second",
        "skip_proxy",
    ]


def test_basemap_capture_admin_get_fields_proxied_service():
    capture_admin = BasemapCaptureAdmin(BasemapCapture, admin.site)
    capture = BasemapCapture(name="Test Capture")
    capture.secure_source = SecureMapService(name="Secure Service", use_proxy=True)

    assert capture_admin.get_fields(None, capture)[-1] == "skip_proxy"


def test_basemap_capture_admin_get_fields_change():
    capture_admin = BasemapCaptureAdmin(BasemapCapture, admin.site)
    capture = BasemapCapture(name="Test Capture", error_message="Test error")

    assert capture_admin.get_fields(None, capture) == [
        "name",
        "min_zoom",
        "max_zoom",
        "status",
        "error_message",
    ]


def test_basemap_capture_admin_get_fields_with_scheduler():
    capture_admin = BasemapCaptureAdmin(BasemapCapture, admin.site)
    capture = BasemapCapture(
        name="Test Capture", dask_scheduler=DaskScheduler(name="Test Scheduler")
    )

    assert capture_admin.get_fields(None, capture) == [
        "name",
        "min_zoom",
        "max_zoom",
        "status",
        "dask_scheduler",
        "rate_limit",
    ]


def test_basemap_capture_admin_get_readonly_fields():
    capture_admin = BasemapCaptureAdmin(BasemapCapture, admin.site)

    assert capture_admin.get_readonly_fields(None) == ()
    assert "status" in capture_admin.get_readonly_fields(None, BasemapCapture())


def test_basemap_capture_admin_rate_limit():
    capture_admin = BasemapCaptureAdmin(BasemapCapture, admin.site)

    assert capture_admin.rate_limit(BasemapCapture()) == "No limit"
    assert (
        capture_admin.rate_limit(BasemapCapture(max_requests_per_second=50))
        == "50 per second"
    )


@override_settings(SHOW_PUBLIC_IF_NO_TENANT_FOUND=True)
@pytest.mark.django_db
def test_admin_tethys_app_basemaps_field(admin_client, test_app):
    app = TethysApp.objects.get(package="test_app")
    response = admin_client.get(f"/admin/tethys_apps/tethysapp/{app.id}/change/")
    assert response.status_code == 200
    assert b"portal_basemaps" in response.content


@pytest.mark.django_db
def test_tethys_app_basemaps_admin_save_related():
    app = TethysApp.objects.create(name="Basemap Test App", package="basemap_test_app")
    source = PortalBasemapSource.objects.create(name="Test Source", basemap_type="XYZ")
    app_admin = TethysAppAdmin(TethysApp, admin.site)
    form = mock.MagicMock(instance=app, cleaned_data={"portal_basemaps": [source]})

    app_admin.save_related(None, form, [], True)

    assert list(app.portal_basemaps.values_list("name", flat=True)) == ["Test Source"]


@override_settings(SHOW_PUBLIC_IF_NO_TENANT_FOUND=True)
@mock.patch("tethys_basemaps.admin.SecureMapService")
@pytest.mark.django_db
def test_admin_basemap_capture_add_secure_map_service(mock_sms, admin_client):
    service = mock.MagicMock()
    service.name = (
        "Secure Service"  # can't pass name= to MagicMock; that names the mock
    )
    service._generate_request.return_value = "https://secure.example.com/wms"

    mock_sms.objects.order_by.return_value = [service]
    response = admin_client.get("/admin/tethys_basemaps/basemapcapture/add/")

    assert response.status_code == 200
    assert response.context["capture_map"]["basemap"] == [
        {
            "WMS": {
                "control_label": "Secure Service",
                "url": "https://secure.example.com/wms",
            }
        }
    ]


@override_settings(SHOW_PUBLIC_IF_NO_TENANT_FOUND=True)
@mock.patch("tethys_basemaps.models.BasemapCapture.refresh_status")
@mock.patch("tethys_basemaps.admin.SecureMapService")
@pytest.mark.django_db
def test_admin_basemap_capture_edit_processing(
    mock_sms, mock_refresh_status, admin_client, admin_user
):
    job = DaskJob.objects.create(name="capture job", user=admin_user)
    capture = BasemapCapture.objects.create(
        name="Test Capture",
        status=BasemapCapture.StatusChoices.PROCESSING,
        min_zoom=5,
        max_zoom=9,
        job=job,
    )
    mock_refresh_status.return_value = BasemapCapture.StatusChoices.PROCESSING
    service = mock.MagicMock()
    service.name = (
        "Secure Service"  # can't pass name= to MagicMock; that names the mock
    )
    service._generate_request.return_value = "https://secure.example.com/wms"

    mock_sms.objects.order_by.return_value = [service]
    response = admin_client.get(
        f"/admin/tethys_basemaps/basemapcapture/{capture.id}/change/"
    )

    assert response.status_code == 200
    assert response.context["capture_map"] is None
    urls = response.context["capture_urls"]
    assert urls["status"] == reverse("basemaps:basemap_status", args=[capture.id])
    assert urls["cancel"] == reverse("basemaps:capture_cancel", args=[capture.id])
    assert urls["restart"] is None


@override_settings(SHOW_PUBLIC_IF_NO_TENANT_FOUND=True)
@mock.patch("tethys_basemaps.models.BasemapCapture.restart_problem", return_value=None)
@pytest.mark.django_db
def test_admin_basemap_capture_edit_restart(mock_restart_problem, admin_client):
    source = PortalBasemapSource.objects.create(
        name="Test Source",
        basemap_type="XYZ",
        options={"url": "https://tile.example.com/{z}/{x}/{y}.png"},
    )
    capture = BasemapCapture.objects.create(
        name="Test Capture",
        source=source,
        status=BasemapCapture.StatusChoices.CANCELLED,
        min_zoom=4,
        max_zoom=7,
        min_x=0,
        min_y=0,
        max_x=100000,
        max_y=100000,
    )
    response = admin_client.get(
        f"/admin/tethys_basemaps/basemapcapture/{capture.id}/change/"
    )

    assert response.status_code == 200
    assert response.context["capture_map"]["basemap"] == [source.format_options()]
    urls = response.context["capture_urls"]
    assert urls["status"] is None
    assert urls["cancel"] is None
    assert urls["restart"] == reverse("basemaps:capture_restart", args=[capture.id])
    assert response.context["capture_view"]["restart"]["total"] > 0


def test_images_changes_ignores_other_formsets():
    image_admin = BasemapImageAdmin(BasemapImage, admin.site)
    other = mock.Mock(
        model=BasemapCapture, deleted_objects=[mock.Mock()], forms=[], deleted_forms=[]
    )

    assert image_admin._images_changes([other]) is False


def test_images_changes_deleted_image():
    image_admin = BasemapImageAdmin(BasemapImage, admin.site)
    formset = mock.Mock(
        model=BasemapImageSource,
        deleted_objects=[mock.Mock()],
        forms=[],
        deleted_forms=[],
    )

    assert image_admin._images_changes([formset]) is True


def test_images_changes_changed_image():
    image_admin = BasemapImageAdmin(BasemapImage, admin.site)
    row = mock.Mock(needs_regeneration=True)
    formset = mock.Mock(
        model=BasemapImageSource, deleted_objects=[], forms=[row], deleted_forms=[]
    )

    assert image_admin._images_changes([formset]) is True


def test_images_changes_skips_deleted_rows():
    image_admin = BasemapImageAdmin(BasemapImage, admin.site)
    row = mock.Mock(needs_regeneration=True)
    formset = mock.Mock(
        model=BasemapImageSource, deleted_objects=[], forms=[row], deleted_forms=[row]
    )

    assert image_admin._images_changes([formset]) is False


def test_images_changes_no_changes():
    image_admin = BasemapImageAdmin(BasemapImage, admin.site)
    row = mock.Mock(needs_regeneration=False)
    formset = mock.Mock(
        model=BasemapImageSource, deleted_objects=[], forms=[row], deleted_forms=[]
    )

    assert image_admin._images_changes([formset]) is False


def test_get_capture_basemaps_secure_source():
    capture_admin = BasemapCaptureAdmin(BasemapCapture, admin.site)
    service = mock.MagicMock()
    service.name = "Secure Service"  # can't pass name= to MagicMock
    service._generate_request.return_value = "https://secure.example.com/wms"
    capture = mock.MagicMock(source=None, secure_source=service)
    capture.restart_problem.return_value = None

    result = capture_admin._get_capture_basemaps(
        capture, BasemapCapture.StatusChoices.FAILED
    )

    assert result == [
        {
            "WMS": {
                "control_label": "Secure Service",
                "url": "https://secure.example.com/wms",
            }
        }
    ]


@override_settings(SHOW_PUBLIC_IF_NO_TENANT_FOUND=True)
@pytest.mark.django_db
def test_admin_basemap_capture_change_missing(admin_client):
    response = admin_client.get("/admin/tethys_basemaps/basemapcapture/999999/change/")

    # Django's admin redirects to the admin index when the object doesn't exist
    assert response.status_code == 302


@override_settings(SHOW_PUBLIC_IF_NO_TENANT_FOUND=True)
@pytest.mark.django_db
def test_admin_basemap_capture_change_cannot_restart(admin_client):
    capture = BasemapCapture.objects.create(
        name="Test Capture",
        status=BasemapCapture.StatusChoices.FAILED,
        downloaded_on_server=True,
        min_zoom=0,
        max_zoom=5,
    )
    with mock.patch.object(
        BasemapCapture,
        "refresh_status",
        return_value=BasemapCapture.StatusChoices.FAILED,
    ):
        response = admin_client.get(
            f"/admin/tethys_basemaps/basemapcapture/{capture.id}/change/"
        )

    assert response.status_code == 200
    assert response.context["capture_urls"]["restart"] is None
    assert response.context["capture_view"]["restart_problem"] == (
        "The basemap this capture was downloaded from no longer exists."
    )
