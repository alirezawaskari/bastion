from django.contrib import admin

from apps.rbac.models import Permission, Role


@admin.register(Permission)
class PermissionAdmin(admin.ModelAdmin):
    list_display = ["codename", "description"]
    search_fields = ["codename"]


@admin.register(Role)
class RoleAdmin(admin.ModelAdmin):
    list_display = ["name", "tenant", "is_system"]
    list_filter = ["tenant", "is_system"]
    filter_horizontal = ["permissions"]
