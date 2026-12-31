from unittest import mock

import pytest
from django.core import signing

from tethys_basemaps import tokens
from tethys_basemaps.models import BasemapCapture

RUN = "basemaps/captures/test.mbtiles"


def _capture(pk=1, run=RUN, status=BasemapCapture.StatusChoices.PROCESSING):
    capture = mock.MagicMock(pk=pk, run_id=run, status=status)
    capture.mbtiles_file.name = run
    capture._meta.model_name = BasemapCapture._meta.model_name
    return capture


def _credential_token(capture=None, user_pk=2):
    return tokens.create_capture_credential_token(
        capture or _capture(), mock.MagicMock(pk=user_pk)
    )


def test_get_worker_url_setting(settings):
    settings.BASEMAP_WORKER_SERVER_URL = "http://tethys-internal:8000/"
    request = mock.MagicMock()

    result = tokens.get_worker_url(request, "/basemaps/captures/credentials/")

    assert result == "http://tethys-internal:8000/basemaps/captures/credentials/"
    request.build_absolute_uri.assert_not_called()


def test_get_worker_url_browser_address(settings):
    settings.BASEMAP_WORKER_SERVER_URL = ""
    request = mock.MagicMock()

    result = tokens.get_worker_url(request, "/basemaps/captures/credentials/")

    request.build_absolute_uri.assert_called_once_with(
        "/basemaps/captures/credentials/"
    )
    assert result == request.build_absolute_uri.return_value


def test_get_worker_url_no_setting_or_request(settings):
    settings.BASEMAP_WORKER_SERVER_URL = ""

    assert tokens.get_worker_url(None, "/basemaps/done/") is None


def test_create_capture_credential_token_is_signed():
    token = _credential_token()

    claim = signing.loads(token, salt=tokens.CREDENTIAL_TOKEN_SALT)

    assert claim == {"capture": 1, "file": RUN, "user": 2}
    with pytest.raises(signing.BadSignature):
        signing.loads(token, salt="some.other.salt")


def test_get_capture_from_credential_token_bad_token():
    assert tokens.get_capture_from_credential_token("not-a-token") == (
        None,
        None,
        "Invalid or expired capture token.",
        401,
    )


@mock.patch(
    "tethys_basemaps.tokens.signing.loads", side_effect=signing.SignatureExpired
)
def test_get_capture_from_credential_token_expired(mock_loads, settings):
    settings.BASEMAP_CAPTURE_CREDENTIAL_MAX_AGE = 60

    result = tokens.get_capture_from_credential_token("token")

    assert mock_loads.call_args.kwargs["max_age"] == 60
    assert result[2:] == ("Invalid or expired capture token.", 401)


@mock.patch("tethys_basemaps.models.BasemapCapture.objects")
def test_get_capture_from_credential_token_capture_missing(mock_captures):
    mock_captures.select_related.return_value.filter.return_value.first.return_value = (
        None
    )

    result = tokens.get_capture_from_credential_token(_credential_token())

    assert result[3] == 410


@mock.patch("tethys_basemaps.models.BasemapCapture.objects")
def test_get_capture_from_credential_token_run_finished(mock_captures):
    capture = _capture(status=BasemapCapture.StatusChoices.CANCELLED)
    mock_captures.select_related.return_value.filter.return_value.first.return_value = (
        capture
    )

    result = tokens.get_capture_from_credential_token(_credential_token())

    assert result[3] == 410


@mock.patch("tethys_basemaps.models.BasemapCapture.objects")
def test_get_capture_from_credential_token_earlier_run(mock_captures):
    # A restart gives the capture a new file, so the old run's token stops working
    capture = _capture(run="basemaps/captures/test_abc1234.mbtiles")
    mock_captures.select_related.return_value.filter.return_value.first.return_value = (
        capture
    )

    result = tokens.get_capture_from_credential_token(_credential_token())

    assert result[3] == 410


@mock.patch("tethys_basemaps.permissions.can_capture", return_value=False)
@mock.patch("django.contrib.auth.get_user_model")
@mock.patch("tethys_basemaps.models.BasemapCapture.objects")
def test_get_capture_from_credential_token_user_cannot_capture(
    mock_captures, mock_user_model, mock_can_capture
):
    mock_captures.select_related.return_value.filter.return_value.first.return_value = (
        _capture()
    )

    result = tokens.get_capture_from_credential_token(_credential_token())

    mock_user_model.return_value.objects.filter.assert_called_once_with(pk=2)
    assert result[3] == 403


@mock.patch("tethys_basemaps.permissions.can_capture", return_value=True)
@mock.patch("django.contrib.auth.get_user_model")
@mock.patch("tethys_basemaps.models.BasemapCapture.objects")
def test_get_capture_from_credential_token_source_deleted(
    mock_captures, mock_user_model, mock_can_capture
):
    capture = _capture()
    capture.source = None
    capture.secure_source = None
    mock_captures.select_related.return_value.filter.return_value.first.return_value = (
        capture
    )

    result = tokens.get_capture_from_credential_token(_credential_token())

    assert result[3] == 409


@mock.patch("tethys_basemaps.permissions.can_capture", return_value=True)
@mock.patch("django.contrib.auth.get_user_model")
@mock.patch("tethys_basemaps.models.BasemapCapture.objects")
def test_get_capture_from_credential_token(
    mock_captures, mock_user_model, mock_can_capture
):
    capture = _capture()
    mock_captures.select_related.return_value.filter.return_value.first.return_value = (
        capture
    )
    user = mock_user_model.return_value.objects.filter.return_value.first.return_value

    result = tokens.get_capture_from_credential_token(_credential_token())

    mock_captures.select_related.return_value.filter.assert_called_once_with(pk=1)
    assert result == (capture, user, None, None)


def test_create_completion_token_is_signed():
    token = tokens.create_completion_token(_capture())

    claim = signing.loads(token, salt=tokens.COMPLETION_TOKEN_SALT)

    assert claim == {"type": BasemapCapture._meta.model_name, "id": 1, "run": RUN}


@mock.patch(
    "tethys_basemaps.tokens.create_completion_token", return_value="signed-token"
)
def test_build_completion_details(mock_token, settings):
    settings.BASEMAP_WORKER_SERVER_URL = "http://tethys-internal:8000"
    capture = _capture()

    result = tokens.build_completion_details(capture)

    assert result["url"].startswith("http://tethys-internal:8000/")
    assert result["token"] == "signed-token"
    mock_token.assert_called_once_with(capture)


def test_build_completion_details_no_url(settings):
    settings.BASEMAP_WORKER_SERVER_URL = ""

    assert tokens.build_completion_details(_capture(), request=None) is None


def test_get_basemap_from_completion_token_bad_token():
    assert tokens.get_basemap_from_completion_token("not-a-token") is None


def test_get_basemap_from_completion_token_unknown_type():
    token = signing.dumps(
        {"type": "portalbasemapsource", "id": 1, "run": RUN},
        salt=tokens.COMPLETION_TOKEN_SALT,
    )

    assert tokens.get_basemap_from_completion_token(token) is None


@mock.patch("tethys_basemaps.models.BasemapCapture.objects")
def test_get_basemap_from_completion_token(mock_captures):
    capture = _capture()
    mock_captures.filter.return_value.first.return_value = capture

    result = tokens.get_basemap_from_completion_token(
        tokens.create_completion_token(capture)
    )

    mock_captures.filter.assert_called_once_with(
        pk=1, status=BasemapCapture.StatusChoices.PROCESSING
    )
    assert result is capture


@mock.patch("tethys_basemaps.models.BasemapCapture.objects")
def test_get_basemap_from_completion_token_not_processing(mock_captures):
    mock_captures.filter.return_value.first.return_value = None

    token = tokens.create_completion_token(_capture())

    assert tokens.get_basemap_from_completion_token(token) is None


@mock.patch("tethys_basemaps.models.BasemapCapture.objects")
def test_get_basemap_from_completion_token_earlier_run(mock_captures):
    # The run was restarted after this token was made
    mock_captures.filter.return_value.first.return_value = _capture(run="newer-run")

    token = tokens.create_completion_token(_capture())

    assert tokens.get_basemap_from_completion_token(token) is None
