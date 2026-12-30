import io
import json
from unittest import mock

import pytest
import requests
from django.core import signing
from large_image.exceptions import TileSourceXYZRangeError
from rasterio.enums import ColorInterp

from tethys_basemaps import views
from tethys_basemaps.capture_sources import BrowserOnlySource
from tethys_basemaps.models import (
    BasemapCapture,
    BasemapImage,
    BasemapImageSource,
    PortalBasemap,
)
from tethys_basemaps.permissions import CAPTURE_PERMISSION
from tethys_compute.models import DaskScheduler
from tethys_services.models import SecureMapService

UPLOAD_POST = {
    "index": json.dumps([[0, 0, 0, 10]]),
    "bbox": "0,0,1,1",
    "name": "Test Capture",
    "source": "",
}

SERVER_PLAN = {
    "name": "Test Capture",
    "source": "Test Source",
    "bbox": [0, 0, 1, 1],
    "min_zoom": 0,
    "max_zoom": 1,
    "tile_size": 256,
    "dask_scheduler": 1,
}

WMS_TEMPLATE = "https://secure.example.com/wms?api_key=supersecretkey&BBOX={bbox}"


@mock.patch("tethys_basemaps.views._tile_style", return_value={"bands": [1]})
@mock.patch("large_image_source_rasterio.open")
def test_open_tile_source_with_style(mock_rio_open, mock_tile_style):
    views._open_tile_source.cache_clear()

    result = views._open_tile_source("/data/test.tif", 1.0)

    mock_rio_open.assert_called_once_with(
        "/data/test.tif",
        projection="EPSG:3857",
        encoding="PNG",
        style=json.dumps({"bands": [1]}),
    )
    assert result == mock_rio_open.return_value


@mock.patch("tethys_basemaps.views._tile_style", return_value=None)
@mock.patch("large_image_source_rasterio.open")
def test_open_tile_source_no_style(mock_rio_open, mock_tile_style):
    views._open_tile_source.cache_clear()

    views._open_tile_source("/data/test.tif", 1.0)

    mock_rio_open.assert_called_once_with(
        "/data/test.tif", projection="EPSG:3857", encoding="PNG"
    )


@mock.patch("tethys_basemaps.views._open_tile_source")
@mock.patch("tethys_basemaps.views.os.path.getmtime", return_value=123.0)
def test_get_tile_source(mock_getmtime, mock_open_tile_source):
    result = views._get_tile_source("/data/test.tif")

    mock_open_tile_source.assert_called_once_with("/data/test.tif", 123.0)
    assert result == mock_open_tile_source.return_value


@mock.patch("rasterio.open")
def test_tile_style(mock_rasterio_open):
    mock_dataset = mock_rasterio_open.return_value.__enter__.return_value
    mock_dataset.colorinterp = [
        ColorInterp.red,
        ColorInterp.green,
        ColorInterp.blue,
        ColorInterp.alpha,
    ]

    result = views._tile_style("/data/test.tif")

    assert result == {
        "bands": [
            {"band": 1, "palette": "#f00", "min": 0, "max": 255},
            {"band": 2, "palette": "#0f0", "min": 0, "max": 255},
            {"band": 3, "palette": "#00f", "min": 0, "max": 255},
            {
                "band": 4,
                "palette": ["#ffffff00", "#ffffffff"],
                "min": 0,
                "max": 255,
                "composite": "multiply",
            },
        ]
    }


@mock.patch("rasterio.open")
def test_tile_style_no_color_bands(mock_rasterio_open):
    mock_dataset = mock_rasterio_open.return_value.__enter__.return_value
    mock_dataset.colorinterp = [ColorInterp.gray]

    assert views._tile_style("/data/test.tif") is None


def _proxy_tile_path():
    path = views.reverse("basemaps:capture_tile_proxy", kwargs={"z": 0, "x": 0, "y": 0})
    return path[: -len("0/0/0")] + "{z}/{x}/{y}"


@mock.patch(
    "tethys_basemaps.views.source_tile_templates",
    return_value=(["https://test/{z}/{x}/{y}"], {}),
)
def test_capture_layer(mock_templates):
    capture = mock.MagicMock(secure_source=None)

    result = views._capture_layer(mock.MagicMock(), capture, mock.MagicMock(), None)

    mock_templates.assert_called_once_with(capture.source)
    assert result == {
        "basemap_type": "xyz",
        "urls": ["https://test/{z}/{x}/{y}"],
        "opacity": 1,
    }


@mock.patch(
    "tethys_basemaps.views.source_tile_templates",
    return_value=(["https://test/{z}/{x}/{y}"], {"Authorization": "Bearer t"}),
)
def test_capture_layer_headers_and_rate(mock_templates):
    capture = mock.MagicMock(secure_source=None)

    result = views._capture_layer(mock.MagicMock(), capture, mock.MagicMock(), 20)

    assert result["headers"] == {"Authorization": "Bearer t"}
    assert result["fetch"] == {"max_requests_per_second": 20}


@mock.patch("tethys_basemaps.views._capture_token", return_value="signed-token")
@mock.patch("tethys_basemaps.views.source_tile_templates")
def test_capture_layer_proxied_secure_source(mock_templates, mock_token, settings):
    settings.BASEMAP_WORKER_SERVER_URL = "http://tethys-internal:8000/"
    capture = mock.MagicMock(uses_proxy=True)
    user = mock.MagicMock()

    result = views._capture_layer(mock.MagicMock(), capture, user, 10)

    # The service's credentials never go in the layer the Dask task gets
    mock_templates.assert_not_called()
    mock_token.assert_called_once_with(capture, user)
    assert result == {
        "basemap_type": "xyz",
        "opacity": 1,
        "urls": ["http://tethys-internal:8000" + _proxy_tile_path()],
        "headers": {"Authorization": "Bearer signed-token"},
        "cancel_on_gone": True,
        "fetch": {**views.SECURE_CAPTURE_FETCH, "max_requests_per_second": 10},
    }


@mock.patch("tethys_basemaps.views.reverse", return_value="/basemaps/proxy/")
def test_capture_layer_proxied_unexpected_url(mock_reverse):
    capture = mock.MagicMock(uses_proxy=True)

    with pytest.raises(ValueError, match="Unexpected capture proxy URL shape"):
        views._capture_layer(mock.MagicMock(), capture, mock.MagicMock(), 10)


@mock.patch("tethys_basemaps.views._capture_token", return_value="signed-token")
@mock.patch("tethys_basemaps.views.source_tile_templates")
def test_capture_layer_direct_secure_source(mock_templates, mock_token, settings):
    settings.BASEMAP_WORKER_SERVER_URL = "http://tethys-internal:8000"
    capture = mock.MagicMock(uses_proxy=False)

    result = views._capture_layer(mock.MagicMock(), capture, mock.MagicMock(), 20)

    mock_templates.assert_not_called()
    assert result["credentials"] == {
        "url": "http://tethys-internal:8000"
        + views.reverse("basemaps:capture_credentials"),
        "token": "signed-token",
    }
    assert "urls" not in result and "headers" not in result
    assert result["fetch"] == {
        **views.SECURE_CAPTURE_FETCH,
        "max_requests_per_second": 20,
    }
    assert views.SECURE_CAPTURE_FETCH["max_requests_per_second"] == 50  # not changed


def test_worker_url_setting(settings):
    settings.BASEMAP_WORKER_SERVER_URL = "http://tethys-internal:8000/"
    request = mock.MagicMock()

    result = views._worker_url(request, "/basemaps/captures/credentials/")

    assert result == "http://tethys-internal:8000/basemaps/captures/credentials/"
    request.build_absolute_uri.assert_not_called()


def test_worker_url_browser_address(settings):
    settings.BASEMAP_WORKER_SERVER_URL = ""
    request = mock.MagicMock()

    result = views._worker_url(request, "/basemaps/captures/credentials/")

    request.build_absolute_uri.assert_called_once_with(
        "/basemaps/captures/credentials/"
    )
    assert result == request.build_absolute_uri.return_value


def test_credential_user():
    capture = mock.MagicMock()
    fallback = mock.MagicMock()

    assert views._credential_user(capture, fallback) == capture.created_by
    capture.created_by = None
    assert views._credential_user(capture, fallback) == fallback


def _token_request(capture_pk=1, file_name="basemaps/captures/test.mbtiles", user_pk=2):
    capture = mock.MagicMock(pk=capture_pk)
    capture.mbtiles_file.name = file_name
    token = views._capture_token(capture, mock.MagicMock(pk=user_pk))
    return mock.MagicMock(method="POST", headers={"Authorization": f"Bearer {token}"})


def _processing_capture(file_name="basemaps/captures/test.mbtiles"):
    capture = mock.MagicMock(status=BasemapCapture.StatusChoices.PROCESSING)
    capture.mbtiles_file.name = file_name
    return capture


def test_capture_token_is_signed():
    request = _token_request()
    token = request.headers["Authorization"].split(" ", 1)[1]

    claim = signing.loads(token, salt=views.CREDENTIAL_TOKEN_SALT)

    assert claim == {"capture": 1, "file": "basemaps/captures/test.mbtiles", "user": 2}
    with pytest.raises(signing.BadSignature):
        signing.loads(token, salt="some.other.salt")


@pytest.mark.parametrize("header", ["", "Bearer", "Basic abc", "Bearer not-a-token"])
def test_capture_from_token_bad_token(header):
    request = mock.MagicMock(headers={"Authorization": header} if header else {})

    capture, user, error = views._capture_from_token(request)

    assert capture is None and user is None
    assert error.status_code == 401


@mock.patch("tethys_basemaps.views.signing.loads", side_effect=signing.SignatureExpired)
def test_capture_from_token_expired(mock_loads, settings):
    settings.BASEMAP_CAPTURE_CREDENTIAL_MAX_AGE = 60

    _, _, error = views._capture_from_token(_token_request())

    assert mock_loads.call_args.kwargs["max_age"] == 60
    assert error.status_code == 401
    assert json.loads(error.content) == {"error": "Invalid or expired capture token."}


@mock.patch("tethys_basemaps.views.BasemapCapture.objects")
def test_capture_from_token_capture_missing(mock_captures):
    mock_captures.select_related.return_value.filter.return_value.first.return_value = (
        None
    )

    _, _, error = views._capture_from_token(_token_request())

    assert error.status_code == 410


@mock.patch("tethys_basemaps.views.BasemapCapture.objects")
def test_capture_from_token_run_finished(mock_captures):
    capture = _processing_capture()
    capture.status = BasemapCapture.StatusChoices.CANCELLED
    mock_captures.select_related.return_value.filter.return_value.first.return_value = (
        capture
    )

    _, _, error = views._capture_from_token(_token_request())

    assert error.status_code == 410


@mock.patch("tethys_basemaps.views.BasemapCapture.objects")
def test_capture_from_token_earlier_run(mock_captures):
    # A restart gives the capture a new file, so the old run's token stops working
    capture = _processing_capture(file_name="basemaps/captures/test_abc1234.mbtiles")
    mock_captures.select_related.return_value.filter.return_value.first.return_value = (
        capture
    )

    _, _, error = views._capture_from_token(_token_request())

    assert error.status_code == 410


@mock.patch("tethys_basemaps.views.can_capture", return_value=False)
@mock.patch("tethys_basemaps.views.get_user_model")
@mock.patch("tethys_basemaps.views.BasemapCapture.objects")
def test_capture_from_token_user_cannot_capture(
    mock_captures, mock_user_model, mock_can_capture
):
    mock_captures.select_related.return_value.filter.return_value.first.return_value = (
        _processing_capture()
    )

    _, _, error = views._capture_from_token(_token_request())

    mock_user_model.return_value.objects.filter.assert_called_once_with(pk=2)
    assert error.status_code == 403


@mock.patch("tethys_basemaps.views.can_capture", return_value=True)
@mock.patch("tethys_basemaps.views.get_user_model")
@mock.patch("tethys_basemaps.views.BasemapCapture.objects")
def test_capture_from_token_source_deleted(
    mock_captures, mock_user_model, mock_can_capture
):
    capture = _processing_capture()
    capture.source = None
    capture.secure_source = None
    mock_captures.select_related.return_value.filter.return_value.first.return_value = (
        capture
    )

    _, _, error = views._capture_from_token(_token_request())

    assert error.status_code == 409


@mock.patch("tethys_basemaps.views.can_capture", return_value=True)
@mock.patch("tethys_basemaps.views.get_user_model")
@mock.patch("tethys_basemaps.views.BasemapCapture.objects")
def test_capture_from_token(mock_captures, mock_user_model, mock_can_capture):
    capture = _processing_capture()
    mock_captures.select_related.return_value.filter.return_value.first.return_value = (
        capture
    )
    user = mock_user_model.return_value.objects.filter.return_value.first.return_value

    result = views._capture_from_token(_token_request())

    mock_captures.select_related.return_value.filter.assert_called_once_with(pk=1)
    assert result == (capture, user, None)


def test_concurrency_for(settings):
    settings.BASEMAP_CAPTURE_CONCURRENCY = 16

    assert views._concurrency_for(None) == 16
    assert views._concurrency_for(1) == 2
    assert views._concurrency_for(50) == 5
    assert views._concurrency_for(1000) == 16


@mock.patch("tethys_basemaps.views.BasemapImage.objects")
def test_image_tile_not_found(mock_images):
    mock_images.get.side_effect = BasemapImage.DoesNotExist

    response = views.image_tile(mock.MagicMock(), 1, 0, 0, 0)

    assert response.status_code == 404


@mock.patch("tethys_basemaps.views._get_tile_source")
@mock.patch("tethys_basemaps.views.BasemapImage.objects")
def test_image_tile_no_cog(mock_images, mock_get_tile_source):
    mock_images.get.return_value.has_cog = False

    response = views.image_tile(mock.MagicMock(), 1, 0, 0, 0)

    assert response.status_code == 404
    mock_get_tile_source.assert_not_called()


@mock.patch("tethys_basemaps.views._get_tile_source")
@mock.patch("tethys_basemaps.views.can_view_basemap", return_value=False)
@mock.patch("tethys_basemaps.views.BasemapImage.objects")
def test_image_tile_not_allowed(mock_images, mock_can_view, mock_get_tile_source):
    response = views.image_tile(mock.MagicMock(), 1, 0, 0, 0)

    assert response.status_code == 403
    mock_get_tile_source.assert_not_called()


@mock.patch("tethys_basemaps.views._get_tile_source")
@mock.patch("tethys_basemaps.views.BasemapImage.objects")
def test_image_tile(mock_images, mock_get_tile_source):
    mock_get_tile_source.return_value.getTile.return_value = b"tile bytes"

    response = views.image_tile(mock.MagicMock(), 1, 2, 3, 4)

    mock_get_tile_source.return_value.getTile.assert_called_once_with(3, 4, 2)
    assert response.status_code == 200
    assert response.content == b"tile bytes"
    assert response["Content-Type"] == "image/png"


@mock.patch("tethys_basemaps.views._get_tile_source")
@mock.patch("tethys_basemaps.views.BasemapImage.objects")
def test_image_tile_outside_image(mock_images, mock_get_tile_source):
    mock_get_tile_source.return_value.getTile.side_effect = TileSourceXYZRangeError()

    response = views.image_tile(mock.MagicMock(), 1, 2, 3, 4)

    assert response.status_code == 204


@mock.patch("tethys_basemaps.views._get_tile_source")
@mock.patch("tethys_basemaps.views.BasemapImage.objects")
def test_image_tile_error(mock_images, mock_get_tile_source):
    mock_get_tile_source.return_value.getTile.side_effect = Exception("Test error")

    response = views.image_tile(mock.MagicMock(), 1, 2, 3, 4)

    assert response.status_code == 500


@mock.patch("tethys_basemaps.views.BasemapImageSource.objects")
def test_original_image_source_not_found(mock_images):
    mock_images.get.side_effect = BasemapImageSource.DoesNotExist

    response = views.original_image_source(mock.MagicMock(), 1)

    assert response.status_code == 404


@mock.patch("tethys_basemaps.views.BasemapImageSource.objects")
def test_original_image_no_source_file(mock_images):
    mock_images.get.return_value.source_file = None

    response = views.original_image_source(mock.MagicMock(), 1)

    assert response.status_code == 404


@mock.patch("tethys_basemaps.views.BasemapImageSource.objects")
def test_original_image_source(mock_images):
    mock_image = mock_images.get.return_value
    mock_image.source_file.name = "basemaps/images/original/test/test.png"
    mock_image.source_file.open.return_value = io.BytesIO(b"image bytes")

    response = views.original_image_source(mock.MagicMock(), 1)

    assert response.status_code == 200
    assert response["Content-Type"] == "image/png"
    assert b"".join(response.streaming_content) == b"image bytes"


@mock.patch("tethys_basemaps.views.PortalBasemap.objects")
def test_basemap_status_not_found(mock_basemaps):
    mock_basemaps.select_related.return_value.get.side_effect = (
        PortalBasemap.DoesNotExist
    )

    response = views.basemap_status(mock.MagicMock(), 1)

    assert response.status_code == 404


@mock.patch("tethys_basemaps.views.PortalBasemap.objects")
def test_basemap_status_source(mock_basemaps):
    mock_basemap = mock_basemaps.select_related.return_value.get.return_value
    mock_basemap.basemapcapture = None
    mock_basemap.basemapimage = None

    response = views.basemap_status(mock.MagicMock(), 1)

    assert response.status_code == 404


@mock.patch("tethys_basemaps.views.PortalBasemap.objects")
def test_basemap_status_image(mock_basemaps):
    mock_basemap = mock_basemaps.select_related.return_value.get.return_value
    mock_basemap.basemapcapture = None
    mock_image = mock_basemap.basemapimage
    mock_image.pk = 1
    mock_image.error_message = ""
    mock_image.progress_path = None
    mock_image.refresh_status.return_value = "ready"

    response = views.basemap_status(mock.MagicMock(), 1)

    assert json.loads(response.content) == {"id": 1, "status": "ready", "error": ""}


@mock.patch("tethys_basemaps.views.PortalBasemap.objects")
@mock.patch("tethys_basemaps.views.can_capture")
def test_basemap_status_not_authorized(mock_can_capture, mock_basemaps):
    mock_request = mock.MagicMock()
    mock_request.user.is_staff = False
    mock_can_capture.return_value = False

    response = views.basemap_status(mock_request, 1)

    assert response.status_code == 403


@mock.patch("tethys_basemaps.views.PortalBasemap.objects")
def test_basemap_status_capture_progress(mock_basemaps, tmp_path):
    progress_path = tmp_path / "test.progress.json"
    progress_path.write_text(json.dumps({"done": 1, "total": 2}))
    mock_capture = (
        mock_basemaps.select_related.return_value.get.return_value.basemapcapture
    )
    mock_capture.pk = 1
    mock_capture.error_message = ""
    mock_capture.progress_path = str(progress_path)
    mock_capture.refresh_status.return_value = "processing"

    response = views.basemap_status(mock.MagicMock(), 1)

    assert json.loads(response.content) == {
        "id": 1,
        "status": "processing",
        "error": "",
        "done": 1,
        "total": 2,
    }


@mock.patch("tethys_basemaps.views.reverse", return_value="/test/url/")
def test_capture_response_processing(mock_reverse):
    mock_capture = mock.MagicMock(
        pk=1, status=BasemapCapture.StatusChoices.PROCESSING, error_message=""
    )
    mock_capture.name = "Test Capture"

    response = views._capture_response(mock_capture, 5)

    assert response.status_code == 202
    assert json.loads(response.content) == {
        "id": 1,
        "name": "Test Capture",
        "tiles": 5,
        "status": "processing",
        "error": "",
        "status_url": "/test/url/",
        "change_url": "/test/url/",
        "basemap_capture_list_url": "/test/url/",
    }


@mock.patch("tethys_basemaps.views.reverse", return_value="/test/url/")
def test_capture_response_ready(mock_reverse):
    mock_capture = mock.MagicMock(
        pk=1, status=BasemapCapture.StatusChoices.READY, error_message=""
    )
    mock_capture.name = "Test Capture"

    response = views._capture_response(mock_capture, 5)

    assert response.status_code == 200


def test_capture_upload_no_tiles():
    mock_request = mock.MagicMock(method="POST", FILES={}, POST=UPLOAD_POST)

    response = views.capture_upload(mock_request)

    assert response.status_code == 400
    assert response.content == b"No tiles were provided."


def test_capture_upload_invalid_bbox_value():
    mock_request = mock.MagicMock(
        method="POST",
        FILES={"tiles": mock.MagicMock(size=10)},
        POST={**UPLOAD_POST, "bbox": "a,b,c,d"},
    )

    response = views.capture_upload(mock_request)

    assert response.content == b"Invalid tile index or bbox."


def test_capture_upload_flipped_bbox():
    mock_request = mock.MagicMock(
        method="POST",
        FILES={"tiles": mock.MagicMock(size=10)},
        POST={**UPLOAD_POST, "bbox": "1,1,0,0"},
    )

    response = views.capture_upload(mock_request)

    assert response.content == b"Invalid bbox."


def test_capture_upload_empty_index():
    mock_request = mock.MagicMock(
        method="POST",
        FILES={"tiles": mock.MagicMock(size=10)},
        POST={**UPLOAD_POST, "index": "[]"},
    )

    response = views.capture_upload(mock_request)

    assert response.content == b"No tiles were provided."


def test_capture_upload_index_not_numbers():
    mock_request = mock.MagicMock(
        method="POST",
        FILES={"tiles": mock.MagicMock(size=10)},
        POST={**UPLOAD_POST, "index": json.dumps([["a", 0, 0, 10]])},
    )

    response = views.capture_upload(mock_request)

    assert response.content == b"Invalid tile index."


def test_capture_upload_index_wrong_length():
    mock_request = mock.MagicMock(
        method="POST",
        FILES={"tiles": mock.MagicMock(size=10)},
        POST={**UPLOAD_POST, "index": json.dumps([[0, 0, 0]])},
    )

    response = views.capture_upload(mock_request)

    assert response.content == b"Invalid tile index."


def test_capture_upload_index_out_of_range():
    mock_request = mock.MagicMock(
        method="POST",
        FILES={"tiles": mock.MagicMock(size=10)},
        POST={**UPLOAD_POST, "index": json.dumps([[0, 1, 0, 10]])},
    )

    response = views.capture_upload(mock_request)

    assert response.content == b"Invalid tile index."


def test_capture_upload_size_mismatch():
    mock_request = mock.MagicMock(
        method="POST", FILES={"tiles": mock.MagicMock(size=99)}, POST=UPLOAD_POST
    )

    response = views.capture_upload(mock_request)

    assert response.content == b"The tile index does not match the uploaded tiles."


def test_capture_upload_no_name():
    mock_request = mock.MagicMock(
        method="POST",
        FILES={"tiles": mock.MagicMock(size=10)},
        POST={**UPLOAD_POST, "name": "  "},
    )

    response = views.capture_upload(mock_request)

    assert response.content == b"Enter a name for the capture."


@mock.patch("tethys_basemaps.views.PortalBasemap.objects")
def test_capture_upload_name_exists(mock_basemaps):
    mock_basemaps.filter.return_value.exists.return_value = True
    mock_request = mock.MagicMock(
        method="POST", FILES={"tiles": mock.MagicMock(size=10)}, POST=UPLOAD_POST
    )

    response = views.capture_upload(mock_request)

    assert response.content == b"A basemap with this name already exists."


@mock.patch("tethys_basemaps.views._capture_response")
@mock.patch("tethys_basemaps.views.run_basemap_task", return_value=None)
@mock.patch("tethys_basemaps.views.BasemapCapture.objects")
@mock.patch(
    "tethys_basemaps.views.BasemapCapture.unique_output_name",
    return_value="basemaps/captures/test-capture.mbtiles",
)
@mock.patch("tethys_basemaps.views.default_storage")
@mock.patch("tethys_basemaps.views.PortalBasemap.objects")
def test_capture_upload(
    mock_basemaps,
    mock_storage,
    mock_unique_output_name,
    mock_captures,
    mock_run,
    mock_capture_response,
):
    mock_basemaps.filter.return_value.exists.return_value = False
    mock_storage.save.return_value = "basemaps/captures/staging/test.tiles"
    mock_storage.path.side_effect = lambda name: f"/media/{name}"
    mock_user = mock.MagicMock()
    mock_request = mock.MagicMock(
        method="POST",
        FILES={"tiles": mock.MagicMock(size=10)},
        POST=UPLOAD_POST,
        user=mock_user,
    )
    mock_capture = mock_captures.create.return_value

    response = views.capture_upload(mock_request)

    mock_captures.create.assert_called_once_with(
        name="Test Capture",
        source=None,
        secure_source=None,
        status=BasemapCapture.StatusChoices.PROCESSING,
        mbtiles_file="basemaps/captures/test-capture.mbtiles",
        min_zoom=0,
        max_zoom=0,
        min_x=0.0,
        min_y=0.0,
        max_x=1.0,
        max_y=1.0,
        area_drawn=False,
        created_by=mock_user,
    )
    mock_run.assert_called_once_with(
        views.build_mbtiles,
        mock_capture.pk,
        "/media/basemaps/captures/staging/test.tiles",
        [[0, 0, 0, 10]],
        [0.0, 0.0, 1.0, 1.0],
        "Test Capture",
        "",
        "/media/basemaps/captures/test-capture.mbtiles",
        name=f"Build basemap capture {mock_capture.pk}",
        user=mock_request.user,
        result_path=mock_capture.result_path,
        non_dask_result_handler=mock_capture.apply_build_result,
        cancel_path=mock_capture.cancel_path,
    )
    mock_captures.filter.return_value.update.assert_not_called()
    mock_capture.refresh_from_db.assert_called_once()
    mock_capture_response.assert_called_once_with(mock_capture, 1)
    assert response == mock_capture_response.return_value


@mock.patch("tethys_basemaps.views._capture_response")
@mock.patch("tethys_basemaps.views.run_basemap_task", return_value=None)
@mock.patch("tethys_basemaps.views.BasemapCapture.objects")
@mock.patch("tethys_basemaps.views.BasemapCapture.unique_output_name")
@mock.patch("tethys_basemaps.views.default_storage")
@mock.patch("tethys_basemaps.views.PortalBasemap.objects")
@mock.patch("tethys_basemaps.views.PortalBasemapSource.objects")
def test_capture_upload_portal_source(
    mock_sources,
    mock_basemaps,
    mock_storage,
    mock_unique_output_name,
    mock_captures,
    mock_run,
    mock_capture_response,
):
    mock_source = mock_sources.filter.return_value.first.return_value
    mock_basemaps.filter.return_value.exists.return_value = False
    mock_request = mock.MagicMock(
        method="POST",
        FILES={"tiles": mock.MagicMock(size=10)},
        POST={**UPLOAD_POST, "source": "Test Source"},
    )

    views.capture_upload(mock_request)

    mock_sources.filter.assert_called_once_with(name="Test Source")
    assert mock_captures.create.call_args.kwargs["source"] == mock_source
    assert mock_captures.create.call_args.kwargs["secure_source"] is None


@mock.patch("tethys_basemaps.views._capture_response")
@mock.patch("tethys_basemaps.views.run_basemap_task", return_value=None)
@mock.patch("tethys_basemaps.views.BasemapCapture.objects")
@mock.patch("tethys_basemaps.views.BasemapCapture.unique_output_name")
@mock.patch("tethys_basemaps.views.default_storage")
@mock.patch("tethys_basemaps.views.PortalBasemap.objects")
@mock.patch("tethys_basemaps.views.SecureMapService.objects")
@mock.patch("tethys_basemaps.views.PortalBasemapSource.objects")
def test_capture_upload_secure_source(
    mock_sources,
    mock_secure_services,
    mock_basemaps,
    mock_storage,
    mock_unique_output_name,
    mock_captures,
    mock_run,
    mock_capture_response,
):
    mock_sources.filter.return_value.first.return_value = None
    mock_secure = mock_secure_services.filter.return_value.first.return_value
    mock_basemaps.filter.return_value.exists.return_value = False
    mock_request = mock.MagicMock(
        method="POST",
        FILES={"tiles": mock.MagicMock(size=10)},
        POST={**UPLOAD_POST, "source": "Test Secure"},
    )

    views.capture_upload(mock_request)

    assert mock_captures.create.call_args.kwargs["source"] is None
    assert mock_captures.create.call_args.kwargs["secure_source"] == mock_secure


@mock.patch("tethys_basemaps.views._capture_response")
@mock.patch("tethys_basemaps.views.run_basemap_task")
@mock.patch("tethys_basemaps.views.BasemapCapture.objects")
@mock.patch("tethys_basemaps.views.BasemapCapture.unique_output_name")
@mock.patch("tethys_basemaps.views.default_storage")
@mock.patch("tethys_basemaps.views.PortalBasemap.objects")
def test_capture_upload_with_job(
    mock_basemaps,
    mock_storage,
    mock_unique_output_name,
    mock_captures,
    mock_run,
    mock_capture_response,
):
    mock_basemaps.filter.return_value.exists.return_value = False
    mock_request = mock.MagicMock(
        method="POST", FILES={"tiles": mock.MagicMock(size=10)}, POST=UPLOAD_POST
    )
    mock_capture = mock_captures.create.return_value

    views.capture_upload(mock_request)

    mock_captures.filter.assert_called_once_with(pk=mock_capture.pk)
    mock_captures.filter.return_value.update.assert_called_once_with(
        job=mock_run.return_value
    )


@mock.patch("tethys_basemaps.views._capture_response")
@mock.patch(
    "tethys_basemaps.views.run_basemap_task", side_effect=Exception("Test error")
)
@mock.patch("tethys_basemaps.views.BasemapCapture.objects")
@mock.patch("tethys_basemaps.views.BasemapCapture.unique_output_name")
@mock.patch("tethys_basemaps.views.default_storage")
@mock.patch("tethys_basemaps.views.PortalBasemap.objects")
def test_capture_upload_build_error(
    mock_basemaps,
    mock_storage,
    mock_unique_output_name,
    mock_captures,
    mock_run,
    mock_capture_response,
):
    mock_basemaps.filter.return_value.exists.return_value = False
    mock_request = mock.MagicMock(
        method="POST", FILES={"tiles": mock.MagicMock(size=10)}, POST=UPLOAD_POST
    )

    views.capture_upload(mock_request)

    mock_captures.filter.return_value.update.assert_called_once_with(
        status=BasemapCapture.StatusChoices.FAILED, error_message="Test error"
    )


@mock.patch("tethys_basemaps.views._get_capture_app")
@mock.patch("tethys_basemaps.views._capture_response")
@mock.patch("tethys_basemaps.views.run_basemap_task", return_value=None)
@mock.patch("tethys_basemaps.views.BasemapCapture.objects")
@mock.patch(
    "tethys_basemaps.views.BasemapCapture.unique_output_name",
    return_value="basemaps/captures/test-capture.mbtiles",
)
@mock.patch("tethys_basemaps.views.default_storage")
@mock.patch("tethys_basemaps.views.PortalBasemap.objects")
def test_capture_upload_with_capture_app(
    mock_basemaps,
    mock_storage,
    mock_unique_output_name,
    mock_captures,
    mock_run,
    mock_capture_response,
    mock_get_capture_app,
):
    mock_basemaps.filter.return_value.exists.return_value = False
    mock_storage.save.return_value = "basemaps/captures/staging/test.tiles"
    mock_storage.path.side_effect = lambda name: f"/media/{name}"
    mock_user = mock.MagicMock()
    mock_request = mock.MagicMock(
        method="POST",
        FILES={"tiles": mock.MagicMock(size=10)},
        POST=UPLOAD_POST,
        user=mock_user,
    )
    mock_capture = mock_captures.create.return_value

    mock_app = mock.MagicMock()
    mock_get_capture_app.return_value = (mock_app, None)

    response = views.capture_upload(mock_request)

    mock_captures.create.assert_called_once_with(
        name="Test Capture",
        source=None,
        secure_source=None,
        status=BasemapCapture.StatusChoices.PROCESSING,
        mbtiles_file="basemaps/captures/test-capture.mbtiles",
        min_zoom=0,
        max_zoom=0,
        min_x=0.0,
        min_y=0.0,
        max_x=1.0,
        max_y=1.0,
        area_drawn=False,
        created_by=mock_user,
    )
    mock_run.assert_called_once_with(
        views.build_mbtiles,
        mock_capture.pk,
        "/media/basemaps/captures/staging/test.tiles",
        [[0, 0, 0, 10]],
        [0.0, 0.0, 1.0, 1.0],
        "Test Capture",
        "",
        "/media/basemaps/captures/test-capture.mbtiles",
        name=f"Build basemap capture {mock_capture.pk}",
        user=mock_request.user,
        result_path=mock_capture.result_path,
        non_dask_result_handler=mock_capture.apply_build_result,
        cancel_path=mock_capture.cancel_path,
    )
    mock_captures.filter.return_value.update.assert_not_called()
    mock_capture.refresh_from_db.assert_called_once()
    mock_capture_response.assert_called_once_with(mock_capture, 1)
    mock_capture.apps.add.assert_called_once_with(mock_app)
    assert response == mock_capture_response.return_value


@mock.patch("tethys_basemaps.views._get_capture_app")
@mock.patch("tethys_basemaps.views._capture_response")
@mock.patch("tethys_basemaps.views.run_basemap_task", return_value=None)
@mock.patch("tethys_basemaps.views.BasemapCapture.objects")
@mock.patch(
    "tethys_basemaps.views.BasemapCapture.unique_output_name",
    return_value="basemaps/captures/test-capture.mbtiles",
)
@mock.patch("tethys_basemaps.views.default_storage")
@mock.patch("tethys_basemaps.views.PortalBasemap.objects")
def test_capture_upload_with_capture_app_error(
    mock_basemaps,
    mock_storage,
    mock_unique_output_name,
    mock_captures,
    mock_run,
    mock_capture_response,
    mock_get_capture_app,
):
    mock_basemaps.filter.return_value.exists.return_value = False
    mock_storage.save.return_value = "basemaps/captures/staging/test.tiles"
    mock_storage.path.side_effect = lambda name: f"/media/{name}"
    mock_user = mock.MagicMock()
    mock_request = mock.MagicMock(
        method="POST",
        FILES={"tiles": mock.MagicMock(size=10)},
        POST=UPLOAD_POST,
        user=mock_user,
    )

    mock_get_capture_app.return_value = (None, "error getting capture app")

    response = views.capture_upload(mock_request)
    assert response == mock_get_capture_app.return_value[1]


def test_capture_server_invalid_json():
    mock_request = mock.MagicMock(method="POST", body="not json")

    response = views.capture_server(mock_request)

    assert response.content == b"Invalid capture plan."


def test_capture_server_plan_not_dict():
    mock_request = mock.MagicMock(method="POST", body=json.dumps([1, 2]))

    response = views.capture_server(mock_request)

    assert response.content == b"Invalid capture plan."


def test_capture_server_no_name():
    mock_request = mock.MagicMock(
        method="POST", body=json.dumps({**SERVER_PLAN, "name": ""})
    )

    response = views.capture_server(mock_request)

    assert response.content == b"Enter a name for the capture."


def test_capture_server_invalid_zoom_value():
    mock_request = mock.MagicMock(
        method="POST", body=json.dumps({**SERVER_PLAN, "min_zoom": "a"})
    )

    response = views.capture_server(mock_request)

    assert response.content == b"Invalid bbox, zoom range or tile size."


def test_capture_server_invalid_bbox():
    mock_request = mock.MagicMock(
        method="POST", body=json.dumps({**SERVER_PLAN, "bbox": [1, 1, 0, 0]})
    )

    response = views.capture_server(mock_request)

    assert response.content == b"Invalid bbox."


def test_capture_server_invalid_zoom_range():
    mock_request = mock.MagicMock(
        method="POST", body=json.dumps({**SERVER_PLAN, "min_zoom": 5, "max_zoom": 1})
    )

    response = views.capture_server(mock_request)

    assert response.content == b"Invalid zoom range."


def test_capture_server_invalid_tile_size():
    mock_request = mock.MagicMock(
        method="POST", body=json.dumps({**SERVER_PLAN, "tile_size": 100})
    )

    response = views.capture_server(mock_request)

    assert response.content == b"Invalid tile size."


@mock.patch("tethys_basemaps.views.DaskScheduler.objects")
def test_capture_server_scheduler_not_found(mock_schedulers):
    mock_schedulers.get.side_effect = DaskScheduler.DoesNotExist
    mock_request = mock.MagicMock(method="POST", body=json.dumps(SERVER_PLAN))

    response = views.capture_server(mock_request)

    assert response.content == b"Invalid Dask scheduler."


@mock.patch("tethys_basemaps.views.DaskScheduler.objects")
def test_capture_server_scheduler_blank(mock_schedulers):
    mock_schedulers.get.side_effect = ValueError
    mock_request = mock.MagicMock(
        method="POST", body=json.dumps({**SERVER_PLAN, "dask_scheduler": ""})
    )

    response = views.capture_server(mock_request)

    assert response.content == b"Invalid Dask scheduler."


@mock.patch("tethys_basemaps.views.SecureMapService.objects")
@mock.patch("tethys_basemaps.views.PortalBasemapSource.objects")
@mock.patch("tethys_basemaps.views.DaskScheduler.objects")
def test_capture_server_source_not_found(
    mock_schedulers, mock_sources, mock_secure_services
):
    mock_sources.filter.return_value.first.return_value = None
    mock_secure_services.filter.return_value.first.return_value = None
    mock_request = mock.MagicMock(method="POST", body=json.dumps(SERVER_PLAN))

    response = views.capture_server(mock_request)

    assert response.status_code == 400
    assert json.loads(response.content)["browser_only"] is True


@mock.patch(
    "tethys_basemaps.views.source_tile_templates",
    side_effect=BrowserOnlySource("Test error"),
)
@mock.patch("tethys_basemaps.views.PortalBasemapSource.objects")
@mock.patch("tethys_basemaps.views.DaskScheduler.objects")
def test_capture_server_browser_only_source(
    mock_schedulers, mock_sources, mock_templates
):
    mock_request = mock.MagicMock(method="POST", body=json.dumps(SERVER_PLAN))

    response = views.capture_server(mock_request)

    assert response.status_code == 400
    assert json.loads(response.content) == {"error": "Test error", "browser_only": True}


@mock.patch(
    "tethys_basemaps.views.source_tile_templates", side_effect=ValueError("Test error")
)
@mock.patch("tethys_basemaps.views.PortalBasemapSource.objects")
@mock.patch("tethys_basemaps.views.DaskScheduler.objects")
def test_capture_server_source_error(mock_schedulers, mock_sources, mock_templates):
    mock_request = mock.MagicMock(method="POST", body=json.dumps(SERVER_PLAN))

    response = views.capture_server(mock_request)

    assert response.content == b"Test error"


@mock.patch("tethys_basemaps.views.count_tiles", return_value=0)
@mock.patch("tethys_basemaps.views.source_tile_templates", return_value=([], {}))
@mock.patch("tethys_basemaps.views.PortalBasemapSource.objects")
@mock.patch("tethys_basemaps.views.DaskScheduler.objects")
def test_capture_server_outside_map(
    mock_schedulers, mock_sources, mock_templates, mock_count_tiles
):
    mock_request = mock.MagicMock(method="POST", body=json.dumps(SERVER_PLAN))

    response = views.capture_server(mock_request)

    assert response.content == b"The selected area is outside the map."


@mock.patch("tethys_basemaps.views.PortalBasemap.objects")
@mock.patch("tethys_basemaps.views.count_tiles", return_value=2)
@mock.patch("tethys_basemaps.views.source_tile_templates", return_value=([], {}))
@mock.patch("tethys_basemaps.views.PortalBasemapSource.objects")
@mock.patch("tethys_basemaps.views.DaskScheduler.objects")
def test_capture_server_name_exists(
    mock_schedulers, mock_sources, mock_templates, mock_count_tiles, mock_basemaps
):
    mock_basemaps.filter.return_value.exists.return_value = True
    mock_request = mock.MagicMock(method="POST", body=json.dumps(SERVER_PLAN))

    response = views.capture_server(mock_request)

    assert response.content == b'A basemap named "Test Capture" already exists.'


@mock.patch("tethys_basemaps.views.PortalBasemap.objects")
@mock.patch("tethys_basemaps.views.count_tiles", return_value=2)
@mock.patch("tethys_basemaps.views.source_tile_templates", return_value=([], {}))
@mock.patch("tethys_basemaps.views.PortalBasemapSource.objects")
@mock.patch("tethys_basemaps.views.DaskScheduler.objects")
def test_capture_server_invalid_rate(
    mock_schedulers, mock_sources, mock_templates, mock_count_tiles, mock_basemaps
):
    mock_basemaps.filter.return_value.exists.return_value = False
    mock_request = mock.MagicMock(
        method="POST", body=json.dumps({**SERVER_PLAN, "max_requests_per_second": "a"})
    )

    response = views.capture_server(mock_request)

    assert response.content == b"Invalid max requests per second."


@mock.patch("tethys_basemaps.views.PortalBasemap.objects")
@mock.patch("tethys_basemaps.views.count_tiles", return_value=2)
@mock.patch("tethys_basemaps.views.source_tile_templates", return_value=([], {}))
@mock.patch("tethys_basemaps.views.PortalBasemapSource.objects")
@mock.patch("tethys_basemaps.views.DaskScheduler.objects")
def test_capture_server_rate_too_low(
    mock_schedulers, mock_sources, mock_templates, mock_count_tiles, mock_basemaps
):
    mock_basemaps.filter.return_value.exists.return_value = False
    mock_request = mock.MagicMock(
        method="POST", body=json.dumps({**SERVER_PLAN, "max_requests_per_second": 0})
    )

    response = views.capture_server(mock_request)

    assert response.content.startswith(b"Requests per second must be between 1 and")


@mock.patch("tethys_basemaps.views._capture_response")
@mock.patch("tethys_basemaps.views._submit_server_download")
@mock.patch("tethys_basemaps.views.BasemapCapture.objects")
@mock.patch(
    "tethys_basemaps.views.BasemapCapture.unique_output_name",
    return_value="basemaps/captures/test-capture.mbtiles",
)
@mock.patch("tethys_basemaps.views.PortalBasemap.objects")
@mock.patch("tethys_basemaps.views.count_tiles", return_value=2)
@mock.patch("tethys_basemaps.views.source_tile_templates")
@mock.patch("tethys_basemaps.views.PortalBasemapSource.objects")
@mock.patch("tethys_basemaps.views.DaskScheduler.objects")
def test_capture_server(
    mock_schedulers,
    mock_sources,
    mock_templates,
    mock_count_tiles,
    mock_basemaps,
    mock_unique_output_name,
    mock_captures,
    mock_submit,
    mock_capture_response,
):
    mock_scheduler = mock_schedulers.get.return_value
    mock_source = mock_sources.filter.return_value.first.return_value
    mock_templates.return_value = (["https://test/{z}/{x}/{y}"], {})
    mock_basemaps.filter.return_value.exists.return_value = False
    mock_user = mock.MagicMock()
    mock_request = mock.MagicMock(
        method="POST",
        body=json.dumps({**SERVER_PLAN, "max_requests_per_second": 20}),
        user=mock_user,
    )
    mock_capture = mock_captures.create.return_value

    response = views.capture_server(mock_request)

    mock_schedulers.get.assert_called_once_with(pk=1)
    mock_templates.assert_called_once_with(mock_source, mock_request.user)
    mock_captures.create.assert_called_once_with(
        name="Test Capture",
        source=mock_source,
        secure_source=None,
        status=BasemapCapture.StatusChoices.PROCESSING,
        mbtiles_file="basemaps/captures/test-capture.mbtiles",
        max_requests_per_second=20,
        downloaded_on_server=True,
        dask_scheduler=mock_scheduler,
        tile_size=256,
        min_zoom=0,
        max_zoom=1,
        min_x=0.0,
        min_y=0.0,
        max_x=1.0,
        max_y=1.0,
        area_drawn=False,
        created_by=mock_user,
        skip_proxy=False,
    )
    mock_submit.assert_called_once_with(
        mock_capture, mock_source, mock_request, resume=False
    )
    mock_capture_response.assert_called_once_with(mock_capture, 2)
    assert response == mock_capture_response.return_value


@mock.patch("tethys_basemaps.views._get_capture_app")
@mock.patch("tethys_basemaps.views._capture_response")
@mock.patch("tethys_basemaps.views._submit_server_download")
@mock.patch("tethys_basemaps.views.BasemapCapture.objects")
@mock.patch(
    "tethys_basemaps.views.BasemapCapture.unique_output_name",
    return_value="basemaps/captures/test-capture.mbtiles",
)
@mock.patch("tethys_basemaps.views.PortalBasemap.objects")
@mock.patch("tethys_basemaps.views.count_tiles", return_value=2)
@mock.patch("tethys_basemaps.views.source_tile_templates")
@mock.patch("tethys_basemaps.views.PortalBasemapSource.objects")
@mock.patch("tethys_basemaps.views.DaskScheduler.objects")
def test_capture_server_with_capture_app(
    mock_schedulers,
    mock_sources,
    mock_templates,
    mock_count_tiles,
    mock_basemaps,
    mock_unique_output_name,
    mock_captures,
    mock_submit,
    mock_capture_response,
    mock_get_capture_app,
):
    mock_app = mock.MagicMock()
    mock_get_capture_app.return_value = (mock_app, None)
    mock_templates.return_value = (["https://test/{z}/{x}/{y}"], {})
    mock_basemaps.filter.return_value.exists.return_value = False
    mock_request = mock.MagicMock(
        method="POST", body=json.dumps({**SERVER_PLAN, "app": "test_app"})
    )
    mock_capture = mock_captures.create.return_value

    response = views.capture_server(mock_request)

    mock_get_capture_app.assert_called_once_with(mock_request, "test_app")
    mock_capture.apps.add.assert_called_once_with(mock_app)
    mock_submit.assert_called_once()
    assert response == mock_capture_response.return_value


@mock.patch("tethys_basemaps.views._get_capture_app")
def test_capture_server_capture_app_error(mock_get_capture_app):
    error = views.JsonResponse({"error": "Package is required for capture"}, status=400)
    mock_get_capture_app.return_value = (None, error)
    mock_request = mock.MagicMock(
        method="POST", body=json.dumps({**SERVER_PLAN, "app": "test_app"})
    )

    response = views.capture_server(mock_request)

    mock_get_capture_app.assert_called_once_with(mock_request, "test_app")
    assert response is error


@mock.patch("tethys_basemaps.views._capture_response")
@mock.patch("tethys_basemaps.views._submit_server_download")
@mock.patch("tethys_basemaps.views.BasemapCapture.objects")
@mock.patch("tethys_basemaps.views.BasemapCapture.unique_output_name")
@mock.patch("tethys_basemaps.views.PortalBasemap.objects")
@mock.patch("tethys_basemaps.views.count_tiles", return_value=2)
@mock.patch("tethys_basemaps.views.source_tile_templates", return_value=([], {}))
@mock.patch("tethys_basemaps.views.SecureMapService.objects")
@mock.patch("tethys_basemaps.views.PortalBasemapSource.objects")
@mock.patch("tethys_basemaps.views.DaskScheduler.objects")
def test_capture_server_secure_source_default_rate(
    mock_schedulers,
    mock_sources,
    mock_secure_services,
    mock_templates,
    mock_count_tiles,
    mock_basemaps,
    mock_unique_output_name,
    mock_captures,
    mock_submit,
    mock_capture_response,
):
    secure_source = SecureMapService(name="Test Secure")
    mock_sources.filter.return_value.first.return_value = None
    mock_secure_services.filter.return_value.first.return_value = secure_source
    mock_basemaps.filter.return_value.exists.return_value = False
    mock_request = mock.MagicMock(method="POST", body=json.dumps(SERVER_PLAN))

    views.capture_server(mock_request)

    create_kwargs = mock_captures.create.call_args.kwargs
    assert create_kwargs["source"] is None
    assert create_kwargs["secure_source"] == secure_source
    assert create_kwargs["max_requests_per_second"] == 50


@mock.patch("tethys_basemaps.views._capture_layer")
@mock.patch("tethys_basemaps.views.run_basemap_task")
@mock.patch("tethys_basemaps.views.BasemapCapture.objects")
def test_submit_server_download(mock_captures, mock_run, mock_layer):
    mock_capture = mock.MagicMock(
        pk=1,
        min_x=0,
        min_y=0,
        max_x=1,
        max_y=1,
        min_zoom=0,
        max_zoom=1,
        tile_size=256,
        max_requests_per_second=None,
        uses_proxy=False,
    )
    mock_capture.name = "Test Capture"
    mock_source = mock.MagicMock()
    mock_source.name = "Test Source"
    mock_request = mock.MagicMock()

    views._submit_server_download(mock_capture, mock_source, mock_request)

    # Credentials are fetched as the user who started the capture
    mock_layer.assert_called_once_with(
        mock_request, mock_capture, mock_capture.created_by, None
    )
    mock_run.assert_called_once_with(
        views.fetch_and_build_mbtiles,
        1,
        [mock_layer.return_value],
        [0, 0, 1, 1],
        0,
        1,
        256,
        "Test Capture",
        "Test Source",
        mock_capture.mbtiles_file.path,
        name="Download basemap capture 1",
        user=mock_request.user,
        result_path=mock_capture.result_path,
        non_dask_result_handler=mock_capture.apply_build_result,
        dask_scheduler=mock_capture.dask_scheduler,
        progress_path=mock_capture.progress_path,
        concurrency=views._concurrency_for(None),
        cancel_path=mock_capture.cancel_path,
        resume=False,
    )
    mock_captures.filter.return_value.update.assert_called_once_with(
        job=mock_run.return_value
    )
    mock_capture.refresh_from_db.assert_called_once()


@pytest.mark.parametrize("saved_rate", [None, 50])
@mock.patch("tethys_basemaps.views._capture_layer")
@mock.patch("tethys_basemaps.views.run_basemap_task")
@mock.patch("tethys_basemaps.views.BasemapCapture.objects")
def test_submit_server_download_proxy_rate_cap(
    mock_captures, mock_run, mock_layer, saved_rate
):
    # e.g. a capture saved before the proxy was turned on for its service
    mock_capture = mock.MagicMock(max_requests_per_second=saved_rate, uses_proxy=True)
    mock_request = mock.MagicMock()

    views._submit_server_download(mock_capture, mock.MagicMock(), mock_request)

    cap = views.PROXY_CAPTURE_MAX_RATE
    assert mock_layer.call_args.args[3] == cap
    assert mock_run.call_args.kwargs["concurrency"] == views._concurrency_for(cap)


@mock.patch("tethys_basemaps.views._capture_layer")
@mock.patch("tethys_basemaps.views.run_basemap_task")
@mock.patch("tethys_basemaps.views.BasemapCapture.objects")
def test_submit_server_download_resume(mock_captures, mock_run, mock_layer):
    mock_capture = mock.MagicMock(max_requests_per_second=None, uses_proxy=False)

    views._submit_server_download(
        mock_capture, mock.MagicMock(), mock.MagicMock(), resume=True
    )

    assert mock_run.call_args.kwargs["resume"] is True


@mock.patch(
    "tethys_basemaps.views.run_basemap_task", side_effect=Exception("Test error")
)
@mock.patch("tethys_basemaps.views.BasemapCapture.objects")
def test_submit_server_download_error(mock_captures, mock_run):
    mock_capture = mock.MagicMock(
        pk=1, max_requests_per_second=None, uses_proxy=False, secure_source=None
    )

    with mock.patch(
        "tethys_basemaps.views.source_tile_templates", return_value=(["u"], {})
    ):
        views._submit_server_download(mock_capture, mock.MagicMock(), mock.MagicMock())

    mock_captures.filter.assert_called_once_with(pk=1)
    mock_captures.filter.return_value.update.assert_called_once_with(
        status=BasemapCapture.StatusChoices.FAILED, error_message="Test error"
    )
    mock_capture.refresh_from_db.assert_called_once()


@mock.patch(
    "tethys_basemaps.views._capture_layer", side_effect=ValueError("Test error")
)
@mock.patch("tethys_basemaps.views.run_basemap_task")
@mock.patch("tethys_basemaps.views.BasemapCapture.objects")
def test_submit_server_download_layer_error(mock_captures, mock_run, mock_layer):
    mock_capture = mock.MagicMock(pk=1, max_requests_per_second=None, uses_proxy=False)

    views._submit_server_download(mock_capture, mock.MagicMock(), mock.MagicMock())

    mock_run.assert_not_called()
    mock_captures.filter.return_value.update.assert_called_once_with(
        status=BasemapCapture.StatusChoices.FAILED, error_message="Test error"
    )


@mock.patch("tethys_basemaps.views.BasemapCapture.objects")
def test_capture_cancel_not_found(mock_captures):
    mock_captures.get.side_effect = BasemapCapture.DoesNotExist

    response = views.capture_cancel(mock.MagicMock(method="POST"), 1)

    assert response.status_code == 404


@mock.patch("tethys_basemaps.views.BasemapCapture.objects")
def test_capture_cancel_no_job(mock_captures):
    mock_captures.get.return_value.job_id = None

    response = views.capture_cancel(mock.MagicMock(method="POST"), 1)

    assert response.status_code == 400


@mock.patch("tethys_basemaps.views.BasemapCapture.objects")
def test_capture_cancel_already_finished(mock_captures):
    mock_capture = mock_captures.get.return_value
    mock_capture.cancel.return_value = False
    mock_capture.status = "ready"
    mock_capture.get_status_display.return_value = "Ready"

    response = views.capture_cancel(mock.MagicMock(method="POST"), 1)

    assert response.status_code == 409
    assert json.loads(response.content) == {
        "error": "The capture has already finished (Ready).",
        "status": "ready",
    }


@mock.patch("tethys_basemaps.views.BasemapCapture.objects")
def test_capture_cancel(mock_captures):
    mock_capture = mock_captures.get.return_value
    mock_capture.pk = 1
    mock_capture.status = "cancelled"
    mock_capture.cancel.return_value = True
    mock_request = mock.MagicMock(method="POST")

    response = views.capture_cancel(mock_request, 1)

    mock_capture.cancel.assert_called_once_with(mock_request.user)
    assert response.status_code == 200
    assert json.loads(response.content) == {"id": 1, "status": "cancelled"}


@mock.patch("tethys_basemaps.views.BasemapCapture.objects")
def test_capture_tile_not_found(mock_captures):
    mock_captures.get.side_effect = BasemapCapture.DoesNotExist

    response = views.capture_tile(mock.MagicMock(), 1, 0, 0, 0)

    assert response.status_code == 404


@mock.patch("tethys_basemaps.views.can_view_basemap", return_value=False)
@mock.patch("tethys_basemaps.views.BasemapCapture.objects")
def test_capture_tile_not_allowed(mock_captures, mock_can_view):
    response = views.capture_tile(mock.MagicMock(), 1, 0, 0, 0)

    assert response.status_code == 403
    mock_captures.get.return_value.get_tile.assert_not_called()


@mock.patch("tethys_basemaps.views.BasemapCapture.objects")
def test_capture_tile_missing_tile(mock_captures):
    mock_captures.get.return_value.get_tile.return_value = None

    response = views.capture_tile(mock.MagicMock(), 1, 0, 0, 0)

    assert response.status_code == 204


@mock.patch("tethys_basemaps.views.BasemapCapture.objects")
def test_capture_tile(mock_captures):
    mock_capture = mock_captures.get.return_value
    mock_capture.get_tile.return_value = b"tile bytes"
    mock_capture.tile_content_type = "image/jpeg"

    response = views.capture_tile(mock.MagicMock(), 1, 2, 3, 4)

    mock_capture.get_tile.assert_called_once_with(2, 3, 4)
    assert response.content == b"tile bytes"
    assert response["Content-Type"] == "image/jpeg"


@mock.patch("tethys_basemaps.views.BasemapImage.objects")
def test_image_cancel_not_found(mock_images):
    mock_images.get.side_effect = BasemapImage.DoesNotExist

    response = views.image_cancel(mock.MagicMock(method="POST"), 1)

    assert response.status_code == 404


@mock.patch("tethys_basemaps.views.BasemapImage.objects")
def test_image_cancel_no_job(mock_images):
    mock_images.get.return_value.job_id = None

    response = views.image_cancel(mock.MagicMock(method="POST"), 1)

    assert response.status_code == 400


@mock.patch("tethys_basemaps.views.BasemapImage.objects")
def test_image_cancel_already_finished(mock_images):
    mock_image = mock_images.get.return_value
    mock_image.cancel.return_value = False
    mock_image.status = "ready"
    mock_image.get_status_display.return_value = "Ready"

    response = views.image_cancel(mock.MagicMock(method="POST"), 1)

    assert response.status_code == 409
    assert json.loads(response.content) == {
        "error": "The image has already finished (Ready).",
        "status": "ready",
    }


@mock.patch("tethys_basemaps.views.BasemapImage.objects")
def test_image_cancel(mock_images):
    mock_image = mock_images.get.return_value
    mock_image.pk = 1
    mock_image.status = "cancelled"
    mock_image.cancel.return_value = True
    mock_request = mock.MagicMock(method="POST")

    response = views.image_cancel(mock_request, 1)

    mock_image.cancel.assert_called_once_with(mock_request.user)
    assert response.status_code == 200
    assert json.loads(response.content) == {"id": 1, "status": "cancelled"}


@mock.patch("tethys_basemaps.views.BasemapCapture.objects")
def test_capture_restart_not_found(mock_captures):
    mock_captures.select_related.return_value.get.side_effect = (
        BasemapCapture.DoesNotExist
    )

    response = views.capture_restart(mock.MagicMock(method="POST"), 1)

    assert response.status_code == 404


@mock.patch("tethys_basemaps.views.BasemapCapture.objects")
def test_capture_restart_problem(mock_captures):
    mock_capture = mock_captures.select_related.return_value.get.return_value
    mock_capture.restart_problem.return_value = (
        "Only a cancelled capture can be restarted."
    )

    response = views.capture_restart(mock.MagicMock(method="POST"), 1)

    assert response.status_code == 400
    assert response.content == b"Only a cancelled capture can be restarted."


@mock.patch(
    "tethys_basemaps.views.source_tile_templates", side_effect=ValueError("Test error")
)
@mock.patch("tethys_basemaps.views.BasemapCapture.objects")
def test_capture_restart_source_error(mock_captures, mock_templates):
    mock_capture = mock_captures.select_related.return_value.get.return_value
    mock_capture.restart_problem.return_value = None

    response = views.capture_restart(mock.MagicMock(method="POST"), 1)

    assert response.status_code == 400
    assert response.content == b"Test error"
    mock_captures.filter.assert_not_called()


@mock.patch("tethys_basemaps.views._submit_server_download")
@mock.patch("tethys_basemaps.views.source_tile_templates", return_value=([], {}))
@mock.patch("tethys_basemaps.views.BasemapCapture.objects")
def test_capture_restart_not_claimed(mock_captures, mock_templates, mock_submit):
    mock_capture = mock_captures.select_related.return_value.get.return_value
    mock_capture.restart_problem.return_value = None
    mock_captures.filter.return_value.update.return_value = 0

    response = views.capture_restart(mock.MagicMock(method="POST"), 1)

    assert response.status_code == 409
    assert json.loads(response.content) == {
        "error": "The capture changed while restarting. Refresh and try again."
    }
    mock_submit.assert_not_called()


@mock.patch("tethys_basemaps.views._capture_response")
@mock.patch("tethys_basemaps.views.count_tiles", return_value=2)
@mock.patch("tethys_basemaps.views._submit_server_download")
@mock.patch("tethys_basemaps.views.source_tile_templates")
@mock.patch("tethys_basemaps.views.BasemapCapture.objects")
def test_capture_restart(
    mock_captures, mock_templates, mock_submit, mock_count_tiles, mock_capture_response
):
    mock_capture = mock_captures.select_related.return_value.get.return_value
    mock_capture.restart_problem.return_value = None
    mock_capture.can_resume.return_value = False
    mock_templates.return_value = (["https://test/{z}/{x}/{y}"], {"X-Test": "1"})
    mock_captures.filter.return_value.update.return_value = 1
    mock_request = mock.MagicMock(method="POST")

    response = views.capture_restart(mock_request, 1)

    mock_captures.select_related.assert_called_once_with("source", "secure_source")
    # Checked with the account of the user who started the capture
    mock_templates.assert_called_once_with(mock_capture.source, mock_capture.created_by)
    mock_captures.filter.assert_called_once_with(
        pk=mock_capture.pk, status=mock_capture.status
    )
    mock_captures.filter.return_value.update.assert_called_once_with(
        status=BasemapCapture.StatusChoices.PROCESSING,
        error_message="",
        job=None,
        mbtiles_file=mock_capture.unique_output_name.return_value,
    )
    mock_capture.refresh_from_db.assert_called_once()
    mock_submit.assert_called_once_with(
        mock_capture, mock_capture.source, mock_request, resume=False
    )
    mock_count_tiles.assert_called_once_with(
        [
            mock_capture.min_x,
            mock_capture.min_y,
            mock_capture.max_x,
            mock_capture.max_y,
        ],
        mock_capture.min_zoom,
        mock_capture.max_zoom,
    )
    mock_capture_response.assert_called_once_with(mock_capture, 2)
    assert response == mock_capture_response.return_value


@mock.patch("tethys_basemaps.views.remove_files")
@mock.patch("tethys_basemaps.views._capture_response")
@mock.patch("tethys_basemaps.views.count_tiles", return_value=2)
@mock.patch("tethys_basemaps.views._submit_server_download")
@mock.patch("tethys_basemaps.views.source_tile_templates", return_value=([], {}))
@mock.patch("tethys_basemaps.views.BasemapCapture.objects")
def test_capture_restart_resume(
    mock_captures,
    mock_templates,
    mock_submit,
    mock_count_tiles,
    mock_capture_response,
    mock_remove_files,
):
    mock_capture = mock_captures.select_related.return_value.get.return_value
    mock_capture.restart_problem.return_value = None
    mock_capture.can_resume.return_value = True
    mock_captures.filter.return_value.update.return_value = 1
    mock_request = mock.MagicMock(method="POST")

    views.capture_restart(mock_request, 1)

    # A resumed run keeps its file, so it keeps its tiles
    mock_captures.filter.return_value.update.assert_called_once_with(
        status=BasemapCapture.StatusChoices.PROCESSING, error_message="", job=None
    )
    mock_remove_files.assert_called_once_with(
        mock_capture.result_path, mock_capture.progress_path, mock_capture.cancel_path
    )
    mock_submit.assert_called_once_with(
        mock_capture, mock_capture.source, mock_request, resume=True
    )


@mock.patch("tethys_basemaps.views._capture_response")
@mock.patch("tethys_basemaps.views.count_tiles", return_value=2)
@mock.patch("tethys_basemaps.views._submit_server_download")
@mock.patch("tethys_basemaps.views.source_tile_templates", return_value=([], {}))
@mock.patch("tethys_basemaps.views.BasemapCapture.objects")
def test_capture_restart_creator_deleted(
    mock_captures, mock_templates, mock_submit, mock_count_tiles, mock_capture_response
):
    mock_capture = mock_captures.select_related.return_value.get.return_value
    mock_capture.restart_problem.return_value = None
    mock_capture.can_resume.return_value = False
    mock_capture.created_by = None
    mock_captures.filter.return_value.update.return_value = 1
    mock_request = mock.MagicMock(method="POST")

    views.capture_restart(mock_request, 1)

    mock_templates.assert_called_once_with(mock_capture.source, mock_request.user)


def test_capture_server_cannot_capture():
    mock_request = mock.MagicMock(method="POST", body=json.dumps(SERVER_PLAN))
    mock_request.user.is_staff = False
    mock_request.user.has_perm.return_value = False

    response = views.capture_server(mock_request)

    assert response.status_code == 403
    assert json.loads(response.content) == {
        "error": "You don't have permission to capture basemaps"
    }


def test__get_capture_app_no_package_is_staff():
    mock_request = mock.MagicMock()
    mock_request.user.is_staff = True
    mock_package = None

    app, response = views._get_capture_app(mock_request, mock_package)
    assert app is None
    assert response is None


def test__get_capture_no_package_is_not_staff():
    mock_request = mock.MagicMock()
    mock_request.user.is_staff = False
    mock_package = None

    app, response = views._get_capture_app(mock_request, mock_package)

    assert app is None
    assert response.status_code == 400
    assert json.loads(response.content) == {"error": "Package is required for capture"}


@mock.patch("tethys_basemaps.views.TethysApp.objects")
def test__get_capture_app_not_found(mock_objects):
    mock_request = mock.MagicMock()
    mock_request.user.is_staff = True

    mock_objects.filter.return_value.first.return_value = None
    app, response = views._get_capture_app(mock_request, "test_app")

    mock_objects.filter.assert_called_once_with(package="test_app")
    assert app is None
    assert response.status_code == 404
    assert response.content == b"Couldn't find Tethys app with the specified package."


@mock.patch("tethys_basemaps.views.TethysApp.objects")
def test__get_capture_app_found(mock_objects):
    mock_request = mock.MagicMock()
    mock_request.user.is_staff = True

    mock_app = mock.MagicMock()
    mock_objects.filter.return_value.first.return_value = mock_app
    app, response = views._get_capture_app(mock_request, "test_app")

    mock_objects.filter.assert_called_once_with(package="test_app")
    assert app == mock_app
    assert response is None


def _capture_user(*app_permissions, is_staff=False):
    """A user who can capture basemaps and has only the given app permissions."""
    user = mock.MagicMock(is_staff=is_staff)

    def has_perm(perm, obj=None):
        if perm == CAPTURE_PERMISSION:
            return True
        # App permissions are granted per app, so they only count when checked on the app
        return (
            perm in app_permissions
            and obj is not None
            and perm.startswith(f"{obj.package}:")
        )

    user.has_perm.side_effect = has_perm
    return user


@mock.patch("tethys_basemaps.views.TethysApp.objects")
def test__get_capture_app_user_cannot_access_app_restricted(mock_objects, settings):
    settings.ENABLE_OPEN_PORTAL = False
    settings.ENABLE_RESTRICTED_APP_ACCESS = True
    mock_objects.filter.return_value.first.return_value = mock.MagicMock(
        package="other_app"
    )
    mock_request = mock.MagicMock(user=_capture_user("my_app:access_app"))

    app, response = views._get_capture_app(mock_request, "other_app")

    assert app is None
    assert response.status_code == 403
    assert json.loads(response.content) == {
        "error": "You don't have permission to add basemaps to this app"
    }


@mock.patch("tethys_basemaps.views.TethysApp.objects")
def test__get_capture_app_user_cannot_access_app_other_restricted_list(
    mock_objects, settings
):
    settings.ENABLE_OPEN_PORTAL = False
    settings.ENABLE_RESTRICTED_APP_ACCESS = ["other_app"]
    mock_objects.filter.return_value.first.return_value = mock.MagicMock(
        package="other_app"
    )
    mock_request = mock.MagicMock(user=_capture_user("my_app:access_app"))

    app, response = views._get_capture_app(mock_request, "other_app")

    assert app is None
    assert response.status_code == 403
    assert json.loads(response.content) == {
        "error": "You don't have permission to add basemaps to this app"
    }


@mock.patch("tethys_basemaps.views.TethysApp.objects")
def test__get_capture_app_disabled_app(mock_objects, settings):
    settings.ENABLE_OPEN_PORTAL = False
    settings.ENABLE_RESTRICTED_APP_ACCESS = True
    mock_objects.filter.return_value.first.return_value = mock.MagicMock(
        package="my_app", enabled=False
    )
    mock_request = mock.MagicMock(user=_capture_user("my_app:access_app"))

    app, response = views._get_capture_app(mock_request, "my_app")

    assert app is None
    assert response.status_code == 403


@pytest.mark.parametrize(
    "restricted_apps, app_permissions",
    [(True, ["my_app:access_app"]), (False, []), (["other_app"], [])],
)
@mock.patch("tethys_basemaps.views.TethysApp.objects")
def test__get_capture_app_user_can_access_app(
    mock_objects, restricted_apps, app_permissions, settings
):
    settings.ENABLE_OPEN_PORTAL = False
    settings.ENABLE_RESTRICTED_APP_ACCESS = restricted_apps
    mock_app = mock.MagicMock(package="my_app", enabled=True)
    mock_objects.filter.return_value.first.return_value = mock_app
    mock_request = mock.MagicMock(user=_capture_user(*app_permissions))

    app, response = views._get_capture_app(mock_request, "my_app")

    assert app is mock_app
    assert response is None


@mock.patch("tethys_basemaps.views.TethysApp.objects")
def test__get_capture_app_staff_without_app_permission(mock_objects, settings):
    settings.ENABLE_OPEN_PORTAL = False
    settings.ENABLE_RESTRICTED_APP_ACCESS = True
    mock_app = mock.MagicMock(package="other_app")
    mock_objects.filter.return_value.first.return_value = mock_app
    mock_request = mock.MagicMock(user=_capture_user(is_staff=True))

    app, response = views._get_capture_app(mock_request, "other_app")

    assert app is mock_app
    assert response is None


@mock.patch("tethys_basemaps.views._capture_response")
@mock.patch("tethys_basemaps.views.run_basemap_task", return_value=None)
@mock.patch("tethys_basemaps.views.BasemapCapture.objects")
@mock.patch("tethys_basemaps.views.BasemapCapture.unique_output_name")
@mock.patch("tethys_basemaps.views.default_storage")
@mock.patch("tethys_basemaps.views.PortalBasemap.objects")
@mock.patch("tethys_basemaps.views.TethysApp.objects")
def test_capture_upload_user_cannot_access_app(
    mock_apps,
    mock_basemaps,
    mock_storage,
    mock_unique_output_name,
    mock_captures,
    mock_run,
    mock_capture_response,
    settings,
):
    settings.ENABLE_OPEN_PORTAL = False
    settings.ENABLE_RESTRICTED_APP_ACCESS = True
    mock_apps.filter.return_value.first.return_value = mock.MagicMock(
        package="other_app"
    )
    mock_basemaps.filter.return_value.exists.return_value = False
    mock_request = mock.MagicMock(
        method="POST",
        FILES={"tiles": mock.MagicMock(size=10)},
        POST={**UPLOAD_POST, "app": "other_app"},
        user=_capture_user(),
    )

    response = views.capture_upload(mock_request)

    mock_captures.create.assert_not_called()
    mock_storage.save.assert_not_called()
    assert response.status_code == 403


@mock.patch("tethys_basemaps.views._capture_response")
@mock.patch("tethys_basemaps.views._submit_server_download")
@mock.patch("tethys_basemaps.views.BasemapCapture.objects")
@mock.patch("tethys_basemaps.views.BasemapCapture.unique_output_name")
@mock.patch("tethys_basemaps.views.PortalBasemap.objects")
@mock.patch("tethys_basemaps.views.count_tiles", return_value=2)
@mock.patch("tethys_basemaps.views.source_tile_templates", return_value=([], {}))
@mock.patch("tethys_basemaps.views.PortalBasemapSource.objects")
@mock.patch("tethys_basemaps.views.DaskScheduler.objects")
@mock.patch("tethys_basemaps.views.TethysApp.objects")
def test_capture_server_user_cannot_access_app(
    mock_apps,
    mock_schedulers,
    mock_sources,
    mock_templates,
    mock_count_tiles,
    mock_basemaps,
    mock_unique_output_name,
    mock_captures,
    mock_submit,
    mock_capture_response,
    settings,
):
    settings.ENABLE_OPEN_PORTAL = False
    settings.ENABLE_RESTRICTED_APP_ACCESS = True
    mock_apps.filter.return_value.first.return_value = mock.MagicMock(
        package="other_app"
    )
    mock_basemaps.filter.return_value.exists.return_value = False
    mock_request = mock.MagicMock(
        method="POST",
        body=json.dumps({**SERVER_PLAN, "app": "other_app"}),
        user=_capture_user(),
    )

    response = views.capture_server(mock_request)

    mock_captures.create.assert_not_called()
    mock_submit.assert_not_called()
    assert response.status_code == 403


@mock.patch("tethys_basemaps.views._capture_from_token")
def test_capture_credentials_bad_token(mock_from_token):
    error = views.JsonResponse({"error": "A capture token is required."}, status=401)
    mock_from_token.return_value = (None, None, error)

    response = views.capture_credentials(mock.MagicMock(method="POST"))

    assert response is error


@mock.patch("tethys_basemaps.views._capture_from_token")
def test_capture_credentials_portal_source(mock_from_token):
    capture = mock.MagicMock(secure_source=None)
    mock_from_token.return_value = (capture, mock.MagicMock(), None)

    response = views.capture_credentials(mock.MagicMock(method="POST"))

    assert response.status_code == 409


@mock.patch("tethys_basemaps.views.source_tile_templates")
@mock.patch("tethys_basemaps.views._capture_from_token")
def test_capture_credentials_proxied_capture(mock_from_token, mock_templates):
    capture = mock.MagicMock(uses_proxy=True)
    mock_from_token.return_value = (capture, mock.MagicMock(), None)

    response = views.capture_credentials(mock.MagicMock(method="POST"))

    # A capture through the proxy never gets the service's credentials
    assert response.status_code == 409
    mock_templates.assert_not_called()


@mock.patch(
    "tethys_basemaps.views.source_tile_templates",
    side_effect=ValueError("User not linked"),
)
@mock.patch("tethys_basemaps.views._capture_from_token")
def test_capture_credentials_source_error(mock_from_token, mock_templates):
    capture = mock.MagicMock(uses_proxy=False)
    mock_from_token.return_value = (capture, mock.MagicMock(), None)

    response = views.capture_credentials(mock.MagicMock(method="POST"))

    assert response.status_code == 409
    assert json.loads(response.content) == {"error": "User not linked"}


@mock.patch("tethys_basemaps.views.source_tile_templates")
@mock.patch("tethys_basemaps.views._capture_from_token")
def test_capture_credentials(mock_from_token, mock_templates):
    capture = mock.MagicMock(uses_proxy=False)
    user = mock.MagicMock()
    mock_from_token.return_value = (capture, user, None)
    mock_templates.return_value = (
        ["https://secure.example.com/wms?BBOX={bbox}"],
        {"Authorization": "Bearer oauth-token"},
    )

    response = views.capture_credentials(mock.MagicMock(method="POST"))

    mock_templates.assert_called_once_with(capture.secure_source, user)
    assert response.status_code == 200
    assert response["Cache-Control"] == "no-store"
    assert json.loads(response.content) == {
        "urls": ["https://secure.example.com/wms?BBOX={bbox}"],
        "headers": {"Authorization": "Bearer oauth-token"},
    }


def test_capture_credentials_get_not_allowed():
    assert views.capture_credentials(mock.MagicMock(method="GET")).status_code == 405


def _proxied_capture():
    capture = mock.MagicMock(
        uses_proxy=True,
        min_x=0,
        min_y=0,
        max_x=1,
        max_y=1,
        min_zoom=0,
        max_zoom=1,
    )
    capture.secure_source.name = "Test Secure"
    capture.secure_source.connection_timeout = None
    capture.secure_source.read_timeout = None
    return capture


@mock.patch("tethys_basemaps.views._capture_from_token")
def test_capture_tile_proxy_bad_token(mock_from_token):
    error = views.JsonResponse(
        {"error": "Invalid or expired capture token."}, status=401
    )
    mock_from_token.return_value = (None, None, error)

    assert views.capture_tile_proxy(mock.MagicMock(), 0, 0, 0) is error


@mock.patch("tethys_basemaps.views._capture_from_token")
def test_capture_tile_proxy_direct_capture(mock_from_token):
    capture = _proxied_capture()
    capture.uses_proxy = False
    mock_from_token.return_value = (capture, mock.MagicMock(), None)

    response = views.capture_tile_proxy(mock.MagicMock(), 0, 0, 0)

    assert response.status_code == 409


@pytest.mark.parametrize("z, x, y", [(5, 16, 15), (1, 0, 0)])
@mock.patch("tethys_basemaps.views.requests.get")
@mock.patch("tethys_basemaps.views._capture_from_token")
def test_capture_tile_proxy_tile_not_in_capture(mock_from_token, mock_get, z, x, y):
    # (5, ...) is past max_zoom; (1, 0, 0) is the wrong quarter of the world
    mock_from_token.return_value = (_proxied_capture(), mock.MagicMock(), None)

    response = views.capture_tile_proxy(mock.MagicMock(), z, x, y)

    assert response.status_code == 400
    mock_get.assert_not_called()


@mock.patch(
    "tethys_basemaps.views.source_tile_templates",
    side_effect=BrowserOnlySource("Not WMS"),
)
@mock.patch("tethys_basemaps.views._capture_from_token")
def test_capture_tile_proxy_source_error(mock_from_token, mock_templates):
    mock_from_token.return_value = (_proxied_capture(), mock.MagicMock(), None)

    response = views.capture_tile_proxy(mock.MagicMock(), 0, 0, 0)

    assert response.status_code == 409


@mock.patch("tethys_basemaps.views.requests.get")
@mock.patch("tethys_basemaps.views.source_tile_templates")
@mock.patch("tethys_basemaps.views._capture_from_token")
def test_capture_tile_proxy(mock_from_token, mock_templates, mock_get):
    capture = _proxied_capture()
    user = mock.MagicMock()
    mock_from_token.return_value = (capture, user, None)
    mock_templates.return_value = ([WMS_TEMPLATE], {"Authorization": "Bearer oauth"})
    mock_get.return_value = mock.MagicMock(
        status_code=200, content=b"png bytes", headers={"Content-Type": "image/png"}
    )

    response = views.capture_tile_proxy(mock.MagicMock(), 1, 1, 0)

    mock_templates.assert_called_once_with(capture.secure_source, user)
    mock_get.assert_called_once_with(
        views.fill_tile_url([WMS_TEMPLATE], 1, 1, 0),
        headers={"Authorization": "Bearer oauth"},
        timeout=(10, 30),
        allow_redirects=False,
    )
    assert response.status_code == 200
    assert response.content == b"png bytes"
    assert response["Content-Type"] == "image/png"
    assert response["Cache-Control"] == "no-store"


@mock.patch("tethys_basemaps.views.requests.get")
@mock.patch("tethys_basemaps.views.source_tile_templates")
@mock.patch("tethys_basemaps.views._capture_from_token")
def test_capture_tile_proxy_service_timeouts(mock_from_token, mock_templates, mock_get):
    capture = _proxied_capture()
    capture.secure_source.connection_timeout = 3
    capture.secure_source.read_timeout = 7
    mock_from_token.return_value = (capture, mock.MagicMock(), None)
    mock_templates.return_value = ([WMS_TEMPLATE], {})
    mock_get.return_value = mock.MagicMock(status_code=200, content=b"", headers={})

    views.capture_tile_proxy(mock.MagicMock(), 0, 0, 0)

    assert mock_get.call_args.kwargs["timeout"] == (3, 7)


@mock.patch("tethys_basemaps.views.requests.get")
@mock.patch("tethys_basemaps.views.source_tile_templates")
@mock.patch("tethys_basemaps.views._capture_from_token")
def test_capture_tile_proxy_upstream_error_is_scrubbed(
    mock_from_token, mock_templates, mock_get
):
    mock_from_token.return_value = (_proxied_capture(), mock.MagicMock(), None)
    mock_templates.return_value = (
        [WMS_TEMPLATE],
        {"Authorization": "Bearer oauthtoken1"},
    )
    mock_get.return_value = mock.MagicMock(
        status_code=429,
        text="Rate limited for key supersecretkey, token oauthtoken1",
        headers={
            "Content-Type": "text/plain",
            "Retry-After": "5",
            "X-RateLimit-Remaining": "0",
            "Server": "upstream",
        },
    )

    response = views.capture_tile_proxy(mock.MagicMock(), 0, 0, 0)

    assert response.status_code == 429
    assert b"supersecretkey" not in response.content
    assert b"oauthtoken1" not in response.content
    assert response.content == b"Rate limited for key ***, token ***"
    # The worker's retries use these; other upstream headers aren't passed on
    assert response["Retry-After"] == "5"
    assert response["X-RateLimit-Remaining"] == "0"
    assert "Server" not in response


@pytest.mark.parametrize(
    "error, status",
    [(requests.Timeout(), 504), (requests.ConnectionError("supersecretkey"), 502)],
)
@mock.patch("tethys_basemaps.views.requests.get")
@mock.patch("tethys_basemaps.views.source_tile_templates")
@mock.patch("tethys_basemaps.views._capture_from_token")
def test_capture_tile_proxy_request_failed(
    mock_from_token, mock_templates, mock_get, error, status
):
    mock_from_token.return_value = (_proxied_capture(), mock.MagicMock(), None)
    mock_templates.return_value = ([WMS_TEMPLATE], {})
    mock_get.side_effect = error

    response = views.capture_tile_proxy(mock.MagicMock(), 0, 0, 0)

    assert response.status_code == status
    assert b"supersecretkey" not in response.content


def _secure_capture_server(plan=None, *, staff=True, use_proxy=True, tiles=2):
    """Run capture_server for a Secure Map Service, with everything around it mocked."""
    secure_source = SecureMapService(name="Test Secure", use_proxy=use_proxy)
    request = mock.MagicMock(
        method="POST",
        body=json.dumps({**SERVER_PLAN, "source": "Test Secure", **(plan or {})}),
    )
    request.user.is_staff = staff
    with (
        mock.patch("tethys_basemaps.views.DaskScheduler.objects"),
        mock.patch("tethys_basemaps.views.PortalBasemapSource.objects") as sources,
        mock.patch("tethys_basemaps.views.SecureMapService.objects") as services,
        mock.patch(
            "tethys_basemaps.views.source_tile_templates", return_value=([], {})
        ),
        mock.patch("tethys_basemaps.views.count_tiles", return_value=tiles),
        mock.patch("tethys_basemaps.views.PortalBasemap.objects") as basemaps,
        mock.patch("tethys_basemaps.views.BasemapCapture.unique_output_name"),
        mock.patch("tethys_basemaps.views.BasemapCapture.objects") as captures,
        mock.patch("tethys_basemaps.views._submit_server_download") as submit,
        mock.patch("tethys_basemaps.views._capture_response") as capture_response,
    ):
        sources.filter.return_value.first.return_value = None
        services.filter.return_value.first.return_value = secure_source
        basemaps.filter.return_value.exists.return_value = False
        response = views.capture_server(request)
    return response, captures.create, submit, capture_response


def test_capture_server_proxied_default_rate():
    response, create, submit, capture_response = _secure_capture_server()

    assert response == capture_response.return_value
    assert (
        create.call_args.kwargs["max_requests_per_second"]
        == views.PROXY_CAPTURE_MAX_RATE
    )
    assert create.call_args.kwargs["skip_proxy"] is False
    submit.assert_called_once()


def test_capture_server_proxied_rate_above_cap():
    rate = views.PROXY_CAPTURE_MAX_RATE + 1

    response, create, submit, _ = _secure_capture_server(
        {"max_requests_per_second": rate}
    )

    assert response.status_code == 400
    assert (
        response.content
        == (
            f"Requests per second must be between 1 and {views.PROXY_CAPTURE_MAX_RATE} "
            "for a capture through the proxy."
        ).encode()
    )
    create.assert_not_called()
    submit.assert_not_called()


@pytest.mark.parametrize("staff", [True, False])
@mock.patch("tethys_basemaps.views._get_capture_app", return_value=(None, None))
def test_capture_server_large_proxied_capture_needs_acknowledgement(mock_app, staff):
    tiles = views.PROXY_CAPTURE_WARN_TILES + 1

    response, create, submit, _ = _secure_capture_server(staff=staff, tiles=tiles)

    assert response.status_code == 409
    body = json.loads(response.content)
    assert body["confirm_field"] == "acknowledge_proxy_load"
    assert body["tiles"] == tiles
    assert f"{tiles:,} tiles" in body["warning"]
    # Only staff can skip the proxy, so only they are told about it
    assert ("Download directly (skip the proxy)" in body["warning"]) is staff
    create.assert_not_called()
    submit.assert_not_called()


def test_capture_server_large_proxied_capture_acknowledged():
    response, create, submit, capture_response = _secure_capture_server(
        {"acknowledge_proxy_load": True}, tiles=views.PROXY_CAPTURE_WARN_TILES + 1
    )

    assert response == capture_response.return_value
    create.assert_called_once()
    submit.assert_called_once()


def test_capture_server_large_direct_capture_has_no_warning():
    response, create, _, capture_response = _secure_capture_server(
        use_proxy=False, tiles=views.PROXY_CAPTURE_WARN_TILES + 1
    )

    assert response == capture_response.return_value
    assert create.call_args.kwargs["max_requests_per_second"] == 50


@mock.patch("tethys_basemaps.views._get_capture_app", return_value=(None, None))
def test_capture_server_only_staff_can_skip_the_proxy(mock_app):
    response, create, _, _ = _secure_capture_server({"skip_proxy": True}, staff=False)

    assert response.status_code == 403
    assert json.loads(response.content) == {"error": "Only staff can skip the proxy."}
    create.assert_not_called()


def test_capture_server_staff_skip_proxy():
    response, create, _, capture_response = _secure_capture_server(
        {"skip_proxy": True, "max_requests_per_second": 50},
        tiles=views.PROXY_CAPTURE_WARN_TILES + 1,
    )

    # Not through the proxy: no cap at the proxy rate and no warning
    assert response == capture_response.return_value
    assert create.call_args.kwargs["skip_proxy"] is True
    assert create.call_args.kwargs["max_requests_per_second"] == 50


def test_capture_server_skip_proxy_ignored_without_a_proxy():
    _, create, _, _ = _secure_capture_server({"skip_proxy": True}, use_proxy=False)

    assert create.call_args.kwargs["skip_proxy"] is False


def test_proxy_load_warning():
    source = SecureMapService(name="Test Secure")
    user = mock.MagicMock(is_staff=False)

    result = views._proxy_load_warning(user, source, 12000, 10)

    assert result == {
        "warning": (
            'This capture downloads 12,000 tiles through the Tethys proxy for "Test Secure". '
            "At 10 requests per second that takes about 20 minutes, and every tile "
            "goes through this Tethys server."
        ),
        "confirm_field": "acknowledge_proxy_load",
        "tiles": 12000,
    }
