import unittest
from unittest import mock
from rest_framework.exceptions import AuthenticationFailed
from tethys_portal.middleware import (
    TethysSocialAuthExceptionMiddleware,
    TethysAppAccessMiddleware,
    TethysMfaRequiredMiddleware,
    TethysOauth2RequiredMiddleware,
    is_disconnect_disallowed,
    is_identity_in_use,
)
from django.core.exceptions import PermissionDenied
from django.urls import Resolver404


# Replaces social-auth-core version 5 NotAllowedToDisconnect
class MockNotAllowedToDisconnect(Exception):
    pass


# Replaces social-auth-core version 6 AuthPolicyError
class MockAuthPolicyError(Exception):
    def __init__(self, code=None):
        super().__init__()
        self.code = code


# Replaces social-auth-core version 5 AuthAlreadyAssociated
class MockAuthAlreadyAssociated(Exception):
    def __init__(self, backend_name="google"):
        super().__init__()
        self.backend = mock.MagicMock()
        self.backend.name = backend_name


# Replaces social-auth-core version 6 AuthAssociationError
class MockAuthAssociationError(Exception):
    def __init__(self, code="identity_in_use", backend_name="google"):
        super().__init__()
        self.code = code
        self.backend = mock.MagicMock()
        self.backend.name = backend_name


class TethysPortalMiddlewareTests(unittest.TestCase):
    def setUp(self):
        pass

    def tearDown(self):
        pass

    @mock.patch("tethys_portal.middleware.isinstance")
    @mock.patch("tethys_portal.middleware.hasattr")
    @mock.patch("tethys_portal.middleware.redirect")
    def test_process_exception_anonymous_user(
        self, mock_redirect, mock_hasattr, mock_isinstance
    ):
        mock_get_response = mock.MagicMock()
        mock_request = mock.MagicMock()
        mock_exception = mock.MagicMock()
        mock_hasattr.return_value = True
        mock_isinstance.return_value = True
        mock_request.user.is_anonymous = True

        obj = TethysSocialAuthExceptionMiddleware(mock_get_response)
        obj.process_exception(mock_request, mock_exception)

        mock_redirect.assert_called_once_with("accounts:login")

    @mock.patch("tethys_portal.middleware.isinstance")
    @mock.patch("tethys_portal.middleware.hasattr")
    @mock.patch("tethys_portal.middleware.redirect")
    def test_process_exception_user(self, mock_redirect, mock_hasattr, mock_isinstance):
        mock_get_response = mock.MagicMock()
        mock_request = mock.MagicMock()
        mock_exception = mock.MagicMock()
        mock_hasattr.return_value = True
        mock_isinstance.return_value = True
        mock_request.user.is_anonymous = False
        mock_request.user.username = "foo"

        obj = TethysSocialAuthExceptionMiddleware(mock_get_response)
        obj.process_exception(mock_request, mock_exception)

        mock_redirect.assert_called_once_with("user:settings")

    @mock.patch("tethys_portal.middleware.pretty_output")
    @mock.patch("tethys_portal.middleware.messages.success")
    @mock.patch("tethys_portal.middleware.isinstance")
    @mock.patch("tethys_portal.middleware.hasattr")
    @mock.patch("tethys_portal.middleware.redirect")
    def test_process_exception_isinstance_google(
        self,
        mock_redirect,
        mock_hasattr,
        mock_isinstance,
        mock_success,
        mock_pretty_output,
    ):
        mock_get_response = mock.MagicMock()
        mock_request = mock.MagicMock()
        mock_request.user.is_anonymous = True

        mock_exception = mock.MagicMock()
        mock_exception.backend.name = "google"
        mock_exception.code = "identity_in_use"

        mock_hasattr.return_value = True
        mock_isinstance.side_effect = False, True

        obj = TethysSocialAuthExceptionMiddleware(mock_get_response)

        obj.process_exception(mock_request, mock_exception)

        po_call_args = mock_pretty_output().__enter__().write.call_args_list
        self.assertEqual(1, len(po_call_args))
        self.assertIn("google", po_call_args[0][0][0])

        call_args = mock_success.call_args_list

        self.assertEqual(mock_request, call_args[0][0][0])

        self.assertEqual(
            "The Google account you tried to connect to has already been associated with another "
            "account.",
            call_args[0][0][1],
        )

        mock_redirect.assert_called_once_with("accounts:login")

    @mock.patch("tethys_portal.middleware.pretty_output")
    @mock.patch("tethys_portal.middleware.messages.success")
    @mock.patch("tethys_portal.middleware.isinstance")
    @mock.patch("tethys_portal.middleware.hasattr")
    @mock.patch("tethys_portal.middleware.redirect")
    def test_process_exception_isinstance_linkedin(
        self,
        mock_redirect,
        mock_hasattr,
        mock_isinstance,
        mock_success,
        mock_pretty_output,
    ):
        mock_get_response = mock.MagicMock()
        mock_request = mock.MagicMock()
        mock_request.user.is_anonymous = True

        mock_exception = mock.MagicMock()
        mock_exception.backend.name = "linkedin"
        mock_exception.code = "identity_in_use"

        mock_hasattr.return_value = True
        mock_isinstance.side_effect = False, True

        obj = TethysSocialAuthExceptionMiddleware(mock_get_response)

        obj.process_exception(mock_request, mock_exception)

        po_call_args = mock_pretty_output().__enter__().write.call_args_list
        self.assertEqual(1, len(po_call_args))
        self.assertIn("linkedin", po_call_args[0][0][0])

        call_args = mock_success.call_args_list

        self.assertEqual(mock_request, call_args[0][0][0])

        self.assertEqual(
            "The LinkedIn account you tried to connect to has already been associated with another "
            "account.",
            call_args[0][0][1],
        )

        mock_redirect.assert_called_once_with("accounts:login")

    @mock.patch("tethys_portal.middleware.pretty_output")
    @mock.patch("tethys_portal.middleware.messages.success")
    @mock.patch("tethys_portal.middleware.isinstance")
    @mock.patch("tethys_portal.middleware.hasattr")
    @mock.patch("tethys_portal.middleware.redirect")
    def test_process_exception_isinstance_hydroshare(
        self,
        mock_redirect,
        mock_hasattr,
        mock_isinstance,
        mock_success,
        mock_pretty_output,
    ):
        mock_get_response = mock.MagicMock()
        mock_request = mock.MagicMock()
        mock_request.user.is_anonymous = True

        mock_exception = mock.MagicMock()
        mock_exception.backend.name = "hydroshare"
        mock_exception.code = "identity_in_use"

        mock_hasattr.return_value = True
        mock_isinstance.side_effect = False, True

        obj = TethysSocialAuthExceptionMiddleware(mock_get_response)

        obj.process_exception(mock_request, mock_exception)

        po_call_args = mock_pretty_output().__enter__().write.call_args_list
        self.assertEqual(1, len(po_call_args))
        self.assertIn("hydroshare", po_call_args[0][0][0])

        call_args = mock_success.call_args_list

        self.assertEqual(mock_request, call_args[0][0][0])

        self.assertEqual(
            "The HydroShare account you tried to connect to has already been associated with "
            "another account.",
            call_args[0][0][1],
        )

        mock_redirect.assert_called_once_with("accounts:login")

    @mock.patch("tethys_portal.middleware.pretty_output")
    @mock.patch("tethys_portal.middleware.messages.success")
    @mock.patch("tethys_portal.middleware.isinstance")
    @mock.patch("tethys_portal.middleware.hasattr")
    @mock.patch("tethys_portal.middleware.redirect")
    def test_process_exception_isinstance_facebook(
        self,
        mock_redirect,
        mock_hasattr,
        mock_isinstance,
        mock_success,
        mock_pretty_output,
    ):
        mock_get_response = mock.MagicMock()
        mock_request = mock.MagicMock()
        mock_request.user.is_anonymous = True

        mock_exception = mock.MagicMock()
        mock_exception.backend.name = "facebook"
        mock_exception.code = "identity_in_use"

        mock_hasattr.return_value = True
        mock_isinstance.side_effect = False, True

        obj = TethysSocialAuthExceptionMiddleware(mock_get_response)

        obj.process_exception(mock_request, mock_exception)

        po_call_args = mock_pretty_output().__enter__().write.call_args_list
        self.assertEqual(1, len(po_call_args))
        self.assertIn("facebook", po_call_args[0][0][0])

        call_args = mock_success.call_args_list

        self.assertEqual(mock_request, call_args[0][0][0])

        self.assertEqual(
            "The Facebook account you tried to connect to has already been associated with "
            "another account.",
            call_args[0][0][1],
        )

        mock_redirect.assert_called_once_with("accounts:login")

    @mock.patch("tethys_portal.middleware.pretty_output")
    @mock.patch("tethys_portal.middleware.messages.success")
    @mock.patch("tethys_portal.middleware.isinstance")
    @mock.patch("tethys_portal.middleware.hasattr")
    @mock.patch("tethys_portal.middleware.redirect")
    def test_process_exception_isinstance_social(
        self,
        mock_redirect,
        mock_hasattr,
        mock_isinstance,
        mock_success,
        mock_pretty_output,
    ):
        mock_get_response = mock.MagicMock()
        mock_request = mock.MagicMock()
        mock_request.user.is_anonymous = False
        mock_request.user.username = "foo"

        mock_exception = mock.MagicMock()
        mock_exception.backend.name = "social"
        mock_exception.code = "identity_in_use"

        mock_hasattr.return_value = True
        mock_isinstance.side_effect = False, True

        obj = TethysSocialAuthExceptionMiddleware(mock_get_response)

        obj.process_exception(mock_request, mock_exception)

        po_call_args = mock_pretty_output().__enter__().write.call_args_list
        self.assertEqual(1, len(po_call_args))
        self.assertIn("social", po_call_args[0][0][0])

        call_args = mock_success.call_args_list

        self.assertEqual(mock_request, call_args[0][0][0])

        self.assertEqual(
            "The social account you tried to connect to has already been associated with "
            "another account.",
            call_args[0][0][1],
        )

        mock_redirect.assert_called_once_with("user:settings")

    @mock.patch("tethys_portal.middleware.messages.success")
    @mock.patch("tethys_portal.middleware.isinstance")
    @mock.patch("tethys_portal.middleware.hasattr")
    @mock.patch("tethys_portal.middleware.redirect")
    def test_process_exception_isinstance_exception_with_anonymous_user(
        self, mock_redirect, mock_hasattr, mock_isinstance, mock_success
    ):
        mock_get_response = mock.MagicMock()
        mock_request = mock.MagicMock()
        mock_request.user.is_anonymous = False
        mock_request.user.username = "foo"

        mock_exception = mock.MagicMock()
        mock_exception.backend.name = "social"
        mock_exception.code = "disconnect_disallowed"

        mock_hasattr.return_value = True
        mock_isinstance.side_effect = False, False, True

        obj = TethysSocialAuthExceptionMiddleware(mock_get_response)

        obj.process_exception(mock_request, mock_exception)

        call_args = mock_success.call_args_list

        self.assertEqual(mock_request, call_args[0][0][0])

        self.assertEqual(
            "Unable to disconnect from this social account.", call_args[0][0][1]
        )

        mock_redirect.assert_called_once_with("user:settings")

    @mock.patch("tethys_portal.middleware.messages.success")
    @mock.patch("tethys_portal.middleware.isinstance")
    @mock.patch("tethys_portal.middleware.hasattr")
    @mock.patch("tethys_portal.middleware.redirect")
    def test_process_exception_isinstance_exception_user(
        self, mock_redirect, mock_hasattr, mock_isinstance, mock_success
    ):
        mock_get_response = mock.MagicMock()
        mock_request = mock.MagicMock()
        mock_request.user.is_anonymous = True

        mock_exception = mock.MagicMock()
        mock_exception.backend.name = "social"
        mock_exception.code = "disconnect_disallowed"

        mock_hasattr.return_value = True
        mock_isinstance.side_effect = False, False, True

        obj = TethysSocialAuthExceptionMiddleware(mock_get_response)

        obj.process_exception(mock_request, mock_exception)

        call_args = mock_success.call_args_list

        self.assertEqual(mock_request, call_args[0][0][0])

        self.assertEqual(
            "Unable to disconnect from this social account.", call_args[0][0][1]
        )

        mock_redirect.assert_called_once_with("accounts:login")

    @mock.patch(
        "tethys_portal.middleware.NotAllowedToDisconnect", MockNotAllowedToDisconnect
    )
    def test_is_disconnect_disallowed_legacy(self):
        # social-auth-core version 5
        self.assertTrue(is_disconnect_disallowed(MockNotAllowedToDisconnect()))
        self.assertFalse(is_disconnect_disallowed(ValueError()))

    @mock.patch("tethys_portal.middleware.AuthPolicyError", MockAuthPolicyError)
    @mock.patch("tethys_portal.middleware.NotAllowedToDisconnect", None)
    def test_is_disconnect_disallowed_policy_error(self):
        # social-auth-core version 6
        self.assertTrue(
            is_disconnect_disallowed(MockAuthPolicyError("disconnect_disallowed"))
        )
        self.assertFalse(is_disconnect_disallowed(MockAuthPolicyError("other_policy")))
        self.assertFalse(is_disconnect_disallowed(ValueError()))

    @mock.patch("tethys_portal.middleware.AuthAssociationError", None)
    @mock.patch(
        "tethys_portal.middleware.AuthAlreadyAssociated", MockAuthAlreadyAssociated
    )
    def test_is_identity_in_use_legacy(self):
        # social-auth-core version 5
        self.assertTrue(is_identity_in_use(MockAuthAlreadyAssociated()))
        self.assertFalse(is_identity_in_use(ValueError()))

    @mock.patch(
        "tethys_portal.middleware.AuthAssociationError", MockAuthAssociationError
    )
    def test_is_identity_in_use_association_error(self):
        # social-auth-core version 6
        self.assertTrue(
            is_identity_in_use(MockAuthAssociationError(code="identity_in_use"))
        )
        self.assertFalse(
            is_identity_in_use(
                MockAuthAssociationError(code="identifier_migration_conflict")
            )
        )
        self.assertFalse(
            is_identity_in_use(MockAuthAssociationError(code="email_in_use"))
        )
        self.assertFalse(is_identity_in_use(ValueError()))

    @mock.patch("tethys_portal.middleware.pretty_output")
    @mock.patch("tethys_portal.middleware.messages.success")
    @mock.patch("tethys_portal.middleware.redirect")
    @mock.patch("tethys_portal.middleware.hasattr", return_value=True)
    @mock.patch("tethys_portal.middleware.AuthPolicyError", MockAuthPolicyError)
    @mock.patch("tethys_portal.middleware.NotAllowedToDisconnect", None)
    @mock.patch(
        "tethys_portal.middleware.AuthAssociationError", MockAuthAssociationError
    )
    def test_process_exception_identifier_migration_conflict(
        self, _, mock_redirect, mock_success, mock_pretty_output
    ):
        mock_request = mock.MagicMock()
        mock_request.user.is_anonymous = True
        exception = MockAuthAssociationError(code="identifier_migration_conflict")

        obj = TethysSocialAuthExceptionMiddleware(mock.MagicMock())
        ret = obj.process_exception(mock_request, exception)

        self.assertIsNone(ret)
        mock_success.assert_not_called()
        mock_redirect.assert_not_called()
        mock_pretty_output.assert_not_called()

    @mock.patch("tethys_portal.middleware.pretty_output")
    @mock.patch("tethys_portal.middleware.messages.success")
    @mock.patch("tethys_portal.middleware.redirect")
    @mock.patch("tethys_portal.middleware.hasattr", return_value=True)
    @mock.patch(
        "tethys_portal.middleware.AuthAssociationError", MockAuthAssociationError
    )
    def test_process_exception_identity_in_use_v6(
        self, _, mock_redirect, mock_success, __
    ):
        mock_request = mock.MagicMock()
        mock_request.user.is_anonymous = True
        exception = MockAuthAssociationError(code="identity_in_use")

        obj = TethysSocialAuthExceptionMiddleware(mock.MagicMock())
        obj.process_exception(mock_request, exception)

        self.assertEqual(
            "The Google account you tried to connect to has already been associated with another "
            "account.",
            mock_success.call_args[0][1],
        )
        mock_redirect.assert_called_once_with("accounts:login")

    @mock.patch("tethys_portal.middleware.pretty_output")
    @mock.patch("tethys_portal.middleware.messages.success")
    @mock.patch("tethys_portal.middleware.redirect")
    @mock.patch("tethys_portal.middleware.hasattr", return_value=True)
    @mock.patch("tethys_portal.middleware.AuthAssociationError", None)
    @mock.patch(
        "tethys_portal.middleware.AuthAlreadyAssociated", MockAuthAlreadyAssociated
    )
    def test_process_exception_already_associated_v5(
        self, _, mock_redirect, mock_success, __
    ):
        mock_request = mock.MagicMock()
        mock_request.user.is_anonymous = False
        exception = MockAuthAlreadyAssociated(backend_name="linkedin")

        obj = TethysSocialAuthExceptionMiddleware(mock.MagicMock())
        obj.process_exception(mock_request, exception)

        self.assertEqual(
            "The LinkedIn account you tried to connect to has already been associated with "
            "another account.",
            mock_success.call_args[0][1],
        )
        mock_redirect.assert_called_once_with("user:settings")

    @mock.patch("tethys_portal.middleware.get_active_app")
    def test_app_access_app_none(self, mock_app):
        mock_app.return_value = None
        mock_request = mock.MagicMock()
        mock_request.return_value = True

        obj = TethysAppAccessMiddleware(mock_request)
        result = obj.__call__(mock_request)

        self.assertTrue(result)

    @mock.patch("tethys_portal.middleware.handler_404")
    @mock.patch("tethys_portal.middleware.get_active_app")
    def test_app_access_disabled(self, mock_app, mock_404):
        mock_app.return_value = mock.MagicMock(enabled=False)
        mock_request1 = mock.MagicMock()

        obj1 = TethysAppAccessMiddleware(mock_request1)
        obj1.__call__(mock_request1)

        self.assertEqual(
            mock_404.call_args_list[0][0][2],
            "This app is disabled. A user with admin permissions can "
            "enable this app from the app settings page.",
        )

        mock_request2 = mock.MagicMock()
        mock_request2.user.is_staff = False

        obj2 = TethysAppAccessMiddleware(mock_request2)
        obj2.__call__(mock_request2)

        self.assertEqual(mock_404.call_args_list[0][0][1], PermissionDenied)

    @mock.patch("tethys_portal.middleware.user_can_access_app")
    @mock.patch("tethys_portal.middleware.get_active_app")
    def test_app_access_has_permission(self, mock_app, mock_has_perm):
        mock_app.return_value = mock.MagicMock(enabled=True)
        mock_request = mock.MagicMock()

        obj = TethysAppAccessMiddleware(mock_request)
        obj.__call__(mock_request)

        self.assertEqual(mock_has_perm.call_args_list[0][0][1], mock_app())

    @mock.patch("tethys_portal.middleware.handler_404")
    @mock.patch("tethys_portal.middleware.user_can_access_app")
    @mock.patch("tethys_portal.middleware.get_active_app")
    def test_app_access_no_permission(self, mock_app, mock_has_perm, mock_404):
        mock_app.return_value = mock.MagicMock(enabled=True)
        mock_request = mock.MagicMock()
        mock_has_perm.return_value = False

        obj = TethysAppAccessMiddleware(mock_request)
        obj.__call__(mock_request)

        self.assertEqual(mock_404.call_args_list[0][0][1], PermissionDenied)

    @staticmethod
    def mock_request_with_user(path="/apps", with_sso=False, is_staff=False):
        """
        Build a mock request with a mock user.
        """
        mock_request = mock.MagicMock(path=path)
        mock_request.user = mock.MagicMock(is_staff=is_staff)
        mock_request.user.social_auth.count = mock.MagicMock(
            return_value=1 if with_sso else 0
        )
        return mock_request

    @mock.patch("tethys_portal.middleware.redirect")
    @mock.patch("tethys_portal.middleware.has_mfa")
    @mock.patch("tethys_portal.middleware.settings")
    def test_mfa_required_all_true__normal_user(
        self, mock_settings, mock_has_mfa, mock_redirect
    ):
        mock_settings.MFA_REQUIRED = True
        mock_settings.SSO_MFA_REQUIRED = True
        mock_settings.ADMIN_MFA_REQUIRED = True
        mock_get_response = mock.MagicMock()
        mock_request = self.mock_request_with_user()

        mock_has_mfa.return_value = False

        TethysMfaRequiredMiddleware(mock_get_response)(mock_request)

        # required for all users
        mock_redirect.assert_called_once_with("mfa_home")

    @mock.patch("tethys_portal.middleware.redirect")
    @mock.patch("tethys_portal.middleware.has_mfa")
    @mock.patch("tethys_portal.middleware.settings")
    def test_mfa_required_all_true__sso_user(
        self, mock_settings, mock_has_mfa, mock_redirect
    ):
        mock_settings.MFA_REQUIRED = True
        mock_settings.SSO_MFA_REQUIRED = True
        mock_settings.ADMIN_MFA_REQUIRED = True
        mock_get_response = mock.MagicMock()
        mock_request = self.mock_request_with_user(with_sso=True)

        mock_has_mfa.return_value = False

        TethysMfaRequiredMiddleware(mock_get_response)(mock_request)

        # required for all users
        mock_redirect.assert_called_once_with("mfa_home")

    @mock.patch("tethys_portal.middleware.redirect")
    @mock.patch("tethys_portal.middleware.has_mfa")
    @mock.patch("tethys_portal.middleware.settings")
    def test_mfa_required_all_true__staff_user(
        self, mock_settings, mock_has_mfa, mock_redirect
    ):
        mock_settings.MFA_REQUIRED = True
        mock_settings.SSO_MFA_REQUIRED = True
        mock_settings.ADMIN_MFA_REQUIRED = True
        mock_get_response = mock.MagicMock()
        mock_request = self.mock_request_with_user(is_staff=True)

        mock_has_mfa.return_value = False

        TethysMfaRequiredMiddleware(mock_get_response)(mock_request)

        # required for all users
        mock_redirect.assert_called_once_with("mfa_home")

    @mock.patch("tethys_portal.middleware.redirect")
    @mock.patch("tethys_portal.middleware.has_mfa")
    @mock.patch("tethys_portal.middleware.settings")
    def test_mfa_required__all_false__normal_user(
        self, mock_settings, mock_has_mfa, mock_redirect
    ):
        mock_settings.MFA_REQUIRED = False
        mock_settings.SSO_MFA_REQUIRED = False
        mock_settings.ADMIN_MFA_REQUIRED = False
        mock_get_response = mock.MagicMock()
        mock_request = self.mock_request_with_user()

        mock_has_mfa.return_value = False

        TethysMfaRequiredMiddleware(mock_get_response)(mock_request)

        # not required
        mock_redirect.assert_not_called()

    @mock.patch("tethys_portal.middleware.redirect")
    @mock.patch("tethys_portal.middleware.has_mfa")
    @mock.patch("tethys_portal.middleware.settings")
    def test_mfa_required__all_false__sso_user(
        self, mock_settings, mock_has_mfa, mock_redirect
    ):
        mock_settings.MFA_REQUIRED = False
        mock_settings.SSO_MFA_REQUIRED = False
        mock_settings.ADMIN_MFA_REQUIRED = False
        mock_get_response = mock.MagicMock()
        mock_request = self.mock_request_with_user(with_sso=True)

        mock_has_mfa.return_value = False

        TethysMfaRequiredMiddleware(mock_get_response)(mock_request)

        # not required
        mock_redirect.assert_not_called()

    @mock.patch("tethys_portal.middleware.redirect")
    @mock.patch("tethys_portal.middleware.has_mfa")
    @mock.patch("tethys_portal.middleware.settings")
    def test_mfa_required__all_false__staff_user(
        self, mock_settings, mock_has_mfa, mock_redirect
    ):
        mock_settings.MFA_REQUIRED = False
        mock_settings.SSO_MFA_REQUIRED = False
        mock_settings.ADMIN_MFA_REQUIRED = False
        mock_get_response = mock.MagicMock()
        mock_request = self.mock_request_with_user(is_staff=True)

        mock_has_mfa.return_value = False

        TethysMfaRequiredMiddleware(mock_get_response)(mock_request)

        # not required
        mock_redirect.assert_not_called()

    @mock.patch("tethys_portal.middleware.redirect")
    @mock.patch("tethys_portal.middleware.has_mfa")
    @mock.patch("tethys_portal.middleware.settings")
    def test_mfa_required__mfa_required_false__normal_user(
        self, mock_settings, mock_has_mfa, mock_redirect
    ):
        mock_settings.MFA_REQUIRED = False
        mock_settings.SSO_MFA_REQUIRED = True
        mock_settings.ADMIN_MFA_REQUIRED = True
        mock_get_response = mock.MagicMock()
        mock_request = self.mock_request_with_user()

        mock_has_mfa.return_value = False

        TethysMfaRequiredMiddleware(mock_get_response)(mock_request)

        # not required for all users user
        mock_redirect.assert_not_called()

    @mock.patch("tethys_portal.middleware.redirect")
    @mock.patch("tethys_portal.middleware.has_mfa")
    @mock.patch("tethys_portal.middleware.settings")
    def test_mfa_required__mfa_required_false__sso_user(
        self, mock_settings, mock_has_mfa, mock_redirect
    ):
        mock_settings.MFA_REQUIRED = False
        mock_settings.SSO_MFA_REQUIRED = True
        mock_settings.ADMIN_MFA_REQUIRED = True
        mock_get_response = mock.MagicMock()
        mock_request = self.mock_request_with_user(with_sso=True)

        mock_has_mfa.return_value = False

        TethysMfaRequiredMiddleware(mock_get_response)(mock_request)

        # not required for all users user
        mock_redirect.assert_not_called()

    @mock.patch("tethys_portal.middleware.redirect")
    @mock.patch("tethys_portal.middleware.has_mfa")
    @mock.patch("tethys_portal.middleware.settings")
    def test_mfa_required__mfa_required_false__staff_user(
        self, mock_settings, mock_has_mfa, mock_redirect
    ):
        mock_settings.MFA_REQUIRED = False
        mock_settings.SSO_MFA_REQUIRED = True
        mock_settings.ADMIN_MFA_REQUIRED = True
        mock_get_response = mock.MagicMock()
        mock_request = self.mock_request_with_user(is_staff=True)

        mock_has_mfa.return_value = False

        TethysMfaRequiredMiddleware(mock_get_response)(mock_request)

        # not required for all users user
        mock_redirect.assert_not_called()

    @mock.patch("tethys_portal.middleware.redirect")
    @mock.patch("tethys_portal.middleware.has_mfa")
    @mock.patch("tethys_portal.middleware.settings")
    def test_mfa_required__sso_mfa_required_false__normal_user(
        self, mock_settings, mock_has_mfa, mock_redirect
    ):
        mock_settings.MFA_REQUIRED = True
        mock_settings.SSO_MFA_REQUIRED = False
        mock_settings.ADMIN_MFA_REQUIRED = True
        mock_get_response = mock.MagicMock()
        mock_request = self.mock_request_with_user()

        mock_has_mfa.return_value = False

        TethysMfaRequiredMiddleware(mock_get_response)(mock_request)

        # required for non-sso users
        mock_redirect.assert_called_once_with("mfa_home")

    @mock.patch("tethys_portal.middleware.redirect")
    @mock.patch("tethys_portal.middleware.has_mfa")
    @mock.patch("tethys_portal.middleware.settings")
    def test_mfa_required__sso_mfa_required_false__sso_user(
        self, mock_settings, mock_has_mfa, mock_redirect
    ):
        mock_settings.MFA_REQUIRED = True
        mock_settings.SSO_MFA_REQUIRED = False
        mock_settings.ADMIN_MFA_REQUIRED = True
        mock_get_response = mock.MagicMock()
        mock_request = self.mock_request_with_user(with_sso=True)

        mock_has_mfa.return_value = False

        TethysMfaRequiredMiddleware(mock_get_response)(mock_request)

        # not required for SSO user
        mock_redirect.assert_not_called()

    @mock.patch("tethys_portal.middleware.redirect")
    @mock.patch("tethys_portal.middleware.has_mfa")
    @mock.patch("tethys_portal.middleware.settings")
    def test_mfa_required__sso_mfa_required_false__staff_user(
        self, mock_settings, mock_has_mfa, mock_redirect
    ):
        mock_settings.MFA_REQUIRED = True
        mock_settings.SSO_MFA_REQUIRED = False
        mock_settings.ADMIN_MFA_REQUIRED = True
        mock_get_response = mock.MagicMock()
        mock_request = self.mock_request_with_user(is_staff=True)

        mock_has_mfa.return_value = False

        TethysMfaRequiredMiddleware(mock_get_response)(mock_request)

        # required for admins/staff user
        mock_redirect.assert_called_once_with("mfa_home")

    @mock.patch("tethys_portal.middleware.redirect")
    @mock.patch("tethys_portal.middleware.has_mfa")
    @mock.patch("tethys_portal.middleware.settings")
    def test_mfa_required__admin_mfa_required_false__normal_user(
        self, mock_settings, mock_has_mfa, mock_redirect
    ):
        mock_settings.MFA_REQUIRED = True
        mock_settings.SSO_MFA_REQUIRED = True
        mock_settings.ADMIN_MFA_REQUIRED = False
        mock_get_response = mock.MagicMock()
        mock_request = self.mock_request_with_user()

        mock_has_mfa.return_value = False

        TethysMfaRequiredMiddleware(mock_get_response)(mock_request)

        # required for non admin/staff user
        mock_redirect.assert_called_once_with("mfa_home")

    @mock.patch("tethys_portal.middleware.redirect")
    @mock.patch("tethys_portal.middleware.has_mfa")
    @mock.patch("tethys_portal.middleware.settings")
    def test_mfa_required__admin_mfa_required_false__sso_user(
        self, mock_settings, mock_has_mfa, mock_redirect
    ):
        mock_settings.MFA_REQUIRED = True
        mock_settings.SSO_MFA_REQUIRED = True
        mock_settings.ADMIN_MFA_REQUIRED = False
        mock_get_response = mock.MagicMock()
        mock_request = self.mock_request_with_user(with_sso=True)

        mock_has_mfa.return_value = False

        TethysMfaRequiredMiddleware(mock_get_response)(mock_request)

        # required for sso users
        mock_redirect.assert_called_once_with("mfa_home")

    @mock.patch("tethys_portal.middleware.redirect")
    @mock.patch("tethys_portal.middleware.has_mfa")
    @mock.patch("tethys_portal.middleware.settings")
    def test_mfa_required__admin_mfa_required_false__admin_user(
        self, mock_settings, mock_has_mfa, mock_redirect
    ):
        mock_settings.MFA_REQUIRED = True
        mock_settings.SSO_MFA_REQUIRED = True
        mock_settings.ADMIN_MFA_REQUIRED = False
        mock_get_response = mock.MagicMock()
        mock_request = self.mock_request_with_user(is_staff=True)

        mock_has_mfa.return_value = False

        TethysMfaRequiredMiddleware(mock_get_response)(mock_request)

        # not required for admin/staff user
        mock_redirect.assert_not_called()

    @mock.patch("tethys_portal.middleware.redirect")
    @mock.patch("tethys_portal.middleware.has_mfa")
    @mock.patch("tethys_portal.middleware.settings")
    def test_mfa_required_excluded_paths(
        self, mock_settings, mock_has_mfa, mock_redirect
    ):
        mock_settings.MFA_REQUIRED = True
        mock_settings.SSO_MFA_REQUIRED = True
        mock_settings.ADMIN_MFA_REQUIRED = True
        mock_has_mfa.return_value = False
        mock_get_response = mock.MagicMock()

        excluded_paths = [
            "/",
            "/accounts/login/",
            "/accounts/logout/",
            "/oauth2/foo/",
            "/user/bar/",
            "/captcha/jar/",
            "/devices/123/",
            "/mfa/add/",
        ]

        for path in excluded_paths:
            mock_request = self.mock_request_with_user(path=path)
            TethysMfaRequiredMiddleware(mock_get_response)(mock_request)

            # do not react on these paths
            mock_redirect.assert_not_called()

    @mock.patch("tethys_portal.middleware.TokenAuthentication.authenticate")
    @mock.patch("tethys_portal.middleware.redirect")
    @mock.patch("tethys_portal.middleware.has_mfa")
    @mock.patch("tethys_portal.middleware.settings")
    def test_mfa_required_all_true__valid_token__normal_user(
        self, mock_settings, mock_has_mfa, mock_redirect, _
    ):
        mock_settings.MFA_REQUIRED = True
        mock_settings.SSO_MFA_REQUIRED = True
        mock_settings.ADMIN_MFA_REQUIRED = True
        mock_get_response = mock.MagicMock()
        mock_request = self.mock_request_with_user()
        mock_request.headers = {"Authorization": "Token abcdefghijklmnopqrstuvwxyz"}

        mock_has_mfa.return_value = False

        TethysMfaRequiredMiddleware(mock_get_response)(mock_request)

        # not required for valid token
        mock_redirect.assert_not_called()

    @mock.patch("tethys_portal.middleware.TokenAuthentication.authenticate")
    @mock.patch("tethys_portal.middleware.redirect")
    @mock.patch("tethys_portal.middleware.has_mfa")
    @mock.patch("tethys_portal.middleware.settings")
    def test_mfa_required_all_true__valid_token__sso_user(
        self, mock_settings, mock_has_mfa, mock_redirect, _
    ):
        mock_settings.MFA_REQUIRED = True
        mock_settings.SSO_MFA_REQUIRED = True
        mock_settings.ADMIN_MFA_REQUIRED = True
        mock_get_response = mock.MagicMock()
        mock_request = self.mock_request_with_user(with_sso=True)
        mock_request.headers = {"Authorization": "Token abcdefghijklmnopqrstuvwxyz"}

        mock_has_mfa.return_value = False

        TethysMfaRequiredMiddleware(mock_get_response)(mock_request)

        # not required for valid token
        mock_redirect.assert_not_called()

    @mock.patch("tethys_portal.middleware.TokenAuthentication.authenticate")
    @mock.patch("tethys_portal.middleware.redirect")
    @mock.patch("tethys_portal.middleware.has_mfa")
    @mock.patch("tethys_portal.middleware.settings")
    def test_mfa_required_all_true__valid_token__staff_user(
        self, mock_settings, mock_has_mfa, mock_redirect, _
    ):
        mock_settings.MFA_REQUIRED = True
        mock_settings.SSO_MFA_REQUIRED = True
        mock_settings.ADMIN_MFA_REQUIRED = True
        mock_get_response = mock.MagicMock()
        mock_request = self.mock_request_with_user(is_staff=True)
        mock_request.headers = {"Authorization": "Token abcdefghijklmnopqrstuvwxyz"}

        mock_has_mfa.return_value = False

        TethysMfaRequiredMiddleware(mock_get_response)(mock_request)

        # not required for valid token
        mock_redirect.assert_not_called()

    @mock.patch("tethys_portal.middleware.TokenAuthentication.authenticate")
    @mock.patch("tethys_portal.middleware.redirect")
    @mock.patch("tethys_portal.middleware.has_mfa")
    @mock.patch("tethys_portal.middleware.settings")
    def test_mfa_required_all_true__invalid_token__normal_user(
        self, mock_settings, mock_has_mfa, mock_redirect, mock_authenticate
    ):
        mock_settings.MFA_REQUIRED = True
        mock_settings.SSO_MFA_REQUIRED = True
        mock_settings.ADMIN_MFA_REQUIRED = True
        mock_get_response = mock.MagicMock()
        mock_request = self.mock_request_with_user()
        mock_request.headers = {"Authorization": "Token abcdefghijklmnopqrstuvwxyz"}
        mock_authenticate.side_effect = AuthenticationFailed

        mock_has_mfa.return_value = False

        TethysMfaRequiredMiddleware(mock_get_response)(mock_request)

        # required for all users
        mock_redirect.assert_called_once_with("mfa_home")

    @mock.patch("tethys_portal.middleware.TokenAuthentication.authenticate")
    @mock.patch("tethys_portal.middleware.redirect")
    @mock.patch("tethys_portal.middleware.has_mfa")
    @mock.patch("tethys_portal.middleware.settings")
    def test_mfa_required_all_true__invalid_token__sso_user(
        self, mock_settings, mock_has_mfa, mock_redirect, mock_authenticate
    ):
        mock_settings.MFA_REQUIRED = True
        mock_settings.SSO_MFA_REQUIRED = True
        mock_settings.ADMIN_MFA_REQUIRED = True
        mock_get_response = mock.MagicMock()
        mock_request = self.mock_request_with_user(with_sso=True)
        mock_request.headers = {"Authorization": "Token abcdefghijklmnopqrstuvwxyz"}
        mock_authenticate.side_effect = AuthenticationFailed

        mock_has_mfa.return_value = False

        TethysMfaRequiredMiddleware(mock_get_response)(mock_request)

        # required for all users
        mock_redirect.assert_called_once_with("mfa_home")

    @mock.patch("tethys_portal.middleware.TokenAuthentication.authenticate")
    @mock.patch("tethys_portal.middleware.redirect")
    @mock.patch("tethys_portal.middleware.has_mfa")
    @mock.patch("tethys_portal.middleware.settings")
    def test_mfa_required_all_true__invalid_token__staff_user(
        self, mock_settings, mock_has_mfa, mock_redirect, mock_authenticate
    ):
        mock_settings.MFA_REQUIRED = True
        mock_settings.SSO_MFA_REQUIRED = True
        mock_settings.ADMIN_MFA_REQUIRED = True
        mock_get_response = mock.MagicMock()
        mock_request = self.mock_request_with_user(is_staff=True)
        mock_request.headers = {"Authorization": "Token abcdefghijklmnopqrstuvwxyz"}
        mock_authenticate.side_effect = AuthenticationFailed

        mock_has_mfa.return_value = False

        TethysMfaRequiredMiddleware(mock_get_response)(mock_request)

        # required for all users
        mock_redirect.assert_called_once_with("mfa_home")

    @mock.patch("tethys_portal.middleware.resolve")
    @mock.patch("tethys_portal.middleware.redirect")
    @mock.patch("tethys_portal.middleware.has_mfa")
    @mock.patch("tethys_portal.middleware.settings")
    def test_mfa_required_exempt_view(
        self, mock_settings, mock_has_mfa, mock_redirect, mock_resolve
    ):
        def exempt_view(request):
            pass

        exempt_view.mfa_exempt = True

        mock_settings.MFA_REQUIRED = True
        mock_settings.SSO_MFA_REQUIRED = True
        mock_settings.ADMIN_MFA_REQUIRED = True
        mock_has_mfa.return_value = False
        mock_resolve.return_value = mock.MagicMock(func=exempt_view)
        mock_get_response = mock.MagicMock()
        mock_request = self.mock_request_with_user(path="/basemaps/job-complete/")

        ret = TethysMfaRequiredMiddleware(mock_get_response)(mock_request)

        mock_resolve.assert_called_once_with(
            mock_request.path_info, mock_request.urlconf
        )
        mock_has_mfa.assert_not_called()
        mock_redirect.assert_not_called()
        mock_get_response.assert_called_once_with(mock_request)
        self.assertEqual(mock_get_response.return_value, ret)

    @mock.patch("tethys_portal.middleware.resolve")
    @mock.patch("tethys_portal.middleware.redirect")
    @mock.patch("tethys_portal.middleware.has_mfa")
    @mock.patch("tethys_portal.middleware.settings")
    def test_mfa_required_non_exempt_view(
        self, mock_settings, mock_has_mfa, mock_redirect, mock_resolve
    ):
        def normal_view(request):
            pass

        mock_settings.MFA_REQUIRED = True
        mock_settings.SSO_MFA_REQUIRED = True
        mock_settings.ADMIN_MFA_REQUIRED = True
        mock_has_mfa.return_value = False
        mock_resolve.return_value = mock.MagicMock(func=normal_view)
        mock_get_response = mock.MagicMock()
        mock_request = self.mock_request_with_user(path="/basemaps/1/status/")

        TethysMfaRequiredMiddleware(mock_get_response)(mock_request)

        mock_redirect.assert_called_once_with("mfa_home")
        mock_get_response.assert_not_called()

    @mock.patch("tethys_portal.middleware.resolve")
    @mock.patch("tethys_portal.middleware.redirect")
    @mock.patch("tethys_portal.middleware.has_mfa")
    @mock.patch("tethys_portal.middleware.settings")
    def test_mfa_required_unresolved_path(
        self, mock_settings, mock_has_mfa, mock_redirect, mock_resolve
    ):
        mock_settings.MFA_REQUIRED = True
        mock_settings.SSO_MFA_REQUIRED = True
        mock_settings.ADMIN_MFA_REQUIRED = True
        mock_has_mfa.return_value = False
        mock_resolve.side_effect = Resolver404
        mock_get_response = mock.MagicMock()
        mock_request = self.mock_request_with_user(path="/no/such/page/")

        TethysMfaRequiredMiddleware(mock_get_response)(mock_request)

        mock_redirect.assert_called_once_with("mfa_home")

    @mock.patch("tethys_portal.middleware.resolve")
    @mock.patch("tethys_portal.middleware.redirect")
    @mock.patch("tethys_portal.middleware.has_mfa")
    @mock.patch("tethys_portal.middleware.settings")
    def test_mfa_not_required_no_mfa_required(
        self, mock_settings, mock_has_mfa, mock_redirect, mock_resolve
    ):
        mock_settings.MFA_REQUIRED = False
        mock_settings.SSO_MFA_REQUIRED = False
        mock_settings.ADMIN_MFA_REQUIRED = False
        mock_get_response = mock.MagicMock()
        mock_request = self.mock_request_with_user()

        TethysMfaRequiredMiddleware(mock_get_response)(mock_request)

        mock_resolve.assert_not_called()
        mock_redirect.assert_not_called()
        mock_get_response.assert_called_once_with(mock_request)

    def test_oauth_required_init(self):
        mock_get_response = mock.MagicMock()
        obj = TethysOauth2RequiredMiddleware(mock_get_response)
        self.assertEqual(obj.get_response, mock_get_response)

    def test_oauth_required_no_requirements(self):
        mock_get_response = mock.MagicMock()
        mock_request = mock.MagicMock()
        TethysOauth2RequiredMiddleware(mock_get_response)(mock_request)
        mock_get_response.assert_called_once_with(mock_request)

    @mock.patch("tethys_portal.middleware.get_active_app")
    @mock.patch("tethys_portal.middleware.settings")
    def test_oauth_required_no_active_app(self, mock_settings, mock_gap):
        mock_get_response = mock.MagicMock()
        mock_gap.return_value = None
        mock_request = mock.MagicMock()
        TethysOauth2RequiredMiddleware(mock_get_response)(mock_request)
        mock_get_response.assert_called_once_with(mock_request)

    @mock.patch("tethys_portal.middleware.get_active_app")
    def test_oauth_required_no_requirements_for_app(self, mock_gap):
        mock_get_response = mock.MagicMock()
        mock_gap.return_value = mock.MagicMock(package="test_package")
        mock_request = mock.MagicMock()
        TethysOauth2RequiredMiddleware(mock_get_response)(mock_request)
        mock_get_response.assert_called_once_with(mock_request)

    @mock.patch("tethys_portal.middleware.get_configured_oauth2_providers")
    @mock.patch("tethys_portal.middleware.get_active_app")
    def test_oauth_required_has_provider(self, mock_gap, mock_gcop):
        mock_get_response = mock.MagicMock()
        mock_gap.return_value = mock.MagicMock(
            package="test_package", required_oauth2_providers=["test_value"]
        )
        mock_gcop.return_value = ["test_value"]
        mock_request = mock.MagicMock()
        mock_request.user.social_auth.filter.return_value.exists.return_value = True
        TethysOauth2RequiredMiddleware(mock_get_response)(mock_request)
        mock_get_response.assert_called_once_with(mock_request)
        mock_request.user.social_auth.filter.assert_called_once_with(
            provider="test_value"
        )

    @mock.patch("tethys_portal.middleware.get_configured_oauth2_providers")
    @mock.patch("tethys_portal.middleware.get_active_app")
    @mock.patch("tethys_portal.middleware.messages.error")
    @mock.patch("tethys_portal.middleware.logger")
    def test_oauth_required_unconfigured_providers(
        self, mock_logger, mock_messages, mock_gap, mock_gcop
    ):
        mock_get_response = mock.MagicMock()
        mock_gap.return_value = mock.MagicMock(
            package="test_package", required_oauth2_providers=["test_provider"]
        )
        mock_gcop.return_value = ["configured_provider"]

        mock_request = mock.MagicMock()

        TethysOauth2RequiredMiddleware(mock_get_response)(mock_request)
        mock_logger.warning.assert_called_with(
            "The following required OAuth2 providers are not configured: test_provider"
        )
        mock_messages.assert_called_with(
            mock_request,
            "The required OAuth2 provider 'test_provider' is not configured on this portal. Please contact your portal administrator.",
        )

        mock_gap.return_value = mock.MagicMock(
            package="test_package",
            required_oauth2_providers=["test_provider1", "test_provider2"],
        )
        TethysOauth2RequiredMiddleware(mock_get_response)(mock_request)
        mock_logger.warning.assert_called_with(
            "The following required OAuth2 providers are not configured: test_provider1, test_provider2"
        )
        mock_messages.assert_called_with(
            mock_request,
            "The required OAuth2 providers test_provider1 and test_provider2 are not configured on this portal. Please contact your portal administrator.",
        )

        mock_gap.return_value = mock.MagicMock(
            package="test_package",
            required_oauth2_providers=[
                "test_provider1",
                "test_provider2",
                "test_provider3",
            ],
        )
        TethysOauth2RequiredMiddleware(mock_get_response)(mock_request)
        mock_logger.warning.assert_called_with(
            "The following required OAuth2 providers are not configured: test_provider1, test_provider2, test_provider3"
        )
        mock_messages.assert_called_with(
            mock_request,
            "The required OAuth2 providers test_provider1, test_provider2, and test_provider3 are not configured on this portal. Please contact your portal administrator.",
        )

    @mock.patch("tethys_portal.middleware.get_configured_oauth2_providers")
    @mock.patch("tethys_portal.middleware.urlencode")
    @mock.patch("tethys_portal.middleware.reverse")
    @mock.patch("tethys_portal.middleware.messages.info")
    @mock.patch("tethys_portal.middleware.redirect")
    @mock.patch("tethys_portal.middleware.get_active_app")
    def test_oauth_required_no_provider(
        self,
        mock_gap,
        mock_redirect,
        mock_messages,
        mock_reverse,
        mock_urlencode,
        mock_gcop,
    ):
        mock_get_response = mock.MagicMock()
        mock_gap.return_value = mock.MagicMock(
            package="test_package", required_oauth2_providers=["test_provider"]
        )
        mock_request = mock.MagicMock()
        mock_request.get_full_path.return_value = "/apps/test_package/test_path"
        mock_request.user.social_auth.filter.return_value.exists.return_value = False
        mock_reverse.return_value = "/user/settings/"
        mock_urlencode.return_value = "next=/apps/test_package/test_path"
        mock_gcop.return_value = ["test_provider"]
        TethysOauth2RequiredMiddleware(mock_get_response)(mock_request)
        mock_messages.assert_called_once_with(
            mock_request,
            "This application requires authenticating with test_provider. Please link your account.",
        )
        mock_reverse.assert_called_once_with("user:settings")
        mock_redirect.assert_called_with(
            f"{mock_reverse.return_value}?next=/apps/test_package/test_path"
        )
        mock_gap.return_value = mock.MagicMock(
            package="test_package",
            required_oauth2_providers=["test_provider1", "test_provider2"],
        )
        mock_gcop.return_value = ["test_provider1", "test_provider2"]
        TethysOauth2RequiredMiddleware(mock_get_response)(mock_request)
        mock_messages.assert_called_with(
            mock_request,
            "This application requires authenticating with test_provider1 and test_provider2. Please link your accounts.",
        )
        mock_gap.return_value = mock.MagicMock(
            package="test_package",
            required_oauth2_providers=[
                "test_provider1",
                "test_provider2",
                "test_provider3",
            ],
        )
        mock_gcop.return_value = ["test_provider1", "test_provider2", "test_provider3"]
        TethysOauth2RequiredMiddleware(mock_get_response)(mock_request)
        mock_messages.assert_called_with(
            mock_request,
            "This application requires authenticating with test_provider1, test_provider2, and test_provider3. Please link your accounts.",
        )

    @mock.patch("tethys_portal.middleware.urlencode")
    @mock.patch("tethys_portal.middleware.reverse")
    @mock.patch("tethys_portal.middleware.redirect")
    @mock.patch("tethys_portal.middleware.get_active_app")
    def test_oauth_required_user_not_authenticated(
        self,
        mock_gap,
        mock_redirect,
        mock_reverse,
        mock_urlencode,
    ):
        mock_get_response = mock.MagicMock()
        mock_gap.return_value = mock.MagicMock(package="test_package")
        mock_request = mock.MagicMock()
        mock_request.get_full_path.return_value = "/apps/test_package/test_path"
        mock_request.user.is_authenticated = False
        mock_reverse.return_value = "/accounts/login/"
        mock_urlencode.return_value = "next=/apps/test_package/test_path"
        TethysOauth2RequiredMiddleware(mock_get_response)(mock_request)
        mock_reverse.assert_called_once_with("accounts:login")
        mock_redirect.assert_called_once_with(
            f"{mock_reverse.return_value}?next=/apps/test_package/test_path"
        )
