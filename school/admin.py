from django.contrib import admin
from . import models

admin.site.site_header = "School Dashboard administration"
for m in (models.ClassRoom, models.Subject, models.Teaching, models.Student,
          models.Mark, models.Attendance, models.Intervention, models.Notice):
    admin.site.register(m)
