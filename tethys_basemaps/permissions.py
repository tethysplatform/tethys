"""
********************************************************************************
* Name: permissions.py
* Author: Jacob Johnson
* Created On: 2026
* Copyright: (c) Aquaveo 2026
********************************************************************************
"""

from functools import wraps

from django.conf import settings
from django.http import JsonResponse

from tethys_apps.utilities import user_can_access_app

CAPTURE_PERMISSION = "tethys_basemaps.add_basemapcapture"


def can_capture(user):
    """Check if the user has permission to capture basemaps."""
    if user is None or not user.is_authenticated or not user.is_active:
        return False
    return user.is_staff or user.has_perm(CAPTURE_PERMISSION)


def capture_permission_required(view_func):
    """
    Decorator for views that only users who can capture basemaps may use.

    Returns a 403 JSON response for users without capture permission.
    """

    @wraps(view_func)
    def _wrapped_view(request, *args, **kwargs):
        if not can_capture(getattr(request, "user", None)):
            return JsonResponse(
                {"error": "You don't have permission to capture basemaps"}, status=403
            )
        return view_func(request, *args, **kwargs)

    return _wrapped_view


def can_add_basemap_to_app(user, app):
    """
    Whether a user who can capture basemaps can add a capture to an app.

    Staff can add to any app. For other users the app must be enabled and they must be
    able to access it, which is only restricted when ENABLE_RESTRICTED_APP_ACCESS
    is enabled and applies to it.
    """
    return user.is_staff or (app.enabled and user_can_access_app(user, app))


def can_view_basemap(user, basemap):
    """
    Whether a user can read a basemap's tiles or files.

    Only restricted when ENABLE_RESTRICTED_APP_ACCESS is on (and the portal isn't
    open): then the user must be able to access at least one app the basemap is
    assigned to. Staff can always view, so admin pages can preview any basemap.
    """
    if getattr(settings, "ENABLE_OPEN_PORTAL", False):
        return True
    if not getattr(settings, "ENABLE_RESTRICTED_APP_ACCESS", False):
        return True
    if user.is_staff:
        return True
    return any(user_can_access_app(user, app) for app in basemap.apps.all())
