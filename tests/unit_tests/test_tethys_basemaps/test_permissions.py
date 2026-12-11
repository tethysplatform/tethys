from tethys_basemaps.permissions import can_capture, can_view_basemap
from unittest import mock


def test_can_capture_no_user():
    assert can_capture(None) is False


def test_can_capture_unauthenticated_user():
    mock_user = mock.MagicMock()
    mock_user.is_authenticated = False
    assert can_capture(mock_user) is False


def test_can_capture_inactive_user():
    mock_user = mock.MagicMock()
    mock_user.is_authenticated = True
    mock_user.is_active = False
    assert can_capture(mock_user) is False


def test_can_capture_is_staff():
    mock_user = mock.MagicMock()
    mock_user.is_authenticated = True
    mock_user.is_active = True
    mock_user.is_staff = True
    assert can_capture(mock_user) is True


def test_can_capture_user_has_permission():
    mock_user = mock.MagicMock()
    mock_user.is_authenticated = True
    mock_user.is_active = True
    mock_user.is_staff = False
    mock_user.has_perm.return_value = True
    assert can_capture(mock_user) is True


def test_can_capture_user_without_permission():
    mock_user = mock.MagicMock()
    mock_user.is_authenticated = True
    mock_user.is_active = True
    mock_user.is_staff = False
    mock_user.has_perm.return_value = False
    assert can_capture(mock_user) is False


def test_can_view_basemap_open_portal(settings):
    settings.ENABLE_OPEN_PORTAL = True
    settings.ENABLE_RESTRICTED_APP_ACCESS = True
    mock_user = mock.MagicMock(is_staff=False)
    mock_basemap = mock.MagicMock()

    assert can_view_basemap(mock_user, mock_basemap) is True
    mock_basemap.apps.all.assert_not_called()


def test_can_view_basemap_restricted_staff(settings):
    settings.ENABLE_OPEN_PORTAL = False
    settings.ENABLE_RESTRICTED_APP_ACCESS = True
    mock_user = mock.MagicMock(is_staff=True)
    mock_basemap = mock.MagicMock()

    assert can_view_basemap(mock_user, mock_basemap) is True
    mock_basemap.apps.all.assert_not_called()


@mock.patch("tethys_basemaps.permissions.user_can_access_app")
def test_can_view_basemap_restricted_user_can_access_an_app(mock_access, settings):
    settings.ENABLE_OPEN_PORTAL = False
    settings.ENABLE_RESTRICTED_APP_ACCESS = True
    mock_user = mock.MagicMock(is_staff=False)
    mock_basemap = mock.MagicMock()
    mock_basemap.apps.all.return_value = ["app1", "app2"]
    mock_access.side_effect = [False, True]

    assert can_view_basemap(mock_user, mock_basemap) is True


@mock.patch("tethys_basemaps.permissions.user_can_access_app", return_value=False)
def test_can_view_basemap_restricted_user_cannot_access_any_app(mock_access, settings):
    settings.ENABLE_OPEN_PORTAL = False
    settings.ENABLE_RESTRICTED_APP_ACCESS = True
    mock_user = mock.MagicMock(is_staff=False)
    mock_basemap = mock.MagicMock()
    mock_basemap.apps.all.return_value = ["app1", "app2"]

    assert can_view_basemap(mock_user, mock_basemap) is False
