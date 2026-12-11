import io

from django.conf import settings
from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase
from openpyxl import Workbook

from . import services as sv
from .models import Attendance, ClassRoom, Mark, Student
from .views import HEADERS, import_marks


class AppTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed", every=10, stdout=io.StringIO())

    def login(self, name):
        self.assertTrue(self.client.login(username=name, password=settings.DEMO_PASSWORD))

    def test_pages_load_for_both_roles(self):
        for name in ("principal", "teacher1"):
            self.login(name)
            student = sv.students_for(User.objects.get(username=name)).first()
            for url in ("/", "/students/", f"/students/{student.id}/", "/at-risk/", "/subjects/",
                        "/marks/", f"/marks/?class={student.classroom_id}&subject=1", "/attendance/",
                        "/upload/", "/upload/template/", "/export/", "/password/"):
                self.assertIn(self.client.get(url).status_code, (200, 302) if "?" in url else (200,), url)

    def test_teacher_is_restricted(self):
        self.login("teacher1")
        mine = sv.classes_for(User.objects.get(username="teacher1"))
        other = Student.objects.exclude(classroom__in=mine).first()
        self.assertEqual(self.client.get(f"/students/{other.id}/").status_code, 404)
        self.assertEqual(self.client.get("/teachers/").status_code, 403)
        self.assertEqual(self.client.get("/students/new/").status_code, 403)
        self.assertEqual(self.client.get(f"/attendance/?class={other.classroom_id}").status_code, 403)

    def test_principal_pages(self):
        self.login("principal")
        for url in ("/teachers/", "/students/new/", "/admin/"):
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_excel_import_is_all_or_nothing(self):
        principal = User.objects.get(username="principal")
        adm = Student.objects.first().admission_no

        def book(rows):
            wb = Workbook()
            wb.active.append(HEADERS)
            for r in rows:
                wb.active.append(r)
            out = io.BytesIO()
            wb.save(out)
            out.seek(0)
            return out

        good = [adm, "Mathematics", 2027, 1, 88]
        count, errors = import_marks(principal, book([good, [adm, "Science", 2027, 1, 140]]))
        self.assertEqual((count, len(errors)), (0, 1))
        self.assertFalse(Mark.objects.filter(year=2027).exists())
        self.assertEqual(import_marks(principal, book([good])), (1, []))

    def test_attendance_save(self):
        self.login("teacher1")
        room = ClassRoom.objects.get(class_teacher__username="teacher1")
        response = self.client.post("/attendance/", {"class": room.id, "date": "2026-12-07"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Attendance.objects.filter(date="2026-12-07", present=False).count(), 25)

    def test_risk_rules(self):
        self.assertEqual(sv.risk(30, 3, 60, -10)[1], "High")
        self.assertEqual(sv.risk(70, 0, 96, 2)[1], "Low")

    def test_dropout_watch_flags_consecutive_absence(self):
        student = Student.objects.first()
        for day in (9, 10, 11):
            Attendance.objects.create(student=student, date=f"2026-12-{day:02}", present=False)
        row = next(r for r in sv.absence_watch(Student.objects.all()) if r["student"] == student)
        self.assertGreaterEqual(row["streak"], 3)
        self.login("teacher1")
        self.assertEqual(self.client.get("/watch/").status_code, 200)

    def test_welfare_limited_to_own_class(self):
        self.login("teacher1")
        other = Student.objects.exclude(classroom__class_teacher__username="teacher1").first()
        response = self.client.post("/welfare/", {"student": other.id, "kind": "money"})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(other.barriers.exists())

    def test_only_principal_resolves_issues(self):
        self.login("teacher1")
        self.client.post("/issues/", {"category": "water", "description": "Tank leaking"})
        from .models import Issue
        item = Issue.objects.get()
        self.assertEqual(self.client.post("/issues/", {"toggle": item.id}).status_code, 403)
        self.login("principal")
        self.client.post("/issues/", {"toggle": item.id})
        item.refresh_from_db()
        self.assertTrue(item.resolved)

    def test_no_attendance_on_closed_day(self):
        from .models import Closure
        Closure.objects.create(date="2026-12-08", reason="Flooding")
        self.login("teacher1")
        room = ClassRoom.objects.get(class_teacher__username="teacher1")
        self.client.post("/attendance/", {"class": room.id, "date": "2026-12-08"})
        self.assertFalse(Attendance.objects.filter(date="2026-12-08").exists())

    def test_staffing_gap_can_be_filled(self):
        from .models import Teaching
        item = Teaching.objects.first()
        data = {"class": item.classroom_id, "subject": item.subject_id,
                "teacher": User.objects.get(username="teacher2").id}
        item.delete()
        self.login("principal")
        self.assertContains(self.client.get("/staffing/"), "1 class subject")
        self.client.post("/staffing/", data)
        self.assertEqual(Teaching.objects.get(classroom=data["class"], subject=data["subject"]).teacher_id,
                         data["teacher"])

    def test_extra_dummy_data_fills_pages(self):
        call_command("seed_extras", stdout=io.StringIO())
        call_command("seed_extras", stdout=io.StringIO())  # safe to repeat
        self.login("principal")
        for url, text in (("/welfare/", "Mid-day meal"), ("/issues/", "tank leaking"),
                          ("/closures/", "Heavy rain"), ("/staffing/", "4 class subject")):
            self.assertContains(self.client.get(url), text)
        self.assertGreaterEqual(len(sv.absence_watch(Student.objects.all())), 6)

    def test_audit_log_records_and_cannot_be_changed(self):
        from django.db import DatabaseError, transaction
        from .models import AuditLog
        self.client.post("/login/", {"username": "principal", "password": "wrong-guess"})
        self.login("principal")
        student = Student.objects.first()
        subject = student.marks.first().subject
        self.client.post("/marks/", {"class": student.classroom_id, "subject": subject.id,
                                     "year": 2026, "term": 1, f"s{student.id}": 99})
        actions = set(AuditLog.objects.values_list("action", flat=True))
        self.assertTrue({"Failed sign in", "Sign in", "Mark changed", "Change: marks"} <= actions)
        self.assertFalse(AuditLog.objects.filter(details__contains="wrong-guess").exists())
        for attempt in (lambda: AuditLog.objects.update(username="x"), lambda: AuditLog.objects.all().delete()):
            with self.assertRaises(DatabaseError), transaction.atomic():
                attempt()
        self.assertContains(self.client.get("/audit/?action=Mark"), "to 99")
        self.assertEqual(self.client.get("/audit/?export=1").status_code, 200)
        self.login("teacher1")
        self.assertEqual(self.client.get("/audit/").status_code, 403)
