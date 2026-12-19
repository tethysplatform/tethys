from datetime import timedelta
import importlib
import json
import pytest
from pathlib import Path
import sys
import unittest
from unittest import mock
from django.db.utils import ProgrammingError
from django.utils.html import format_html, escape
from django.shortcuts import reverse
from django.contrib.auth.models import User
from tethys_apps.admin import (
    TethysAppSettingInline,
    CustomSettingInline,
    SecretCustomSettingInline,
    JSONCustomSettingInline,
    DatasetServiceSettingInline,
    SpatialDatasetServiceSettingInline,
    SecureMapServiceSettingInline,
    WebProcessingServiceSettingInline,
    PersistentStoreConnectionSettingInline,
    PersistentStoreConnectionSettingForm,
    SchedulerSettingInline,
    PersistentStoreDatabaseSettingInline,
    PersistentStoreDatabaseSettingForm,
    PortalBasemapChoiceField,
    TethysAppAdmin,
    TethysExtensionAdmin,
    CustomUser,
    UserSocialAuthInline,
    TethysUserSocialAuthAdmin,
    make_gop_app_access_form,
    register_custom_group,
    register_user_keys_admin,
)
from tethys_quotas.admin import TethysAppQuotasSettingInline, UserQuotasSettingInline

from tethys_quotas.models import TethysAppQuota

from tethys_apps.models import (
    TethysApp,
    TethysExtension,
    CustomSetting,
    JSONCustomSetting,
    SecretCustomSetting,
    DatasetServiceSetting,
    SpatialDatasetServiceSetting,
    WebProcessingServiceSetting,
    SchedulerSetting,
    PersistentStoreConnectionSetting,
    PersistentStoreDatabaseSetting,
    ProxyApp,
)
from tethys_portal.optional_dependencies import has_module


def social_django_not_installed():
    """
    Make every ``social_django`` import fail, as if social-auth-app-django were
    not installed. Use it as a context manager: ``with social_django_not_installed():``.

    A ``None`` entry in ``sys.modules`` makes Python raise ImportError for that
    module. Submodules that are already loaded (e.g. ``social_django.models``)
    must be blocked too, or Python would just hand back the loaded copy.
    """
    blocked = {
        name: None
        for name in list(sys.modules)
        if name == "social_django" or name.startswith("social_django.")
    }
    blocked["social_django"] = None
    return mock.patch.dict(sys.modules, blocked)


def import_fresh_copy(module_name):
    """
    Import a new copy of ``module_name`` and return it. The copy every other
    test uses is put back afterwards, so nothing leaks between tests.
    """
    original = sys.modules.pop(module_name)
    try:
        return importlib.import_module(module_name)
    finally:
        sys.modules[module_name] = original
        parent_name, _, child_name = module_name.rpartition(".")
        setattr(sys.modules[parent_name], child_name, original)


from tethys_basemaps.models import PortalBasemap, BasemapCapture


class TestTethysAppAdmin(unittest.TestCase):
    def setUp(self):
        from tethys_apps.models import TethysApp

        self.src_dir = Path(__file__).parents[1]
        self.root_app_path = self.src_dir / "apps" / "tethysapp-test_app"
        self.app_model = TethysApp(name="admin_test_app", package="admin_test_app")
        self.app_model.save()
        self.proxy_app_model = ProxyApp(
            name="test_proxy", endpoint="http://test.endpoint"
        )
        self.proxy_app_model.save()

        from django.contrib.auth.models import Group, Permission

        app_content_type_id = TethysApp.get_content_type().id

        self.perm_model = Permission(
            name="Test Perm | Test",
            content_type_id=app_content_type_id,
            codename="test_perm:test",
        )
        self.perm_model.save()
        self.group_model = Group(name="test_group")
        self.group_model.save()

    def tearDown(self):
        self.app_model.delete()
        self.proxy_app_model.delete()
        self.perm_model.delete()
        self.group_model.delete()

    @pytest.mark.django_db
    def test_TethysAppSettingInline(self):
        expected_template = "tethys_portal/admin/edit_inline/tabular.html"
        TethysAppSettingInline.model = mock.MagicMock()
        ret = TethysAppSettingInline(mock.MagicMock(), mock.MagicMock())
        self.assertEqual(expected_template, ret.template)

    @pytest.mark.django_db
    def test_has_delete_permission(self):
        TethysAppSettingInline.model = mock.MagicMock()
        ret = TethysAppSettingInline(mock.MagicMock(), mock.MagicMock())
        self.assertFalse(
            ret.has_delete_permission(request=mock.MagicMock(), obj=mock.MagicMock())
        )

    @pytest.mark.django_db
    def test_has_add_permission(self):
        TethysAppSettingInline.model = mock.MagicMock()
        ret = TethysAppSettingInline(mock.MagicMock(), mock.MagicMock())
        self.assertFalse(
            ret.has_add_permission(request=mock.MagicMock(), obj=mock.MagicMock())
        )

    @pytest.mark.django_db
    def test_CustomSettingInline(self):
        expected_readonly_fields = ("name", "description", "type", "required")
        expected_fields = (
            "name",
            "description",
            "type",
            "value",
            "include_in_api",
            "required",
        )
        expected_model = CustomSetting

        ret = CustomSettingInline(mock.MagicMock(), mock.MagicMock())

        self.assertEqual(expected_readonly_fields, ret.readonly_fields)
        self.assertEqual(expected_fields, ret.fields)
        self.assertEqual(expected_model, ret.model)

    @pytest.mark.django_db
    def test_SecretCustomSettingInline(self):
        expected_readonly_fields = ("name", "description", "required")
        expected_fields = ("name", "description", "value", "include_in_api", "required")
        expected_model = SecretCustomSetting

        ret = SecretCustomSettingInline(mock.MagicMock(), mock.MagicMock())

        self.assertEqual(expected_readonly_fields, ret.readonly_fields)
        self.assertEqual(expected_fields, ret.fields)
        self.assertEqual(expected_model, ret.model)

    @pytest.mark.django_db
    def test_JSONCustomSettingInline(self):
        expected_readonly_fields = ("name", "description", "required")
        expected_fields = ("name", "description", "value", "include_in_api", "required")
        expected_model = JSONCustomSetting

        ret = JSONCustomSettingInline(mock.MagicMock(), mock.MagicMock())

        self.assertEqual(expected_readonly_fields, ret.readonly_fields)
        self.assertEqual(expected_fields, ret.fields)
        self.assertEqual(expected_model, ret.model)

    @pytest.mark.django_db
    def test_DatasetServiceSettingInline(self):
        expected_readonly_fields = ("name", "description", "required", "engine")
        expected_fields = (
            "name",
            "description",
            "dataset_service",
            "engine",
            "required",
        )
        expected_model = DatasetServiceSetting

        ret = DatasetServiceSettingInline(mock.MagicMock(), mock.MagicMock())

        self.assertEqual(expected_readonly_fields, ret.readonly_fields)
        self.assertEqual(expected_fields, ret.fields)
        self.assertEqual(expected_model, ret.model)

    @pytest.mark.django_db
    def test_SpatialDatasetServiceSettingInline(self):
        expected_readonly_fields = ("name", "description", "required", "engine")
        expected_fields = (
            "name",
            "description",
            "spatial_dataset_service",
            "engine",
            "required",
        )
        expected_model = SpatialDatasetServiceSetting

        ret = SpatialDatasetServiceSettingInline(mock.MagicMock(), mock.MagicMock())

        self.assertEqual(expected_readonly_fields, ret.readonly_fields)
        self.assertEqual(expected_fields, ret.fields)
        self.assertEqual(expected_model, ret.model)

    @pytest.mark.django_db
    def test_WebProcessingServiceSettingInline(self):
        expected_readonly_fields = ("name", "description", "required")
        expected_fields = ("name", "description", "web_processing_service", "required")
        expected_model = WebProcessingServiceSetting

        ret = WebProcessingServiceSettingInline(mock.MagicMock(), mock.MagicMock())

        self.assertEqual(expected_readonly_fields, ret.readonly_fields)
        self.assertEqual(expected_fields, ret.fields)
        self.assertEqual(expected_model, ret.model)

    @pytest.mark.django_db
    def test_SchedulerSettingInline(self):
        expected_readonly_fields = ("name", "description", "required", "engine")
        expected_fields = (
            "name",
            "description",
            "scheduler_service",
            "engine",
            "required",
        )
        expected_model = SchedulerSetting

        ret = SchedulerSettingInline(mock.MagicMock(), mock.MagicMock())

        self.assertEqual(expected_readonly_fields, ret.readonly_fields)
        self.assertEqual(expected_fields, ret.fields)
        self.assertEqual(expected_model, ret.model)

    @pytest.mark.django_db
    def test_PersistentStoreConnectionSettingInline(self):
        expected_readonly_fields = ("name", "description", "required")
        expected_fields = (
            "name",
            "description",
            "persistent_store_service_choice",
            "required",
        )
        expected_model = PersistentStoreConnectionSetting

        ret = PersistentStoreConnectionSettingInline(mock.MagicMock(), mock.MagicMock())

        self.assertEqual(expected_readonly_fields, ret.readonly_fields)
        self.assertEqual(expected_fields, ret.fields)
        self.assertEqual(expected_model, ret.model)

    @pytest.mark.django_db
    def test_PersistentStoreConnectionSettingForm_init_no_subclass_instances(self):
        form = PersistentStoreConnectionSettingForm()
        choices = form.fields["persistent_store_service_choice"].choices
        self.assertEqual(
            choices,
            [
                ("", "---------"),
            ],
        )

    @mock.patch(
        "django.contrib.contenttypes.models.ContentType.objects.get_for_model",
    )
    @pytest.mark.django_db
    def test_PersistentStoreConnectionSettingForm_init_with_subclass_instances(
        self, mock_get_for_model
    ):
        mock_sqlite_subclass = mock.MagicMock()
        mock_sqlite_subclass_pk = 1
        mock_sqlite_subclass_instance = mock.MagicMock(pk=mock_sqlite_subclass_pk)
        mock_sqlite_subclass_instance_name = "Test SQLite Service"
        mock_sqlite_subclass_instance.name = mock_sqlite_subclass_instance_name
        mock_sqlite_subclass_instance_pk = 1
        mock_sqlite_subclass_instance.pk = mock_sqlite_subclass_instance_pk
        mock_sqlite_subclass_instance.engine = "sqlite"
        mock_sqlite_subclass.objects.all.return_value = [mock_sqlite_subclass_instance]
        mock_sqlite_subclass.__name__ = "MockSQLitePersistentStoreService"

        mock_postgres_subclass = mock.MagicMock()
        mock_postgres_subclass_pk = 2
        mock_postgres_subclass_instance = mock.MagicMock(pk=mock_postgres_subclass_pk)
        mock_postgres_subclass_instance_name = "Test Postgres Service"
        mock_postgres_subclass_instance.name = mock_postgres_subclass_instance_name
        mock_postgres_subclass_instance_pk = 2
        mock_postgres_subclass_instance.pk = mock_postgres_subclass_instance_pk
        mock_postgres_subclass_instance.engine = "postgres"
        mock_postgres_subclass.objects.all.return_value = [
            mock_postgres_subclass_instance
        ]
        mock_postgres_subclass.__name__ = "MockPostgresPersistentStoreService"
        mock_get_for_model.side_effect = [
            mock.MagicMock(pk=mock_sqlite_subclass_pk),
            mock.MagicMock(pk=mock_postgres_subclass_pk),
        ]

        with mock.patch(
            "tethys_services.models.PersistentStoreServiceBase.__subclasses__",
            return_value=[mock_sqlite_subclass, mock_postgres_subclass],
        ):
            form = PersistentStoreConnectionSettingForm()
            choices = form.fields["persistent_store_service_choice"].choices
            self.assertEqual(
                choices,
                [
                    ("", "---------"),
                    (
                        f"{mock_sqlite_subclass.__name__.lower()}:{mock_sqlite_subclass_pk}:{mock_sqlite_subclass_instance_pk}",
                        f"{mock_sqlite_subclass_instance.engine}: {mock_sqlite_subclass_instance_name}",
                    ),
                    (
                        f"{mock_postgres_subclass.__name__.lower()}:{mock_postgres_subclass_pk}:{mock_postgres_subclass_instance_pk}",
                        f"{mock_postgres_subclass_instance.engine}: {mock_postgres_subclass_instance_name}",
                    ),
                ],
            )

    @pytest.mark.django_db
    def test_PersistentStoreConnectionSettingForm_init_exception_on_subclass_instances(
        self,
    ):
        with mock.patch(
            "tethys_services.models.PostgresPersistentStoreService.objects.all",
            side_effect=Exception("Test Exception"),
        ):
            form = PersistentStoreConnectionSettingForm()
            choices = form.fields["persistent_store_service_choice"].choices
            self.assertEqual(
                choices,
                [
                    ("", "---------"),
                ],
            )

    @pytest.mark.django_db
    def test_PersistentStoreDatabaseSettingInline(self):
        expected_readonly_fields = (
            "name",
            "description",
            "required",
            "spatial",
            "initialized",
        )
        expected_fields = (
            "name",
            "description",
            "spatial",
            "initialized",
            "persistent_store_service_choice",
            "required",
        )
        expected_model = PersistentStoreDatabaseSetting

        ret = PersistentStoreDatabaseSettingInline(mock.MagicMock(), mock.MagicMock())

        self.assertEqual(expected_readonly_fields, ret.readonly_fields)
        self.assertEqual(expected_fields, ret.fields)
        self.assertEqual(expected_model, ret.model)

    # Need to check
    @pytest.mark.django_db
    def test_PersistentStoreDatabaseSettingInline_get_queryset(self):
        obj = PersistentStoreDatabaseSettingInline(mock.MagicMock(), mock.MagicMock())
        mock_request = mock.MagicMock()
        obj.get_queryset(mock_request)

    @pytest.mark.django_db
    def test_PersistentStoreDatabaseSettingForm_init_no_subclass_instances(self):
        form = PersistentStoreDatabaseSettingForm()
        choices = form.fields["persistent_store_service_choice"].choices
        self.assertEqual(
            choices,
            [
                ("", "---------"),
            ],
        )

    @mock.patch(
        "django.contrib.contenttypes.models.ContentType.objects.get_for_model",
    )
    @mock.patch(
        "django.contrib.contenttypes.models.ContentType.objects.get",
    )
    @mock.patch("tethys_apps.models.PersistentStoreDatabaseSetting")
    @pytest.mark.django_db
    def test_PersistentStoreDatabaseSettingForm_init_with_subclass_instance(
        self, mock_psds, mock_get, mock_get_for_model
    ):
        mock_sqlite_subclass = mock.MagicMock()
        mock_sqlite_subclass_pk = 1
        mock_sqlite_subclass_instance = mock.MagicMock(pk=mock_sqlite_subclass_pk)
        mock_sqlite_subclass_instance_name = "Test SQLite Service"
        mock_sqlite_subclass_instance.name = mock_sqlite_subclass_instance_name
        mock_sqlite_subclass_instance_pk = 1
        mock_sqlite_subclass_instance.pk = mock_sqlite_subclass_instance_pk
        mock_sqlite_subclass_instance.engine = "sqlite"
        mock_sqlite_subclass.objects.all.return_value = [mock_sqlite_subclass_instance]
        mock_sqlite_subclass.__name__ = "MockSQLitePersistentStoreService"

        mock_postgres_subclass = mock.MagicMock()
        mock_postgres_subclass_pk = 2
        mock_postgres_subclass_instance = mock.MagicMock(pk=mock_postgres_subclass_pk)
        mock_postgres_subclass_instance_name = "Test Postgres Service"
        mock_postgres_subclass_instance.name = mock_postgres_subclass_instance_name
        mock_postgres_subclass_instance_pk = 2
        mock_postgres_subclass_instance.engine = "postgres"
        mock_postgres_subclass_instance.pk = mock_postgres_subclass_instance_pk
        mock_postgres_subclass.objects.all.return_value = [
            mock_postgres_subclass_instance
        ]
        mock_postgres_subclass.__name__ = "MockPostgresPersistentStoreService"
        mock_get_for_model.side_effect = [
            mock.MagicMock(
                pk=mock_sqlite_subclass_pk, model=mock_sqlite_subclass.__name__
            ),
            mock.MagicMock(
                pk=mock_postgres_subclass_pk, model=mock_postgres_subclass.__name__
            ),
        ]
        mock_get.side_effect = [
            mock.MagicMock(
                pk=mock_postgres_subclass_pk, model=mock_postgres_subclass.__name__
            ),
            mock_sqlite_subclass,
        ]
        lowerCasePostgresName = mock_postgres_subclass.__name__.lower()
        lowerCaseSQLiteName = mock_sqlite_subclass.__name__.lower()

        mock_psds.content_type_id = mock_postgres_subclass_pk
        mock_psds.object_id = mock_postgres_subclass_instance_pk
        mock_psds.pk = 2

        with mock.patch(
            "tethys_services.models.PersistentStoreServiceBase.__subclasses__",
            return_value=[mock_sqlite_subclass, mock_postgres_subclass],
        ):
            post_data = {
                "name": "Test DB Setting",
                "description": "desc",
                "spatial": False,
                "initialized": False,
                "persistent_store_service_choice": f"{lowerCaseSQLiteName}:{mock_sqlite_subclass_pk}:{mock_sqlite_subclass_instance_pk}",
                "required": True,
            }

            form = PersistentStoreDatabaseSettingForm(
                instance=mock_psds, data=post_data
            )
            choices = form.fields["persistent_store_service_choice"].choices
            self.assertEqual(
                choices,
                [
                    ("", "---------"),
                    (
                        f"{lowerCaseSQLiteName}:{mock_sqlite_subclass_pk}:{mock_sqlite_subclass_instance_pk}",
                        f"{mock_sqlite_subclass_instance.engine}: {mock_sqlite_subclass_instance_name}",
                    ),
                    (
                        f"{lowerCasePostgresName}:{mock_postgres_subclass_pk}:{mock_postgres_subclass_instance_pk}",
                        f"{mock_postgres_subclass_instance.engine}: {mock_postgres_subclass_instance_name}",
                    ),
                ],
            )
            self.assertEqual(
                form.fields["persistent_store_service_choice"].initial,
                f"{lowerCasePostgresName}:{mock_postgres_subclass_pk}:{mock_postgres_subclass_instance_pk}",
            )

            is_valid = form.is_valid()
            assert is_valid
            assert (
                form.cleaned_data["persistent_store_service_choice"]
                == f"{lowerCaseSQLiteName}:{mock_sqlite_subclass_pk}:{mock_sqlite_subclass_instance_pk}"
            )
            assert form.instance.content_type == mock_sqlite_subclass
            assert form.instance.object_id == mock_sqlite_subclass_instance_pk

    @pytest.mark.django_db
    def test_PersistentStoreDatabaseSettingForm_init_exception_on_subclass_instances(
        self,
    ):
        with mock.patch(
            "tethys_services.models.PostgresPersistentStoreService.objects.all",
            side_effect=Exception("Test Exception"),
        ):
            form = PersistentStoreDatabaseSettingForm()
            choices = form.fields["persistent_store_service_choice"].choices
            self.assertEqual(choices, [("", "---------")])

    @pytest.mark.django_db
    def test_TethysAppQuotasSettingInline(self):
        expected_readonly_fields = ("name", "description", "default", "units")
        expected_fields = ("name", "description", "value", "default", "units")
        expected_model = TethysAppQuota

        ret = TethysAppQuotasSettingInline(mock.MagicMock(), mock.MagicMock())

        self.assertEqual(expected_readonly_fields, ret.readonly_fields)
        self.assertEqual(expected_fields, ret.fields)
        self.assertEqual(expected_model, ret.model)

    # Need to check
    # def test_TethysAppQuotasSettingInline_get_queryset(self):
    #     obj = TethysAppQuotasSettingInline(mock.MagicMock(), mock.MagicMock())
    #     mock_request = mock.MagicMock()
    #     obj.get_queryset(mock_request)

    @pytest.mark.django_db
    def test_TethysAppAdmin(self):
        expected_readonly_fields = (
            "package",
            "manage_app_storage",
            "remove_app",
        )
        expected_fields = (
            "package",
            "name",
            "description",
            "icon",
            "color",
            "tags",
            "back_url",
            "order",
            "enabled",
            "show_in_apps_library",
            "enable_feedback",
            "portal_basemaps",
            "manage_app_storage",
            "remove_app",
        )
        expected_inlines = [
            CustomSettingInline,
            JSONCustomSettingInline,
            SecretCustomSettingInline,
            PersistentStoreConnectionSettingInline,
            PersistentStoreDatabaseSettingInline,
            DatasetServiceSettingInline,
            SpatialDatasetServiceSettingInline,
            SecureMapServiceSettingInline,
            WebProcessingServiceSettingInline,
            SchedulerSettingInline,
            TethysAppQuotasSettingInline,
        ]

        ret = TethysAppAdmin(mock.MagicMock(), mock.MagicMock())

        self.assertEqual(expected_readonly_fields, ret.readonly_fields)
        self.assertEqual(expected_fields, ret.fields)
        self.assertEqual(expected_inlines, ret.inlines)

    @pytest.mark.django_db
    def test_TethysAppAdmin_has_delete_permission(self):
        ret = TethysAppAdmin(mock.MagicMock(), mock.MagicMock())
        self.assertFalse(ret.has_delete_permission(mock.MagicMock()))

    @pytest.mark.django_db
    def test_TethysAppAdmin_has_add_permission(self):
        ret = TethysAppAdmin(mock.MagicMock(), mock.MagicMock())
        self.assertFalse(ret.has_add_permission(mock.MagicMock()))

    @mock.patch("tethys_apps.admin.get_quota")
    @mock.patch("tethys_apps.admin._convert_storage_units")
    @pytest.mark.django_db
    def test_TethysAppAdmin_manage_app_storage(self, mock_convert, mock_get_quota):
        ret = TethysAppAdmin(mock.MagicMock(), mock.MagicMock())
        app = mock.MagicMock()
        app.id = 1
        mock_convert.return_value = "0 bytes"
        mock_get_quota.return_value = {"quota": None}
        url = reverse("admin:clear_workspace", kwargs={"app_id": app.id})

        expected_html = format_html("""
                <span>{} of {}</span>
                <a id="clear-workspace" class="btn btn-danger btn-sm"
                href="{url}">
                Clear Workspace</a>
                """.format("0 bytes", "&#8734;", url=url))
        actual_html = ret.manage_app_storage(app)

        self.assertEqual(expected_html.replace(" ", ""), actual_html.replace(" ", ""))

        mock_convert.return_value = "0 bytes"
        mock_get_quota.return_value = {"quota": 5, "units": "gb"}
        url = reverse("admin:clear_workspace", kwargs={"app_id": app.id})

        expected_html = format_html("""
                        <span>{} of {}</span>
                        <a id="clear-workspace" class="btn btn-danger btn-sm"
                        href="{url}">
                        Clear Workspace</a>
                        """.format("0 bytes", "0 bytes", url=url))
        actual_html = ret.manage_app_storage(app)

        self.assertEqual(expected_html.replace(" ", ""), actual_html.replace(" ", ""))

    @pytest.mark.django_db
    def test_TethysAppAdmin_remove_app(self):
        ret = TethysAppAdmin(mock.MagicMock(), mock.MagicMock())
        app = mock.MagicMock()
        app.id = 1

        expected_html = format_html("""
            <a
                id="remove-app" class="btn btn-danger btn-sm"
                href="/admin/remove_app/1/"
            >
                Remove App
            </a>
        """)
        actual_html = ret.remove_app(app)

        self.assertEqual(expected_html.replace(" ", ""), actual_html.replace(" ", ""))

    @pytest.mark.django_db
    def test_TethysExtensionAdmin(self):
        expected_readonly_fields = ("package", "name", "description")
        expected_fields = ("package", "name", "description", "enabled")

        ret = TethysExtensionAdmin(mock.MagicMock(), mock.MagicMock())

        self.assertEqual(expected_readonly_fields, ret.readonly_fields)
        self.assertEqual(expected_fields, ret.fields)

    @pytest.mark.django_db
    def test_TethysExtensionAdmin_has_delete_permission(self):
        ret = TethysExtensionAdmin(mock.MagicMock(), mock.MagicMock())
        self.assertFalse(ret.has_delete_permission(mock.MagicMock()))

    @pytest.mark.django_db
    def test_TethysExtensionAdmin_has_add_permission(self):
        ret = TethysExtensionAdmin(mock.MagicMock(), mock.MagicMock())
        self.assertFalse(ret.has_add_permission(mock.MagicMock()))

    @mock.patch("django.contrib.auth.admin.UserAdmin.change_view")
    @pytest.mark.django_db
    def test_admin_site_register_custom_user(self, mock_ua_change_view):
        from django.contrib import admin

        ret = CustomUser(mock.MagicMock(), mock.MagicMock())

        ret.inlines = tuple(ret.inlines)  # inlines is sometimes a tuple in django 4
        # Add custom inline when change_view is called
        ret.change_view(mock.MagicMock())
        mock_ua_change_view.assert_called()
        # ensure the custom inline was removed
        self.assertNotIn(UserQuotasSettingInline, ret.inlines)

        # Check registration
        registry = admin.site._registry
        self.assertIn(User, registry)
        self.assertIsInstance(registry[User], CustomUser)

    @pytest.mark.django_db
    def test_admin_site_register_tethys_app_admin(self):
        from django.contrib import admin

        registry = admin.site._registry
        self.assertIn(TethysApp, registry)
        self.assertIsInstance(registry[TethysApp], TethysAppAdmin)

    @pytest.mark.django_db
    def test_admin_site_register_tethys_app_extension(self):
        from django.contrib import admin

        registry = admin.site._registry
        self.assertIn(TethysExtension, registry)
        self.assertIsInstance(registry[TethysExtension], TethysExtensionAdmin)

    @pytest.mark.django_db
    def test_admin_site_register_proxy_app(self):
        from django.contrib import admin

        registry = admin.site._registry
        self.assertIn(ProxyApp, registry)

    @mock.patch("tethys_apps.admin.GroupObjectPermission.objects")
    @mock.patch("tethys_apps.admin.TethysApp.objects.all")
    @pytest.mark.django_db
    def test_make_gop_app_access_form(self, mock_all_apps, mock_gop):
        mock_all_apps.return_value = [self.app_model]
        mock_gop.filter().values().distinct.return_value = [{"group_id": 9999}]

        ret = make_gop_app_access_form()

        self.assertIn("admin_test_app_permissions", ret.base_fields)
        self.assertIn("admin_test_app_groups", ret.base_fields)

    @mock.patch("tethys_apps.admin.Group.objects")
    @mock.patch("tethys_apps.admin.Permission.objects")
    @mock.patch("tethys_apps.admin.GroupObjectPermission.objects")
    @mock.patch("tethys_apps.admin.TethysApp.objects.all")
    @pytest.mark.django_db
    def test_gop_form_init(self, mock_all_apps, mock_gop, mock_perms, mock_groups):
        mock_all_apps.return_value = [self.app_model]
        mock_obj = mock.MagicMock(pk=True)
        mock_gop.filter().distinct.side_effect = [
            [mock.MagicMock(object_pk=self.app_model.pk)],
            [mock.MagicMock(object_pk=self.proxy_app_model.pk)],
        ]
        mock_gop.values_list().filter().distinct.side_effect = [
            [9999],
            [9999],
            mock.MagicMock(
                exclude=mock.MagicMock(return_value=[self.app_model.pk, 9999])
            ),
            [self.app_model.pk],
        ]

        mock_perms.filter().exclude.side_effect = [
            mock_perms.none(),
            "_permissions_test",
        ]
        mock_groups.filter().exclude.return_value = "_groups_test"

        gop_app_access_form_dynamic = make_gop_app_access_form()
        ret = gop_app_access_form_dynamic(instance=mock_obj)

        self.assertIn(self.app_model, ret.fields["apps"].initial)
        self.assertEqual(
            ret.fields["admin_test_app_permissions"].initial, "_permissions_test"
        )
        self.assertEqual(ret.fields["admin_test_app_groups"].initial, "_groups_test")

    @mock.patch("tethys_apps.admin.TethysApp.objects.all")
    @pytest.mark.django_db
    def test_gop_form_clean(self, mock_all_apps):
        mock_all_apps.return_value = [self.app_model]
        mock_obj = mock.MagicMock(pk=True)
        mock_data = mock.MagicMock(getlist=mock.MagicMock(return_value=[9999]))

        gop_app_access_form_dynamic = make_gop_app_access_form()
        ret = gop_app_access_form_dynamic(instance=mock_obj)

        ret.data = mock_data
        ret.cleaned_data = {}
        ret.clean()

        self.assertIn("admin_test_app_permissions", ret.cleaned_data)
        self.assertIn("admin_test_app_groups", ret.cleaned_data)

    @mock.patch("tethys_apps.admin.remove_perm")
    @mock.patch("tethys_apps.admin.assign_perm")
    @mock.patch("tethys_apps.admin.TethysApp.objects.all")
    @pytest.mark.django_db
    def test_gop_form_save_new(self, mock_all_apps, _, __):
        mock_all_apps.return_value = [self.app_model]
        mock_obj = mock.MagicMock(pk=False)
        mock_data = mock.MagicMock(getlist=mock.MagicMock(return_value=[9999]))

        gop_app_access_form_dynamic = make_gop_app_access_form()
        ret = gop_app_access_form_dynamic(instance=mock_obj)

        ret.data = mock_data
        ret.cleaned_data = {
            "apps": [self.app_model],
            "proxy_apps": [self.proxy_app_model],
            "users": [],
        }
        ret.fields = {
            "apps": ret.fields["apps"],
            "proxy_apps": ret.fields["proxy_apps"],
        }

        ret.save()

        self.assertEqual(mock_obj.save.call_count, 1)

    @mock.patch("tethys_apps.admin.assign_perm")
    @mock.patch("tethys_apps.admin.remove_perm")
    @mock.patch("tethys_apps.admin.TethysApp.objects")
    @pytest.mark.django_db
    def test_gop_form_save_edit_apps(
        self, mock_apps, mock_remove_perm, mock_assign_perm
    ):
        mock_apps.all.return_value = [self.app_model]
        mock_diff = mock.MagicMock(return_value=[self.app_model])
        mock_apps.filter.return_value = mock.MagicMock(
            difference=mock_diff, return_value=True
        )
        mock_obj = mock.MagicMock(pk=True)
        mock_data = mock.MagicMock(getlist=mock.MagicMock(return_value=[9999]))

        gop_app_access_form_dynamic = make_gop_app_access_form()
        ret = gop_app_access_form_dynamic(instance=mock_obj)

        ret.data = mock_data
        ret.cleaned_data = {
            "apps": [self.app_model],
            "proxy_apps": [self.proxy_app_model],
            "users": [],
        }
        ret.fields = {
            "apps": ret.fields["apps"],
            "proxy_apps": ret.fields["proxy_apps"],
        }

        ret.save()

        mock_remove_perm.assert_called_with(
            "admin_test_app:access_app", mock_obj, self.app_model
        )
        self.assertEqual(
            mock_assign_perm.call_args_list[0].args,
            ("admin_test_app:access_app", mock_obj, self.app_model),
        )
        self.assertEqual(
            mock_assign_perm.call_args_list[1].args,
            ("test_proxy:access_app", mock_obj, self.proxy_app_model),
        )

    @mock.patch("tethys_apps.admin.assign_perm")
    @mock.patch("tethys_apps.admin.remove_perm")
    @mock.patch("tethys_apps.admin.TethysApp.objects")
    @pytest.mark.django_db
    def test_gop_form_save_edit_permissions(
        self,
        mock_apps,
        mock_remove_perm,
        mock_assign_perm,
    ):
        mock_apps.all.return_value = [self.app_model]
        mock_perm = mock.MagicMock(codename="new_test_perm:test")
        mock_apps.filter.return_value = mock.MagicMock(
            return_value=True,
            __iter__=lambda x: iter([self.perm_model]),
        )
        mock_obj = mock.MagicMock(pk=True)
        mock_data = mock.MagicMock(getlist=mock.MagicMock(return_value=[9999]))
        gop_app_access_form_dynamic = make_gop_app_access_form()
        ret = gop_app_access_form_dynamic(instance=mock_obj)

        ret.data = mock_data
        ret.cleaned_data = {
            "apps": [self.app_model],
            "proxy_apps": [self.proxy_app_model],
            "admin_test_app_permissions": [mock_perm],
            "users": [],
        }
        ret.fields = {
            "apps": ret.fields["apps"],
            "proxy_apps": ret.fields["proxy_apps"],
            "admin_test_app_permissions": ret.fields["apps"],
        }

        ret.save()

        mock_remove_perm.assert_called_with(
            "test_perm:test", mock_obj, mock_apps.filter()
        )
        mock_assign_perm.assert_called_with(
            "new_test_perm:test", mock_obj, mock_apps.filter()
        )

    @mock.patch("tethys_apps.admin.assign_perm")
    @mock.patch("tethys_apps.admin.remove_perm")
    @mock.patch("tethys_apps.admin.GroupObjectPermission.objects")
    @mock.patch("tethys_apps.admin.TethysApp.objects")
    @pytest.mark.django_db
    def test_gop_form_save_edit_groups(
        self, mock_apps, mock_gop, mock_remove_perm, mock_assign_perm
    ):
        mock_apps.all.return_value = [self.app_model]
        mock_diff = mock.MagicMock(
            side_effect=[
                [self.app_model],
                mock.MagicMock(
                    values_list=mock.MagicMock(distinct=[self.group_model.pk])
                ),
            ]
        )
        mock_apps.filter.return_value = mock.MagicMock(
            difference=mock_diff, return_value=True
        )
        mock_obj = mock.MagicMock(pk=True)
        mock_data = mock.MagicMock(getlist=mock.MagicMock(return_value=[9999]))
        mock_gop.filter().values_list().distinct.return_value = [self.perm_model.pk]

        gop_app_access_form_dynamic = make_gop_app_access_form()
        ret = gop_app_access_form_dynamic(instance=mock_obj)

        ret.data = mock_data
        ret.cleaned_data = {
            "apps": [self.app_model],
            "proxy_apps": [self.proxy_app_model],
            "admin_test_app_groups": mock.MagicMock(),
            "users": [],
        }
        ret.cleaned_data[
            "admin_test_app_groups"
        ].values_list().distinct.return_value = [self.group_model.pk]
        ret.fields = {
            "apps": ret.fields["apps"],
            "admin_test_app_groups": ret.fields["apps"],
            "proxy_apps": ret.fields["proxy_apps"],
        }

        ret.save()

        mock_remove_perm.assert_called_with(
            "test_perm:test", mock_obj, mock_apps.filter()
        )
        mock_assign_perm.assert_called_with(
            "test_perm:test", mock_obj, mock_apps.filter()
        )

    @mock.patch("tethys_apps.admin.make_gop_app_access_form")
    @pytest.mark.django_db
    def test_register_custom_group(self, mock_gop_form):
        from django.contrib import admin
        from django.contrib.auth.models import Group

        register_custom_group()

        # the form must not be created at registration time because that queries
        # the database during app initialization (see issue #1060)
        mock_gop_form.assert_not_called()
        self.assertIn(Group, admin.site._registry)

    @pytest.mark.django_db
    def test_register_custom_group_no_queries(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        with CaptureQueriesContext(connection) as queries:
            register_custom_group()

        self.assertListEqual(queries.captured_queries, [])

    @pytest.mark.django_db
    def test_custom_group_get_form(self):
        from django.contrib import admin
        from django.contrib.auth.models import Group

        register_custom_group()
        group_admin = admin.site._registry[Group]

        form = group_admin.get_form(mock.MagicMock())

        self.assertIn("admin_test_app_permissions", form.base_fields)
        self.assertIn("admin_test_app_groups", form.base_fields)

    @mock.patch("tethys_apps.admin.tethys_log.warning")
    @mock.patch("tethys_apps.admin.make_gop_app_access_form")
    @pytest.mark.django_db
    def test_custom_group_get_form_programming_error(
        self, mock_gop_form, mock_logwarning
    ):
        from django.contrib import admin
        from django.contrib.auth.models import Group

        mock_gop_form.side_effect = ProgrammingError

        register_custom_group()
        group_admin = admin.site._registry[Group]

        # falls back to the default GroupAdmin form when the database is not
        # yet migrated (e.g. before the first migrate on a fresh install)
        form = group_admin.get_form(mock.MagicMock())

        mock_gop_form.assert_called()
        mock_logwarning.assert_called_with("Unable to create GOP app access form.")
        self.assertIn("permissions", form.base_fields)

    @mock.patch("tethys_apps.admin.tethys_log.warning")
    @mock.patch("tethys_apps.admin.admin.site.register")
    @pytest.mark.django_db
    def test_admin_user_keys_programming_error(self, mock_register, mock_logwarning):
        mock_register.side_effect = ProgrammingError

        register_user_keys_admin()

        mock_register.assert_called()
        mock_logwarning.assert_called_with("Unable to register UserKeys.")

    @pytest.mark.django_db
    def test_PortalBasemapChoiceField_label_capture_not_ready(self):
        field = PortalBasemapChoiceField(queryset=PortalBasemap.objects.none())
        mock_basemap = mock.MagicMock()
        mock_basemap.name = "Test Capture"
        mock_basemap.basemapcapture.status = BasemapCapture.StatusChoices.PROCESSING
        mock_basemap.basemapcapture.get_status_display.return_value = "Processing"

        ret = field.label_from_instance(mock_basemap)

        self.assertEqual("Test Capture (processing)", ret)

    @pytest.mark.django_db
    def test_PortalBasemapChoiceField_label_capture_ready(self):
        field = PortalBasemapChoiceField(queryset=PortalBasemap.objects.none())
        mock_basemap = mock.MagicMock()
        mock_basemap.name = "Test Capture"
        mock_basemap.basemapcapture.status = BasemapCapture.StatusChoices.READY
        mock_basemap.basemapimage = None

        ret = field.label_from_instance(mock_basemap)

        self.assertEqual("Test Capture", ret)

    @pytest.mark.django_db
    def test_PortalBasemapChoiceField_label_source(self):
        field = PortalBasemapChoiceField(queryset=PortalBasemap.objects.none())
        mock_basemap = mock.MagicMock()
        mock_basemap.name = "Test Source"
        mock_basemap.basemapcapture = None
        mock_basemap.basemapimage = None

        ret = field.label_from_instance(mock_basemap)

        self.assertEqual("Test Source", ret)


class TestUserSocialAuthInline(unittest.TestCase):
    @pytest.mark.django_db
    def test_has_add_permission(self):
        ret = UserSocialAuthInline(mock.MagicMock(), mock.MagicMock())

        self.assertFalse(ret.has_add_permission(mock.MagicMock()))

    @pytest.mark.django_db
    def test_has_delete_permission(self):
        ret = UserSocialAuthInline(mock.MagicMock(), mock.MagicMock())

        self.assertFalse(ret.has_delete_permission(mock.MagicMock()))

    @pytest.mark.django_db
    def test_token_expires_unknown(self):
        ret = UserSocialAuthInline(mock.MagicMock(), mock.MagicMock())
        mock_obj = mock.MagicMock()
        mock_obj.expiration_timedelta.return_value = None

        self.assertEqual("Unknown", ret.token_expires(mock_obj))

    @pytest.mark.django_db
    def test_token_expires_expired(self):
        ret = UserSocialAuthInline(mock.MagicMock(), mock.MagicMock())
        mock_obj = mock.MagicMock()
        mock_obj.expiration_timedelta.return_value = timedelta(seconds=-1)

        self.assertEqual("Expired", ret.token_expires(mock_obj))

    @pytest.mark.django_db
    def test_token_expires_remaining(self):
        ret = UserSocialAuthInline(mock.MagicMock(), mock.MagicMock())
        mock_obj = mock.MagicMock()
        mock_obj.expiration_timedelta.return_value = timedelta(
            hours=1, microseconds=500
        )

        self.assertEqual("in 1:00:00", ret.token_expires(mock_obj))

    @pytest.mark.django_db
    def test_refresh_button_no_refresh_token(self):
        ret = UserSocialAuthInline(mock.MagicMock(), mock.MagicMock())
        mock_obj = mock.MagicMock()
        mock_obj.extra_data = {}

        self.assertEqual("No refresh token", ret.refresh_button(mock_obj))

    @pytest.mark.django_db
    def test_refresh_button(self):
        ret = UserSocialAuthInline(mock.MagicMock(), mock.MagicMock())
        mock_obj = mock.MagicMock()
        mock_obj.id = 5
        mock_obj.user_id = 2
        mock_obj.extra_data = {"refresh_token": "refresh_token"}

        button = ret.refresh_button(mock_obj)

        self.assertIn(
            f'data-social-refresh-url="{reverse("user:social_refresh", kwargs={"association_id": 5})}"',
            button,
        )
        self.assertIn(
            f'data-next="{reverse("admin:auth_user_change", args=(2,))}"',
            button,
        )


class TestTethysUserSocialAuthAdmin(unittest.TestCase):
    @pytest.mark.django_db
    def test_formatted_extra_data(self):
        ret = TethysUserSocialAuthAdmin(mock.MagicMock(), mock.MagicMock())
        mock_obj = mock.MagicMock()
        mock_obj.extra_data = {"expires": 3600}

        self.assertEqual(
            f"<pre>{escape(json.dumps({'expires': 3600}, indent=2, sort_keys=True))}</pre>",
            ret.formatted_extra_data(mock_obj),
        )

    @pytest.mark.django_db
    def test_token_expires_unknown(self):
        ret = TethysUserSocialAuthAdmin(mock.MagicMock(), mock.MagicMock())
        mock_obj = mock.MagicMock()
        mock_obj.expiration_timedelta.return_value = None

        self.assertEqual("Unknown", ret.token_expires(mock_obj))

    @pytest.mark.django_db
    def test_token_expires_expired(self):
        ret = TethysUserSocialAuthAdmin(mock.MagicMock(), mock.MagicMock())
        mock_obj = mock.MagicMock()
        mock_obj.expiration_timedelta.return_value = timedelta(seconds=-1)

        self.assertEqual("Expired", ret.token_expires(mock_obj))

    @pytest.mark.django_db
    def test_token_expires_remaining(self):
        ret = TethysUserSocialAuthAdmin(mock.MagicMock(), mock.MagicMock())
        mock_obj = mock.MagicMock()
        mock_obj.expiration_timedelta.return_value = timedelta(
            hours=1, microseconds=500
        )

        self.assertEqual("in 1:00:00", ret.token_expires(mock_obj))

    @pytest.mark.django_db
    def test_refresh_button(self):
        ret = TethysUserSocialAuthAdmin(mock.MagicMock(), mock.MagicMock())
        mock_obj = mock.MagicMock()
        mock_obj.id = 5
        mock_obj.pk = 5
        mock_obj.extra_data = {"refresh_token": "refresh_token"}

        button = ret.refresh_button(mock_obj)

        self.assertIn(
            f'data-social-refresh-url="{reverse("user:social_refresh", kwargs={"association_id": 5})}"',
            button,
        )
        self.assertIn(
            f'data-next="{reverse("admin:social_django_usersocialauth_change", args=(5,))}"',
            button,
        )

    @pytest.mark.django_db
    def test_refresh_button_no_refresh_token(self):
        ret = TethysUserSocialAuthAdmin(mock.MagicMock(), mock.MagicMock())
        mock_obj = mock.MagicMock()
        mock_obj.extra_data = {}

        self.assertEqual("No refresh token", ret.refresh_button(mock_obj))


class TestAdminSocialAuthIsOptional(unittest.TestCase):
    """
    social-auth-app-django is an optional dependency, so the admin has to work
    with and without it.
    """

    @mock.patch("django.contrib.auth.admin.UserAdmin.change_view")
    @pytest.mark.django_db
    def test_custom_user_change_view_with_social_django(self, mock_ua_change_view):
        ret = CustomUser(mock.MagicMock(), mock.MagicMock())

        # Record which inlines are attached while Django renders the page
        inlines_during_call = []
        mock_ua_change_view.side_effect = lambda *args, **kwargs: (
            inlines_during_call.extend(ret.inlines)
        )

        ret.change_view(mock.MagicMock())

        # Check that both extra inlines are attached during the call
        self.assertIn(UserQuotasSettingInline, inlines_during_call)
        self.assertIn(UserSocialAuthInline, inlines_during_call)

        # Check that the extra inlines are not present in the instance after the call
        self.assertNotIn(UserQuotasSettingInline, ret.inlines)
        self.assertNotIn(UserSocialAuthInline, ret.inlines)

    @mock.patch("tethys_apps.admin.has_module", return_value=False)
    @mock.patch("django.contrib.auth.admin.UserAdmin.change_view")
    @pytest.mark.django_db
    def test_custom_user_change_view_without_social_django(
        self, mock_ua_change_view, _
    ):
        ret = CustomUser(mock.MagicMock(), mock.MagicMock())
        inlines_during_call = []
        mock_ua_change_view.side_effect = lambda *args, **kwargs: (
            inlines_during_call.extend(ret.inlines)
        )

        ret.change_view(mock.MagicMock())

        # Only the quotas inline is shown during the call, the social auth inline is skipped
        self.assertIn(UserQuotasSettingInline, inlines_during_call)
        self.assertNotIn(UserSocialAuthInline, inlines_during_call)
        self.assertNotIn(UserQuotasSettingInline, ret.inlines)

    @pytest.mark.django_db
    def test_social_auth_admin_registered_with_social_django(self):
        from django.contrib import admin
        from social_django.models import UserSocialAuth

        registry = admin.site._registry
        self.assertIn(UserSocialAuth, registry)
        self.assertIsInstance(registry[UserSocialAuth], TethysUserSocialAuthAdmin)

    @mock.patch("django.contrib.admin.site")
    @pytest.mark.django_db
    def test_admin_loads_without_social_django(self, mock_site):
        from django.contrib.auth.models import Group

        # Check that the admin can be imported without social_django installed
        with social_django_not_installed():
            fresh_admin = import_fresh_copy("tethys_apps.admin")

        # Assert that UserSocialAuth is a placeholder and the social auth admin classes are not defined
        self.assertFalse(has_module(fresh_admin.UserSocialAuth))
        self.assertFalse(hasattr(fresh_admin, "UserSocialAuthInline"))
        self.assertFalse(hasattr(fresh_admin, "TethysUserSocialAuthAdmin"))

        # Assert that only Group and User are swapped out. UserSocialAuth is never touched
        unregistered = [c.args[0] for c in mock_site.unregister.call_args_list]
        registered = [c.args[0] for c in mock_site.register.call_args_list]
        self.assertListEqual([Group, User], unregistered)
        self.assertNotIn(fresh_admin.UserSocialAuth, registered)
