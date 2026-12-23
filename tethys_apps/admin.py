"""
********************************************************************************
* Name: admin.py
* Author: Nathan Swain
* Created On: 2014
* Copyright: (c) Brigham Young University 2014
* License: BSD 2-Clause
********************************************************************************
"""

import json
import logging
from urllib.parse import urlencode
from django import forms
from django.utils.safestring import mark_safe
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin, GroupAdmin
from django.contrib.auth.models import User, Group, Permission
from django.contrib.admin.widgets import FilteredSelectMultiple
from django.db.utils import ProgrammingError, OperationalError
from django.utils.html import format_html
from django.shortcuts import reverse
from django.db import models
from django.db.models import Q
from django.template.loader import render_to_string
from tethys_quotas.admin import TethysAppQuotasSettingInline, UserQuotasSettingInline
from guardian.admin import GuardedModelAdmin
from guardian.shortcuts import assign_perm, remove_perm
from guardian.models import GroupObjectPermission
from tethys_quotas.utilities import get_quota, _convert_storage_units
from tethys_quotas.handlers.workspace import WorkspaceQuotaHandler
from tethys_apps.models import (
    TethysApp,
    TethysExtension,
    CustomSetting,
    SecretCustomSetting,
    JSONCustomSetting,
    DatasetServiceSetting,
    SpatialDatasetServiceSetting,
    WebProcessingServiceSetting,
    SchedulerSetting,
    SecureMapServiceSetting,
    PersistentStoreConnectionSetting,
    PersistentStoreDatabaseSetting,
    ProxyApp,
)
from tethys_basemaps.models import PortalBasemap, BasemapCapture, BasemapImage
from tethys_basemaps.utilities import refresh_processing_basemaps
from tethys_portal.optional_dependencies import (
    optional_import,
    has_module,
    MissingOptionalDependency,
)
from django.contrib.contenttypes.models import ContentType

# optional imports
MFAApp = optional_import("myAppNameConfig", from_module="mfa.apps")
User_Keys = optional_import("User_Keys", from_module="mfa.models")
UserSocialAuthOption = optional_import(
    "UserSocialAuthOption", from_module="social_django.admin"
)
UserSocialAuth = optional_import("UserSocialAuth", from_module="social_django.models")
JSONEditorWidget = optional_import(
    "JSONEditorWidget", from_module="django_json_widget.widgets"
)

tethys_log = logging.getLogger("tethys." + __name__)


class TethysAppSettingInline(admin.TabularInline):
    template = "tethys_portal/admin/edit_inline/tabular.html"

    def has_delete_permission(self, request, obj=None):
        return False

    def has_add_permission(self, request, obj=None):
        return False


class CustomSettingInline(TethysAppSettingInline):
    readonly_fields = ("name", "description", "type", "required")
    fields = ("name", "description", "type", "value", "include_in_api", "required")
    model = CustomSetting


class SecretCustomSettingForm(forms.ModelForm):
    value = forms.CharField(
        widget=forms.PasswordInput(
            attrs={
                "class": "input-text with-border",
                "placeholder": "secret custom setting",
            }
        )
    )

    class Meta:
        model = SecretCustomSetting
        fields = ["value", "include_in_api"]


class SecretCustomSettingInline(TethysAppSettingInline):
    readonly_fields = ("name", "description", "required")
    fields = ("name", "description", "value", "include_in_api", "required")
    model = SecretCustomSetting
    form = SecretCustomSettingForm


class JSONCustomSettingInline(TethysAppSettingInline):
    readonly_fields = ("name", "description", "required")
    fields = ("name", "description", "value", "include_in_api", "required")
    model = JSONCustomSetting
    options_default = {
        "modes": ["code", "text"],
        "search": False,
        "navigationBar": False,
    }

    width_default = "100%"
    height_default = "300px"
    if has_module(JSONEditorWidget):
        formfield_overrides = {
            models.JSONField: {
                "widget": JSONEditorWidget(
                    width=width_default, height=height_default, options=options_default
                )
            },
        }


class DatasetServiceSettingInline(TethysAppSettingInline):
    readonly_fields = ("name", "description", "required", "engine")
    fields = ("name", "description", "dataset_service", "engine", "required")
    model = DatasetServiceSetting


class SpatialDatasetServiceSettingInline(TethysAppSettingInline):
    readonly_fields = ("name", "description", "required", "engine")
    fields = ("name", "description", "spatial_dataset_service", "engine", "required")
    model = SpatialDatasetServiceSetting


class WebProcessingServiceSettingInline(TethysAppSettingInline):
    readonly_fields = ("name", "description", "required")
    fields = ("name", "description", "web_processing_service", "required")
    model = WebProcessingServiceSetting


class SchedulerSettingInline(TethysAppSettingInline):
    readonly_fields = ("name", "description", "required", "engine")
    fields = ("name", "description", "scheduler_service", "engine", "required")
    model = SchedulerSetting


class CustomRelatedFieldWidgetWrapper(forms.Select):
    def render(self, name, value, attrs=None, renderer=None):
        from tethys_services.models import PersistentStoreServiceBase

        persistent_store_subclasses = [
            {
                "model_name": subclass.__name__.lower(),
                "verbose_name": subclass._meta.verbose_name.title(),
            }
            for subclass in PersistentStoreServiceBase.__subclasses__()
        ]

        widget_html = super().render(name, value, attrs, renderer)
        context = {
            "widget": widget_html,
            "name": name,
            "persistent_store_subclasses": persistent_store_subclasses,
            "change_url": "#",  # Initial value, JS will update
            "view_url": "#",  # Initial value, JS will update
            "change_link_style": "pointer-events:none;opacity:0.5;",
            "view_link_style": "pointer-events:none;opacity:0.5;",
        }
        return mark_safe(
            render_to_string(
                "tethys_apps/persistent_store_service_field_widget.html", context
            )
        )


class PersistentStoreServiceChoiceMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from tethys_services.models import PersistentStoreServiceBase

        persistent_store_service_choices = [("", "---------")]
        for subclass in PersistentStoreServiceBase.__subclasses__():
            try:
                model_name = subclass.__name__.lower()
                for instance in subclass.objects.all():
                    ct = ContentType.objects.get_for_model(instance)
                    persistent_store_service_choices.append(
                        (
                            f"{model_name}:{ct.pk}:{instance.pk}",
                            f"{instance.engine}: {instance.name}",
                        )
                    )
            except Exception:
                pass
        self.fields["persistent_store_service_choice"].choices = (
            persistent_store_service_choices
        )
        self.fields["persistent_store_service_choice"].widget = (
            CustomRelatedFieldWidgetWrapper(choices=persistent_store_service_choices)
        )
        if (
            self.instance.pk
            and getattr(self.instance, "content_type_id", None)
            and getattr(self.instance, "object_id", None)
        ):
            ct_pk = self.instance.content_type_id
            obj_pk = self.instance.object_id
            # Find the model_name for the current content_type

            ct = ContentType.objects.get(pk=ct_pk)
            model_name = ct.model.lower()
            self.fields["persistent_store_service_choice"].initial = (
                f"{model_name}:{ct_pk}:{obj_pk}"
            )

    def clean(self):
        cleaned_data = super().clean()
        persistent_store_service_choice = cleaned_data.get(
            "persistent_store_service_choice"
        )
        if persistent_store_service_choice:
            ct_pk, obj_pk = map(int, persistent_store_service_choice.split(":")[1:])
            content_type = ContentType.objects.get(pk=ct_pk)
            cleaned_data["content_type"] = content_type
            cleaned_data["object_id"] = obj_pk
            self.instance.content_type = content_type
            self.instance.object_id = obj_pk
        return cleaned_data


class PersistentStoreConnectionSettingForm(
    PersistentStoreServiceChoiceMixin, forms.ModelForm
):
    persistent_store_service_choice = forms.ChoiceField(
        choices=[], required=True, label="Persistent Store Service"
    )

    class Meta:
        model = PersistentStoreConnectionSetting
        fields = ["name", "description", "persistent_store_service_choice", "required"]
        widgets = {
            "content_type": forms.HiddenInput(),
            "object_id": forms.HiddenInput(),
        }


class PersistentStoreDatabaseSettingForm(
    PersistentStoreServiceChoiceMixin, forms.ModelForm
):
    persistent_store_service_choice = forms.ChoiceField(
        choices=[], required=True, label="Persistent Store Service"
    )

    class Meta:
        model = PersistentStoreDatabaseSetting
        fields = [
            "name",
            "description",
            "spatial",
            "initialized",
            "persistent_store_service_choice",
            "required",
        ]
        widgets = {
            "content_type": forms.HiddenInput(),
            "object_id": forms.HiddenInput(),
        }


class PersistentStoreConnectionSettingInline(TethysAppSettingInline):
    readonly_fields = ("name", "description", "required")
    fields = (
        "name",
        "description",
        "persistent_store_service_choice",
        "required",
    )
    model = PersistentStoreConnectionSetting
    form = PersistentStoreConnectionSettingForm
    extra = 0


class PersistentStoreDatabaseSettingInline(TethysAppSettingInline):
    readonly_fields = ("name", "description", "required", "spatial", "initialized")
    fields = (
        "name",
        "description",
        "spatial",
        "initialized",
        "persistent_store_service_choice",
        "required",
    )
    model = PersistentStoreDatabaseSetting
    form = PersistentStoreDatabaseSettingForm
    extra = 0

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs.filter(
            dynamic=False
        )  # Custom form for PersistentStoreDatabaseSetting


class SecureMapServiceSettingInline(TethysAppSettingInline):
    readonly_fields = ("name", "description", "required")
    fields = ("name", "description", "secure_map_service", "required")
    model = SecureMapServiceSetting


class PortalBasemapChoiceField(forms.ModelMultipleChoiceField):
    """Basemap picker that shows the status of basemaps that aren't ready yet."""

    def label_from_instance(self, obj):
        capture = getattr(obj, "basemapcapture", None)
        if capture is not None and capture.status != BasemapCapture.StatusChoices.READY:
            return f"{obj.name} ({capture.get_status_display().lower()})"
        return obj.name


class TethysAppAdminForm(forms.ModelForm):
    portal_basemaps = PortalBasemapChoiceField(
        queryset=PortalBasemap.objects.exclude(
            basemapcapture__status__in=["processing", "failed", "cancelled"]
        )
        .exclude(
            Q(basemapimage__isnull=False)
            & (
                Q(basemapimage__generated_file__isnull=True)
                | Q(basemapimage__generated_file="")
            )
        )
        .select_related("basemapcapture", "basemapimage")
        .order_by("name"),
        required=False,
        widget=FilteredSelectMultiple(
            verbose_name="Portal Basemaps",
            is_stacked=False,
        ),
    )

    class Meta:
        model = TethysApp
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        refresh_processing_basemaps(
            BasemapCapture.objects.all(), BasemapImage.objects.all()
        )
        if self.instance.pk:
            field = self.fields["portal_basemaps"]
            assigned = self.instance.portal_basemaps.all()
            field.queryset = (
                PortalBasemap.objects.filter(
                    Q(pk__in=field.queryset.values("pk"))
                    | Q(pk__in=assigned.values("pk"))
                )
                .select_related("basemapcapture", "basemapimage")
                .order_by("name")
            )
            field.initial = assigned


class TethysAppAdmin(GuardedModelAdmin):
    form = TethysAppAdminForm
    obj_perms_manage_template = "tethys_apps/guardian/extend_obj_perms_manage.html"
    readonly_fields = (
        "package",
        "manage_app_storage",
        "remove_app",
    )
    fields = (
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
    inlines = [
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

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        form.instance.portal_basemaps.set(form.cleaned_data["portal_basemaps"])

    def has_delete_permission(self, request, obj=None):
        return False

    def has_add_permission(self, request, obj=None):
        return False

    def manage_app_storage(self, app):
        codename = "tethysapp_workspace_quota"
        rqh = WorkspaceQuotaHandler(app)
        current_use = _convert_storage_units(rqh.units, rqh.get_current_use())
        quota = get_quota(app, codename)
        if quota["quota"]:
            quota = _convert_storage_units(quota["units"], quota["quota"])
        else:
            quota = "&#8734;"

        url = reverse("admin:clear_workspace", kwargs={"app_id": app.id})

        return format_html("""
        <span>{} of {}</span>
        <a id="clear-workspace" class="btn btn-danger btn-sm"
        href="{url}">
        Clear Workspace</a>
        """.format(current_use, quota, url=url))

    def remove_app(self, app):
        url = reverse("admin:remove_app", kwargs={"app_id": app.id})
        return format_html(f"""
            <a
                id="remove-app" class="btn btn-danger btn-sm"
                href="{url}"
            >
                Remove App
            </a>
        """)


class TethysExtensionAdmin(GuardedModelAdmin):
    readonly_fields = ("package", "name", "description")
    fields = ("package", "name", "description", "enabled")

    def has_delete_permission(self, request, obj=None):
        return False

    def has_add_permission(self, request, obj=None):
        return False


class CustomUser(UserAdmin):
    def change_view(self, *args, **kwargs):
        if not isinstance(self.inlines, list):
            self.inlines = list(self.inlines)
        extra_inlines = [UserQuotasSettingInline]
        if has_module(UserSocialAuth):
            extra_inlines.append(UserSocialAuthInline)
        for inline in extra_inlines:
            if inline not in self.inlines:
                self.inlines.append(inline)
        response = super().change_view(*args, **kwargs)

        # Remove the extra inlines so they do not interfere with other models that relate to User
        for inline in extra_inlines:
            self.inlines.remove(inline)

        return response


class GOPAppAccessForm(forms.ModelForm):
    class Meta:
        model = Group
        fields = "__all__"

    class Media:
        js = ("tethys_apps/js/group_admin.js",)

    # Override default permissions field to exclude the "Can Access App" permissions,
    # which are handled via the "proxy_apps" and "apps" fields
    permissions = forms.ModelMultipleChoiceField(
        queryset=Permission.objects.exclude(name__iendswith="Can Access App"),
        required=False,
        widget=FilteredSelectMultiple(verbose_name="permissions", is_stacked=False),
    )

    users = forms.ModelMultipleChoiceField(
        queryset=User.objects.all(),
        required=False,
        widget=FilteredSelectMultiple(verbose_name="Users", is_stacked=False),
    )

    proxy_apps = forms.ModelMultipleChoiceField(
        queryset=ProxyApp.objects.all(),
        required=False,
        widget=FilteredSelectMultiple(verbose_name="Proxy Apps", is_stacked=False),
    )

    apps = forms.ModelMultipleChoiceField(
        queryset=TethysApp.objects.all(),
        required=False,
        widget=FilteredSelectMultiple(
            verbose_name="Apps",
            is_stacked=False,
        ),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        # set the apps widget attrs to ensure that the JavaScript can map between the app name and the app package
        # needs to be set here so the queryset is not loaded on import
        apps = self.fields["apps"]
        name_to_package = json.dumps({a.name: a.package for a in apps.queryset})
        apps.widget.attrs = {"data-app-packages": name_to_package}

        if self.instance.pk:
            # initialize the app and proxy apps fields
            for field, model in (
                (apps, TethysApp),
                (self.fields["proxy_apps"], ProxyApp),
            ):
                app_pks = [
                    int(g.object_pk)
                    for g in GroupObjectPermission.objects.filter(
                        group_id=self.instance.pk,
                        content_type_id=model.get_content_type().id,
                    ).distinct()
                ]
                field.initial = model.objects.filter(pk__in=app_pks)

            # initialize users field
            self.initial["users"] = self.instance.user_set.values_list("pk", flat=True)

            # initialize dynamic app fields
            for field in self.fields:
                if "_permissions" in field:
                    perms_pks = (
                        GroupObjectPermission.objects.values_list(
                            "permission_id", flat=True
                        )
                        .filter(group_id=self.instance.pk)
                        .distinct()
                    )
                    self.fields[field].initial = Permission.objects.filter(
                        pk__in=perms_pks,
                        codename__icontains=f'{field.split("_permissions")[0]}:',
                    ).exclude(codename__icontains=":access_app")
                elif "_groups" in field:
                    app_pk = TethysApp.objects.get(package=field.split("_groups")[0]).pk

                    included_groups_pks = []

                    groups_pks = (
                        GroupObjectPermission.objects.values_list("group_id", flat=True)
                        .filter(object_pk=app_pk)
                        .distinct()
                    )

                    current_group_perm_list = (
                        GroupObjectPermission.objects.values_list(
                            "permission_id", flat=True
                        )
                        .filter(object_pk=app_pk, group_id=self.instance.pk)
                        .distinct()
                        .exclude(permission__codename__icontains=":access_app")
                    )

                    for gpk in groups_pks:
                        group_perm_list = (
                            GroupObjectPermission.objects.values_list(
                                "permission_id", flat=True
                            )
                            .filter(group_id=gpk)
                            .distinct()
                        )
                        if set(group_perm_list).issubset(current_group_perm_list):
                            included_groups_pks.append(gpk)

                    if self.fields[field].queryset is not None:
                        self.fields[field].queryset = self.fields[
                            field
                        ].queryset.exclude(pk=self.instance.pk)

                    self.fields[field].initial = Group.objects.filter(
                        pk__in=included_groups_pks
                    ).exclude(pk=self.instance.pk)

    def clean(self):
        for field in self.fields:
            if "_permissions" in field:
                self.cleaned_data[field] = Permission.objects.filter(
                    pk__in=self.data.getlist(field)
                )
            elif "_groups" in field:
                self.cleaned_data[field] = Group.objects.filter(
                    pk__in=self.data.getlist(field)
                )

    def save(self, commit=True):
        group = super().save(commit=False)

        if not group.pk:
            group.save()

        # users
        self.instance.user_set.clear()
        self.instance.user_set.add(*self.cleaned_data["users"])

        # apps
        for field in ("apps", "proxy_apps"):
            assign_query = self.cleaned_data[field]
            if self.fields[field].initial:
                remove_query = self.fields[field].initial.difference(assign_query)

                for app in remove_query:
                    remove_perm(f"{app.package}:access_app", group, app)

            for app in assign_query:
                assign_perm(f"{app.package}:access_app", group, app)

        for field in self.fields:
            # permissions
            if "_permissions" in field:
                assign_perms_query = self.cleaned_data[field]
                if initial := self.fields[field].initial:
                    remove_perms_query = set(initial).difference(
                        set(assign_perms_query)
                    )
                    for perm in remove_perms_query:
                        remove_perm(
                            perm.codename,
                            group,
                            TethysApp.objects.filter(
                                package=field.split("_permissions")[0]
                            ),
                        )
                for perm in assign_perms_query:
                    assign_perm(
                        perm.codename,
                        group,
                        TethysApp.objects.filter(
                            package=field.split("_permissions")[0]
                        ),
                    )
            elif "_groups" in field:
                assign_groups_pks = (
                    self.cleaned_data[field].values_list("pk", flat=True).distinct()
                )
                assign_gperms_pks = (
                    GroupObjectPermission.objects.filter(group_id__in=assign_groups_pks)
                    .values_list("permission_id", flat=True)
                    .distinct()
                )
                assign_gperms_query = Permission.objects.filter(
                    pk__in=assign_gperms_pks
                )
                if self.fields[field].initial:
                    remove_groups_pks = (
                        self.fields[field]
                        .initial.difference(assign_gperms_pks)
                        .values_list("pk", flat=True)
                        .distinct()
                    )
                    remove_gperms_pks = (
                        GroupObjectPermission.objects.filter(
                            group_id__in=remove_groups_pks
                        )
                        .values_list("permission_id", flat=True)
                        .distinct()
                    )
                    remove_gperms_query = Permission.objects.filter(
                        pk__in=remove_gperms_pks
                    )

                    for gperm in remove_gperms_query:
                        remove_perm(
                            gperm.codename,
                            group,
                            TethysApp.objects.filter(package=field.split("_groups")[0]),
                        )
                for gperm in assign_gperms_query:
                    assign_perm(
                        gperm.codename,
                        group,
                        TethysApp.objects.filter(package=field.split("_groups")[0]),
                    )

        return group


def make_gop_app_access_form():
    """
    Create the group form dynamically, adding fields for permissions and groups for each app.
    """
    all_apps = TethysApp.objects.all()

    properties = {}

    for app_qs in all_apps:
        all_permissions_queryset = Permission.objects.filter(
            codename__icontains=app_qs.package
        ).exclude(codename__icontains=":access_app")

        properties[f"{app_qs.package}_permissions"] = forms.ModelMultipleChoiceField(
            queryset=all_permissions_queryset,
            required=False,
            widget=FilteredSelectMultiple(
                verbose_name=f"{app_qs.name} Permissions", is_stacked=False
            ),
        )

        group_with_app_perms = []
        for g in (
            GroupObjectPermission.objects.filter(object_pk=app_qs.pk)
            .values("group_id")
            .distinct()
        ):
            group_with_app_perms.append(int(g["group_id"]))
        all_groups_queryset = Group.objects.filter(pk__in=group_with_app_perms)

        properties[f"{app_qs.package}_groups"] = forms.ModelMultipleChoiceField(
            queryset=all_groups_queryset,
            required=False,
            widget=FilteredSelectMultiple(
                verbose_name=f"{app_qs.name} Groups", is_stacked=False
            ),
        )

    GOPAppAccessFormDynamic = type(
        "GOPAppAccessFormDynamic", (GOPAppAccessForm,), properties
    )

    return GOPAppAccessFormDynamic


class UserKeyAdmin(admin.ModelAdmin):
    fields = ("username", "added_on", "key_type", "enabled", "last_used")
    readonly_fields = ("username", "added_on", "key_type", "last_used")
    list_display = ("username", "added_on", "key_type", "enabled", "last_used")
    list_filter = ("username",)
    model = User_Keys


def register_custom_group():
    class CustomGroup(GroupAdmin):
        def get_form(self, request, obj=None, **kwargs):
            # create the form here rather than at registration time so the
            # database is not queried during app initialization
            try:
                kwargs.setdefault("form", make_gop_app_access_form())
            except (ProgrammingError, OperationalError):
                tethys_log.warning("Unable to create GOP app access form.")
            return super().get_form(request, obj, **kwargs)

    admin.site.unregister(Group)
    admin.site.register(Group, CustomGroup)


def register_user_keys_admin():
    try:
        MFAApp.verbose_name = "Multi-Factor Authentication"
        User_Keys._meta.verbose_name = "Users MFA Key"
        User_Keys._meta.verbose_name_plural = "Users MFA Keys"
        admin.site.register(User_Keys, UserKeyAdmin)
    except (ProgrammingError, MissingOptionalDependency):
        tethys_log.warning("Unable to register UserKeys.")


class ProxyAppAdmin(GuardedModelAdmin):
    obj_perms_manage_template = "tethys_apps/guardian/extend_obj_perms_manage.html"


if has_module(UserSocialAuth):

    class UserSocialAuthInline(admin.TabularInline):
        template = "tethys_portal/admin/edit_inline/tabular.html"
        model = UserSocialAuth
        verbose_name = "Linked OAuth2 Account"
        verbose_name_plural = "Linked OAuth2 Accounts"
        extra = 0
        fields = ("provider", "token_expires", "refresh_button")
        readonly_fields = fields

        class Media:
            js = (
                "tethys_sdk/js/csrf.js",
                "tethys_portal/js/social_token_refresh.js",
            )

        def has_add_permission(self, request, obj=None):
            return False

        def has_delete_permission(self, request, obj=None):
            return False

        def token_expires(self, obj):
            remaining = obj.expiration_timedelta()
            if remaining is None:
                return "Unknown"
            if remaining.total_seconds() <= 0:
                return "Expired"
            return f"in {str(remaining).split('.')[0]}"

        def refresh_button(self, obj):
            if not obj.extra_data.get("refresh_token"):
                return "No refresh token"
            url = reverse("user:social_refresh", kwargs={"association_id": obj.id})
            next_url = reverse("admin:auth_user_change", args=(obj.user_id,))
            url = f"{url}?{urlencode({'next': next_url})}"
            return format_html(
                '<button type="button" class="btn btn-primary btn-sm" '
                'data-social-refresh-url="{}" data-next="{}">Refresh Token</button>',
                reverse("user:social_refresh", kwargs={"association_id": obj.id}),
                reverse("admin:auth_user_change", args=(obj.user_id,)),
            )

        refresh_button.short_description = "Refresh Token"

    class TethysUserSocialAuthAdmin(UserSocialAuthOption):
        list_display = (*UserSocialAuthOption.list_display, "token_expires")
        exclude = ("extra_data",)
        readonly_fields = ("formatted_extra_data", "token_expires", "refresh_button")

        class Media:
            js = (
                "tethys_sdk/js/csrf.js",
                "tethys_portal/js/social_token_refresh.js",
            )

        @admin.display(description="Extra data")
        def formatted_extra_data(self, obj):
            return format_html(
                "<pre>{}</pre>",
                json.dumps(obj.extra_data or {}, indent=2, sort_keys=True, default=str),
            )

        @admin.display(description="Token expires")
        def token_expires(self, obj):
            remaining = obj.expiration_timedelta()
            if remaining is None:
                return "Unknown"
            if remaining.total_seconds() <= 0:
                return "Expired"
            return f"in {str(remaining).split('.')[0]}"

        @admin.display(description="Refresh Token")
        def refresh_button(self, obj):
            if not obj.extra_data.get("refresh_token"):
                return "No refresh token"
            return format_html(
                '<button type="button" class="btn btn-primary btn-sm" '
                'data-social-refresh-url="{}" data-next="{}">Refresh Token</button>',
                reverse("user:social_refresh", kwargs={"association_id": obj.id}),
                reverse("admin:social_django_usersocialauth_change", args=(obj.pk,)),
            )


register_custom_group()
admin.site.unregister(User)
admin.site.register(User, CustomUser)
if has_module(User_Keys):
    register_user_keys_admin()
admin.site.register(ProxyApp, ProxyAppAdmin)
admin.site.register(TethysApp, TethysAppAdmin)
admin.site.register(TethysExtension, TethysExtensionAdmin)
if has_module(UserSocialAuth):
    admin.site.unregister(UserSocialAuth)
    admin.site.register(UserSocialAuth, TethysUserSocialAuthAdmin)
