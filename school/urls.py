from django.urls import path
from . import views as v

urlpatterns = [
    path("", v.dashboard, name="dashboard"),
    path("students/", v.students, name="students"),
    path("students/new/", v.student_edit, name="student_new"),
    path("students/<int:pk>/", v.student_detail, name="student"),
    path("students/<int:pk>/edit/", v.student_edit, name="student_edit"),
    path("at-risk/", v.at_risk, name="at_risk"),
    path("subjects/", v.subjects, name="subjects"),
    path("teachers/", v.teachers, name="teachers"),
    path("marks/", v.mark_entry, name="marks"),
    path("attendance/", v.attendance, name="attendance"),
    path("upload/", v.upload, name="upload"),
    path("upload/template/", v.upload_template, name="upload_template"),
    path("export/", v.export, name="export"),
    path("interventions/<int:pk>/done/", v.intervention_done, name="intervention_done"),
    path("watch/", v.watch, name="watch"),
    path("welfare/", v.welfare, name="welfare"),
    path("issues/", v.issues, name="issues"),
    path("closures/", v.closures, name="closures"),
    path("staffing/", v.staffing, name="staffing"),
    path("audit/", v.audit_log, name="audit"),
]
