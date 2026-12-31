"""
********************************************************************************
* Name: middleware.py
* Author: Nathan Swain
* Created On: August 1, 2015
* Copyright: (c) Brigham Young University 2015
* License: BSD 2-Clause
********************************************************************************
"""

import logging
from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect
from django.urls import Resolver404, resolve, reverse
from tethys_cli.cli_colors import pretty_output, FG_WHITE
from tethys_apps.utilities import get_active_app, user_can_access_app
from tethys_portal.views.error import handler_404
from tethys_services.utilities import get_configured_oauth2_providers
from urllib.parse import urlencode

from tethys_portal.optional_dependencies import optional_import, has_module

# optional imports
has_mfa = optional_import("has_mfa", from_module="mfa.helpers")
SocialAuthExceptionMiddleware = optional_import(
    "SocialAuthExceptionMiddleware", from_module="social_django.middleware"
)
social_exceptions = optional_import("exceptions", from_module="social_core")
TokenAuthentication = optional_import(
    "TokenAuthentication", from_module="rest_framework.authentication"
)
AuthenticationFailed = optional_import(
    "AuthenticationFailed", from_module="rest_framework.exceptions"
)

logger = logging.getLogger(__name__)


if has_module(SocialAuthExceptionMiddleware):
    # New versions of social-auth-core (version 6 and above) renamed AuthAlreadyAssociated to AuthAssociationError
    # and replaced NotAllowedToDisconnect with AuthPolicyError(code="disconnect_disallowed")
    # python 3.10 gets earlier versions of social-auth-core (version 5)
    AuthAlreadyAssociated = getattr(social_exceptions, "AuthAlreadyAssociated", None)
    AuthAssociationError = getattr(social_exceptions, "AuthAssociationError", None)
    NotAllowedToDisconnect = getattr(social_exceptions, "NotAllowedToDisconnect", None)
    AuthPolicyError = getattr(social_exceptions, "AuthPolicyError", None)

    def is_identity_in_use(exception):
        if AuthAssociationError is None:
            # v5: the class alone identifies this case
            return isinstance(exception, AuthAlreadyAssociated)
        # v6: AuthAssociationError also covers e.g. identifier_migration_conflict,
        # which needs admin attention and must not be reported as "already associated"
        return (
            isinstance(exception, AuthAssociationError)
            and getattr(exception, "code", None) == "identity_in_use"
        )

    def is_disconnect_disallowed(exception):
        if NotAllowedToDisconnect is not None:
            return isinstance(exception, NotAllowedToDisconnect)
        return (
            isinstance(exception, AuthPolicyError)
            and getattr(exception, "code", None) == "disconnect_disallowed"
        )

    class TethysSocialAuthExceptionMiddleware(SocialAuthExceptionMiddleware):
        def process_exception(self, request, exception):
            if hasattr(social_exceptions, exception.__class__.__name__):
                if isinstance(exception, social_exceptions.AuthCanceled):
                    if request.user.is_anonymous:
                        return redirect("accounts:login")
                    else:
                        return redirect("user:settings")
                elif is_identity_in_use(exception):
                    blurb = "The {0} account you tried to connect to has already been associated with another account."
                    with pretty_output(FG_WHITE) as p:
                        p.write(exception.backend.name)
                    if "google" in exception.backend.name:
                        blurb = blurb.format("Google")
                    elif "linkedin" in exception.backend.name:
                        blurb = blurb.format("LinkedIn")
                    elif "hydroshare" in exception.backend.name:
                        blurb = blurb.format("HydroShare")
                    elif "facebook" in exception.backend.name:
                        blurb = blurb.format("Facebook")
                    else:
                        blurb = blurb.format("social")

                    messages.success(request, blurb)

                    if request.user.is_anonymous:
                        return redirect("accounts:login")
                    else:
                        return redirect("user:settings")
                elif is_disconnect_disallowed(exception):
                    blurb = "Unable to disconnect from this social account."
                    messages.success(request, blurb)
                    if request.user.is_anonymous:
                        return redirect("accounts:login")
                    else:
                        return redirect("user:settings")


class TethysAppAccessMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        app = get_active_app(request)

        if app is None:
            return response
        else:
            if not app.enabled:
                if request.user.is_staff:
                    return handler_404(
                        request,
                        PermissionDenied,
                        "This app is disabled. A user with admin permissions "
                        "can enable this app from the app settings page.",
                    )
                else:
                    return handler_404(request, PermissionDenied)
            elif user_can_access_app(request.user, app):
                return response
            else:
                return handler_404(request, PermissionDenied)


class TethysMfaRequiredMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    @staticmethod
    def _is_mfa_exempt(request):
        try:
            match = resolve(request.path_info, getattr(request, "urlconf", None))
        except Resolver404:
            return False
        return getattr(match.func, "mfa_exempt", False)

    def __call__(self, request):
        mfa_required = getattr(settings, "MFA_REQUIRED", False)
        # Skip MFA check if the view is marked as MFA exempt
        if mfa_required and self._is_mfa_exempt(request):
            return self.get_response(request)

        sso_mfa_required = getattr(settings, "SSO_MFA_REQUIRED", False)
        admin_mfa_required = getattr(settings, "ADMIN_MFA_REQUIRED", True)

        # Override MFA_REQUIRED setting for API Token authentication
        if (
            mfa_required
            and "Authorization" in request.headers
            and TokenAuthentication.keyword in request.headers["Authorization"]
        ):
            # Verify Token
            try:
                ta = TokenAuthentication()
                ta.authenticate(request)
                mfa_required = False
            except AuthenticationFailed:
                pass

        # Override MFA_REQUIRED setting for users logged in with SSO
        has_social_auth_attr = getattr(request.user, "social_auth", None) is not None
        if (
            mfa_required
            and not sso_mfa_required
            and has_social_auth_attr
            and request.user.social_auth.count() > 0
        ):
            mfa_required = False

        # Override MFA_REQUIRED setting for staff users
        if mfa_required and not admin_mfa_required and request.user.is_staff:
            mfa_required = False

        if mfa_required and not has_mfa(request, request.user.username):
            if (
                "/mfa" not in request.path
                and "/devices" not in request.path
                and "/oauth2" not in request.path
                and "/accounts" not in request.path
                and "/user" not in request.path
                and "/captcha" not in request.path
                and request.path != "/"
            ):
                messages.error(
                    request,
                    "You must configure Multi Factor Authentication to continue.",
                )
                return redirect("mfa_home")

        response = self.get_response(request)

        return response


class TethysOauth2RequiredMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        app = get_active_app(request)
        if app is None:
            return self.get_response(request)

        required_providers = app.required_oauth2_providers
        if not required_providers:
            return self.get_response(request)

        unconfigured_providers = []
        configured_providers = get_configured_oauth2_providers()
        for provider in required_providers:
            if provider not in configured_providers:
                unconfigured_providers.append(provider)
        if unconfigured_providers:
            logger.warning(
                f"The following required OAuth2 providers are not configured: {', '.join(unconfigured_providers)}"
            )
            if len(unconfigured_providers) == 1:
                message = f"The required OAuth2 provider '{unconfigured_providers[0]}' is not configured on this portal. Please contact your portal administrator."
            elif len(unconfigured_providers) == 2:
                message = f"The required OAuth2 providers {unconfigured_providers[0]} and {unconfigured_providers[1]} are not configured on this portal. Please contact your portal administrator."
            else:
                message = (
                    "The required OAuth2 providers "
                    + ", ".join(unconfigured_providers[:-1])
                    + f", and {unconfigured_providers[-1]}"
                    + " are not configured on this portal. Please contact your portal administrator."
                )
            messages.error(request, message)
            return redirect(reverse("app_library"))

        # If the user is trying to access an app and there is a required OAuth2 provider for that app, check if the user is authenticated.
        if not request.user.is_authenticated:
            next_param = urlencode({"next": request.get_full_path()})
            login_url = reverse("accounts:login")
            return redirect(f"{login_url}?{next_param}")

        missing_providers = []
        for required_provider in required_providers:
            if not request.user.social_auth.filter(provider=required_provider).exists():
                missing_providers.append(required_provider)

        if not missing_providers:
            return self.get_response(request)

        # Format the missing provider names for displaying to the user
        if len(missing_providers) == 1:
            provider_names_string = missing_providers[0]
        elif len(missing_providers) == 2:
            provider_names_string = " and ".join(missing_providers)
        else:
            provider_names_string = (
                ", ".join(missing_providers[:-1]) + f", and {missing_providers[-1]}"
            )

        if len(missing_providers) == 1:
            message = (
                "This application requires authenticating with "
                + missing_providers[0]
                + ". Please link your account."
            )
        else:
            message = (
                "This application requires authenticating with "
                + provider_names_string
                + ". Please link your accounts."
            )

        messages.info(request, message)
        next_param = urlencode({"next": request.get_full_path()})

        settings_url = reverse("user:settings")
        return redirect(f"{settings_url}?{next_param}")
