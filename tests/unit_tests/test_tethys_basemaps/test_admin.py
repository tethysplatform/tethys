from types import SimpleNamespace
from unittest import mock

import pytest
from django.contrib import admin
from django.contrib import messages as django_messages
from django.http import HttpResponseRedirect
from django.templatetags.static import static
from django.test import override_settings
from django.urls import reverse

from tethys_services.models import SecureMapService
from tethys_apps.admin import TethysAppAdmin
from tethys_apps.models import TethysApp
from tethys_basemaps.admin import (
    BasemapCaptureAdmin,
    BasemapImageAdmin,
)
from tethys_basemaps.models import (
    BasemapCapture,
    BasemapImage,
    BasemapImageSource,
    PortalBasemapSource,
)
from tethys_compute.models import DaskJob, DaskScheduler


def make_request(post=None):
    # A plain object, not a MagicMock: message_user uses getattr(request, "_basemap_note", None)
    return SimpleNamespace(user="admin", POST=post or {})


def make_image_form(
    status=BasemapImage.StatusChoices.PENDING, dask_scheduler=None, pixels=0
):
    image = mock.MagicMock(pk=1, status=status)
    image.get_largest_source_pixel_amount.return_value = pixels
    form = mock.MagicMock(
        instance=image, cleaned_data={"dask_scheduler": dask_scheduler}
    )
    return form, image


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


@override_settings(SHOW_PUBLIC_IF_NO_TENANT_FOUND=True)
@mock.patch.object(BasemapImageAdmin, "_check_for_imagery_packages", return_value=False)
@pytest.mark.django_db
def test_admin_basemap_image_add_missing_packages(mock_check, admin_client):
    response = admin_client.get("/admin/tethys_basemaps/basemapimage/add/")

    assert response.status_code == 302
    assert response["Location"] == reverse(
        "admin:tethys_basemaps_basemapimage_changelist"
    )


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


def test_basemap_image_admin_save_related_nothing_changed():
    image_admin = BasemapImageAdmin(BasemapImage, admin.site)
    form, image = make_image_form()

    with mock.patch.object(image_admin, "_images_changes", return_value=False):
        image_admin.save_related(make_request(), form, [], change=True)

    image.start_generation.assert_not_called()


def test_basemap_image_admin_save_related_starts_generation():
    image_admin = BasemapImageAdmin(BasemapImage, admin.site)
    request = make_request()
    form, image = make_image_form()

    def start_generation(user, request, dask_scheduler):
        image.status = BasemapImage.StatusChoices.PROCESSING

    image.start_generation.side_effect = start_generation

    with mock.patch.object(image_admin, "_images_changes", return_value=True):
        image_admin.save_related(request, form, [], change=False)

    image.start_generation.assert_called_once_with("admin", request, None)


@pytest.mark.parametrize(
    "status",
    [BasemapImage.StatusChoices.FAILED, BasemapImage.StatusChoices.CANCELLED],
)
def test_basemap_image_admin_save_related_restarts(status):
    image_admin = BasemapImageAdmin(BasemapImage, admin.site)
    form, image = make_image_form(status=status)

    with mock.patch.object(image_admin, "_images_changes", return_value=False):
        image_admin.save_related(make_request(), form, [], change=True)

    image.start_generation.assert_called_once()


def test_basemap_image_admin_save_related_too_large_without_dask(settings):
    settings.BASEMAP_INLINE_MAX_PIXELS = 100
    image_admin = BasemapImageAdmin(BasemapImage, admin.site)
    form, image = make_image_form(pixels=101)

    with (
        mock.patch.object(image_admin, "_images_changes", return_value=True),
        mock.patch.object(BasemapImage, "objects") as mock_objects,
        mock.patch.object(image_admin, "message_user") as mock_message,
    ):
        image_admin.save_related(make_request(), form, [], change=False)

    image.start_generation.assert_not_called()
    mock_objects.filter.assert_called_once_with(pk=image.pk)
    update_kwargs = mock_objects.filter.return_value.update.call_args.kwargs
    assert update_kwargs["status"] == BasemapImage.StatusChoices.FAILED
    assert update_kwargs["error_message"].startswith("This image is too large to build")
    assert "too large to build without Dask" in mock_message.call_args.args[1]
    assert mock_message.call_args.kwargs["level"] == django_messages.ERROR


def test_basemap_image_admin_save_related_too_large_with_dask(settings):
    settings.BASEMAP_INLINE_MAX_PIXELS = 100
    image_admin = BasemapImageAdmin(BasemapImage, admin.site)
    scheduler = mock.MagicMock()
    form, image = make_image_form(pixels=101, dask_scheduler=scheduler)

    with mock.patch.object(image_admin, "_images_changes", return_value=True):
        image_admin.save_related(make_request(), form, [], change=False)

    image.start_generation.assert_called_once()
    assert image.start_generation.call_args.args[2] is scheduler


def test_basemap_image_admin_save_related_generation_error():
    image_admin = BasemapImageAdmin(BasemapImage, admin.site)
    form, image = make_image_form()
    image.start_generation.side_effect = Exception("Test error")

    with (
        mock.patch.object(image_admin, "_images_changes", return_value=True),
        mock.patch.object(image_admin, "message_user") as mock_message,
    ):
        image_admin.save_related(make_request(), form, [], change=False)

    image.refresh_from_db.assert_called_once()
    assert "There was an error processing the uploaded image." in (
        mock_message.call_args.args[1]
    )
    assert mock_message.call_args.kwargs["level"] == django_messages.ERROR


@pytest.mark.django_db
def test_basemap_image_admin_save_related_dask_submission_failed(
    django_capture_on_commit_callbacks,
):
    image_admin = BasemapImageAdmin(BasemapImage, admin.site)
    form, image = make_image_form(
        status=BasemapImage.StatusChoices.PROCESSING, dask_scheduler=mock.MagicMock()
    )

    with (
        mock.patch.object(image_admin, "_images_changes", return_value=True),
        mock.patch.object(image_admin, "message_user") as mock_message,
        django_capture_on_commit_callbacks(execute=True),
    ):
        image_admin.save_related(make_request(), form, [], change=False)
        mock_message.assert_not_called()
        # The submission to Dask runs on commit, and fails
        image.status = BasemapImage.StatusChoices.FAILED

    mock_message.assert_called_once()
    assert "could not be submitted to Dask" in mock_message.call_args.args[1]
    assert mock_message.call_args.kwargs["level"] == django_messages.ERROR


def test_basemap_image_admin_stay_while_processing_redirects_to_change_page():
    image_admin = BasemapImageAdmin(BasemapImage, admin.site)
    image = mock.MagicMock(pk=1, status=BasemapImage.StatusChoices.PROCESSING)

    response = image_admin._stay_while_processing(
        make_request(), image, HttpResponseRedirect("/somewhere/")
    )

    assert response["Location"] == reverse(
        "admin:tethys_basemaps_basemapimage_change", args=[1]
    )


def test_basemap_image_admin_stay_while_processing_add_another():
    image_admin = BasemapImageAdmin(BasemapImage, admin.site)
    image = mock.MagicMock(pk=1, status=BasemapImage.StatusChoices.PROCESSING)

    response = image_admin._stay_while_processing(
        make_request({"_addanother": "1"}), image, HttpResponseRedirect("/somewhere/")
    )

    assert response["Location"] == "/somewhere/"


def test_basemap_image_admin_stay_while_processing_not_processing():
    image_admin = BasemapImageAdmin(BasemapImage, admin.site)
    image = mock.MagicMock(pk=1, status=BasemapImage.StatusChoices.READY)

    response = image_admin._stay_while_processing(
        make_request(), image, HttpResponseRedirect("/somewhere/")
    )

    assert response["Location"] == "/somewhere/"


@pytest.mark.django_db
@mock.patch.object(admin.ModelAdmin, "message_user")
def test_basemap_image_admin_message_user_adds_note(
    mock_super_message, django_capture_on_commit_callbacks
):
    image_admin = BasemapImageAdmin(BasemapImage, admin.site)
    request = make_request()
    request._submitted_image = mock.MagicMock(
        status=BasemapImage.StatusChoices.PROCESSING
    )

    with django_capture_on_commit_callbacks(execute=True):
        image_admin.message_user(request, "Added.", level=django_messages.SUCCESS)
        # Held until the commit, when the Dask submission runs
        mock_super_message.assert_not_called()

    _, message, level = mock_super_message.call_args.args
    assert str(message) == "Added. It is being processed."
    assert level == django_messages.SUCCESS


@mock.patch.object(admin.ModelAdmin, "message_user")
def test_basemap_image_admin_message_user_without_note(mock_super_message):
    image_admin = BasemapImageAdmin(BasemapImage, admin.site)

    image_admin.message_user(make_request(), "Hello", level=django_messages.INFO)

    _, message, level = mock_super_message.call_args.args
    assert message == "Hello"
    assert level == django_messages.INFO


@mock.patch.object(admin.ModelAdmin, "message_user")
def test_basemap_image_admin_message_user_note_ignored_for_errors(mock_super_message):
    image_admin = BasemapImageAdmin(BasemapImage, admin.site)
    request = make_request()
    request._submitted_image = mock.MagicMock(
        status=BasemapImage.StatusChoices.PROCESSING
    )
    image_admin.message_user(request, "Failed.", level=django_messages.ERROR)

    _, message, level = mock_super_message.call_args.args
    assert message == "Failed."
    assert level == django_messages.ERROR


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


@mock.patch.object(BasemapImageAdmin, "_stay_while_processing")
@mock.patch.object(admin.ModelAdmin, "response_add")
def test_basemap_image_admin_response_add(mock_super_response, mock_stay):
    image_admin = BasemapImageAdmin(BasemapImage, admin.site)
    request = make_request()
    image = mock.MagicMock()

    result = image_admin.response_add(request, image)

    mock_super_response.assert_called_once_with(request, image, None)
    mock_stay.assert_called_once_with(request, image, mock_super_response.return_value)
    assert result is mock_stay.return_value


@mock.patch.object(BasemapImageAdmin, "_stay_while_processing")
@mock.patch.object(admin.ModelAdmin, "response_change")
def test_basemap_image_admin_response_change(mock_super_response, mock_stay):
    image_admin = BasemapImageAdmin(BasemapImage, admin.site)
    request = make_request()
    image = mock.MagicMock()

    result = image_admin.response_change(request, image)

    mock_super_response.assert_called_once_with(request, image)
    mock_stay.assert_called_once_with(request, image, mock_super_response.return_value)
    assert result is mock_stay.return_value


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
