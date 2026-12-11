from django.contrib import admin
from . import models

@admin.register(models.AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("at", "username", "action", "status", "details")
    search_fields = ("username", "action", "details")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


admin.site.site_header = "School Dashboard administration"
for m in (models.ClassRoom, models.Subject, models.Teaching, models.Student,
          models.Mark, models.Attendance, models.Intervention, models.Notice):
    admin.site.register(m)
