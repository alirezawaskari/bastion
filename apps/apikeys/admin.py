from django.contrib import admin

from apps.apikeys.models import APIKey


@admin.register(APIKey)
class APIKeyAdmin(admin.ModelAdmin):
    list_display = ["prefix", "name", "tenant", "created_by", "last_used_at", "revoked_at"]
    list_filter = ["tenant"]
    readonly_fields = ["key_hash", "prefix"]
