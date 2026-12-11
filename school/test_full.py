"""Whole-application tests: every route, every action, and the audit row each one leaves."""
import datetime as dt
import io

from django.conf import settings
from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase
from openpyxl import Workbook, load_workbook

from . import audit, audit_text, urls
from . import services as sv
from .models import (Attendance, AuditLog, Barrier, ClassRoom, Closure, Intervention, Issue, Mark,
                     Notice, Student, Subject, Teaching)
from .views import HEADERS, import_marks


def workbook(rows, header=HEADERS):
    book = Workbook()
    book.active.append(header)
    for row in rows:
        book.active.append(row)
    out = io.BytesIO()
    book.save(out)
    out.seek(0)
    out.name = "marks.xlsx"
    return out


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed", every=10, stdout=io.StringIO())
        call_command("seed_extras", stdout=io.StringIO())
        cls.principal = User.objects.get(username="principal")
        cls.teacher = User.objects.get(username="teacher1")
        cls.room = ClassRoom.objects.get(class_teacher=cls.teacher)
        cls.mine = cls.room.students.first()
        cls.other = Student.objects.exclude(classroom__in=sv.classes_for(cls.teacher)).first()
        cls.subject = Subject.objects.get(name="Mathematics")

    def as_principal(self):
        self.client.force_login(self.principal)

    def as_teacher(self):
        self.client.force_login(self.teacher)

    def logged(self, **filters):
        return AuditLog.objects.filter(**filters)


class EveryRouteIsAudited(Base):
    def test_every_route_writes_an_audit_row(self):
        self.as_principal()
        sid = self.mine.id
        note = Intervention.objects.create(student=self.mine, author=self.principal, note="x")
        gets = {"dashboard": "/", "students": "/students/", "student_new": "/students/new/",
                "student": f"/students/{sid}/", "student_edit": f"/students/{sid}/edit/",
                "at_risk": "/at-risk/", "subjects": "/subjects/", "teachers": "/teachers/",
                "marks": "/marks/", "attendance": "/attendance/", "upload": "/upload/",
                "upload_template": "/upload/template/", "export": "/export/", "watch": "/watch/",
                "welfare": "/welfare/", "issues": "/issues/", "closures": "/closures/",
                "staffing": "/staffing/", "audit": "/audit/"}
        for name, url in gets.items():
            with self.subTest(name):
                before = AuditLog.objects.count()
                self.assertEqual(self.client.get(url).status_code, 200)
                self.assertEqual(AuditLog.objects.count(), before + 1)
                row = AuditLog.objects.first()
                self.assertEqual((row.username, row.action), ("principal", f"View: {name}"))
        self.client.post(f"/interventions/{note.id}/done/")
        self.assertTrue(self.logged(action="Change: intervention_done").exists())
        # fails when someone adds a route without adding it here
        self.assertEqual({p.name for p in urls.urlpatterns}, set(gets) | {"intervention_done"})

    def test_every_page_has_a_plain_sentence(self):
        names = audit_text.lookups()
        self.as_principal()
        for url in ("/", f"/students/?class={self.room.id}&q=a", f"/students/{self.mine.id}/",
                    f"/students/{self.mine.id}/edit/", f"/marks/?class={self.room.id}&subject={self.subject.id}",
                    "/attendance/?date=2026-12-01", "/admin/"):
            self.client.get(url)
        texts = [audit_text.describe(i, *names) for i in AuditLog.objects.all()]
        for expected in ("Opened the dashboard", "Viewed the profile of", "Opened the edit form for",
                         "Grade 6-", "Mathematics", "date 2026-12-01", 'search "a"'):
            self.assertTrue(any(expected in t for t in texts), expected)

    def test_signed_out_visitors_are_not_logged(self):
        self.client.get("/")
        self.assertEqual(AuditLog.objects.count(), 0)

    def test_sign_in_out_and_failure(self):
        password = settings.DEMO_PASSWORD
        self.client.post("/login/", {"username": "principal", "password": "bad-guess"})
        self.client.post("/login/", {"username": "principal", "password": password})
        self.client.post("/logout/")
        actions = list(self.logged().values_list("action", flat=True))
        for expected in ("Failed sign in", "Sign in", "Sign out"):
            self.assertIn(expected, actions)
        for secret in ("bad-guess", password):
            self.assertFalse(self.logged(details__contains=secret).exists())

    def test_password_change_is_logged_without_passwords(self):
        self.as_principal()
        self.client.post("/password/", {"old_password": settings.DEMO_PASSWORD,
                                        "new_password1": "NewPass-123", "new_password2": "NewPass-123"})
        row = self.logged(action="Change: password").get()
        self.assertNotIn("NewPass", row.details)
        self.principal.refresh_from_db()
        self.assertTrue(self.principal.check_password("NewPass-123"))


class Actions(Base):
    def test_notice(self):
        self.as_teacher()
        self.assertEqual(self.client.post("/", {"title": "t", "body": "b"}).status_code, 403)
        self.as_principal()
        self.client.post("/", {"title": "Sports day", "body": "Friday"})
        self.assertTrue(Notice.objects.filter(title="Sports day").exists())
        self.assertEqual(sorted(self.logged(action="Change: dashboard").values_list("status", flat=True)), [302, 403])

    def test_add_and_edit_student(self):
        self.as_principal()
        data = {"admission_no": "ADM9999", "name": "Test Child", "gender": "F",
                "classroom": self.room.id, "guardian_phone": "0770000000"}
        self.client.post("/students/new/", data)
        student = Student.objects.get(admission_no="ADM9999")
        self.client.post(f"/students/{student.id}/edit/", {**data, "name": "Renamed"})
        student.refresh_from_db()
        self.assertEqual(student.name, "Renamed")
        self.assertFalse(self.logged(details__contains="0770000000").exists())
        self.assertEqual(self.logged(action__in=["Change: student_new", "Change: student_edit"]).count(), 2)
        self.assertEqual(self.client.post("/students/new/", data).status_code, 200)  # duplicate refused

    def test_follow_up_note(self):
        self.as_teacher()
        self.client.post(f"/students/{self.mine.id}/", {"note": "private words"})
        note = Intervention.objects.get(note="private words")
        self.assertFalse(self.logged(details__contains="private").exists())
        self.client.post(f"/interventions/{note.id}/done/")
        note.refresh_from_db()
        self.assertTrue(note.done)
        self.assertEqual(self.client.get(f"/interventions/{note.id}/done/").status_code, 405)

    def test_marks(self):
        self.as_teacher()
        url = {"class": self.room.id, "subject": self.subject.id, "year": 2027, "term": 1}
        other = self.room.students.last()
        self.client.post("/marks/", {**url, f"s{self.mine.id}": 71, f"s{other.id}": 140})
        self.assertEqual(Mark.objects.get(student=self.mine, year=2027).score, 71)
        self.assertFalse(Mark.objects.filter(student=other, year=2027).exists())
        self.client.post("/marks/", {**url, f"s{self.mine.id}": 71})  # unchanged: no new row
        self.assertEqual(self.logged(action="Mark changed").count(), 1)
        self.assertIn("none -> 71", self.logged(action="Mark changed").get().details)

    def test_marks_refused_for_a_subject_not_taught(self):
        subject = Subject.objects.exclude(teaching__teacher=self.teacher).first()
        room = sv.classes_for(self.teacher).exclude(class_teacher=self.teacher).first()
        self.as_teacher()
        response = self.client.get(f"/marks/?class={room.id}&subject={subject.id}")
        self.assertRedirects(response, "/marks/")

    def test_attendance(self):
        self.as_teacher()
        self.client.post("/attendance/", {"class": self.room.id, "date": "2026-12-07",
                                          "present": [self.mine.id]})
        self.assertEqual(Attendance.objects.filter(date="2026-12-07", present=True).count(), 1)
        self.assertTrue(self.logged(action="Change: attendance").exists())
        self.assertContains(self.client.get(f"/attendance/?class={self.room.id}&date=2026-12-07"),
                            "Already saved")
        self.assertEqual(self.client.get("/attendance/?date=nonsense").status_code, 200)
        self.assertEqual(self.client.get(f"/attendance/?class={self.other.classroom_id}").status_code, 403)

    def test_welfare(self):
        self.as_teacher()
        mine = self.room.students.filter(barriers__isnull=True).first()
        self.client.post("/welfare/", {"student": mine.id, "kind": "meals", "support": "secret help"})
        self.assertTrue(Barrier.objects.filter(student=mine, kind="meals").exists())
        self.assertFalse(self.logged(details__contains="secret help").exists())

    def test_issues(self):
        self.as_teacher()
        self.client.post("/issues/", {"category": "water", "description": "No water", "urgent": "on"})
        item = Issue.objects.get(description="No water")
        self.assertEqual(self.client.post("/issues/", {"toggle": item.id}).status_code, 403)
        self.as_principal()
        self.client.post("/issues/", {"toggle": item.id})
        item.refresh_from_db()
        self.assertTrue(item.resolved)
        self.assertEqual(self.logged(action="Change: issues").count(), 3)

    def test_closures(self):
        self.as_teacher()
        self.assertEqual(self.client.post("/closures/", {"date": "2026-12-10"}).status_code, 403)
        self.as_principal()
        self.client.post("/closures/", {"date": "2026-12-10", "reason": "Strike"})
        item = Closure.objects.get(date="2026-12-10")
        self.client.post("/closures/", {"toggle": item.id})
        item.refresh_from_db()
        self.assertTrue(item.recovered)
        self.client.post("/attendance/", {"class": self.room.id, "date": "2026-12-10"})
        self.assertFalse(Attendance.objects.filter(date="2026-12-10").exists())

    def test_staffing(self):
        self.as_principal()
        gap = next((c, s) for c in ClassRoom.objects.all() for s in Subject.objects.all()
                   if not Teaching.objects.filter(classroom=c, subject=s).exists())
        self.client.post("/staffing/", {"class": gap[0].id, "subject": gap[1].id, "teacher": self.teacher.id})
        self.assertTrue(Teaching.objects.filter(classroom=gap[0], subject=gap[1]).exists())
        self.assertTrue(self.logged(action="Change: staffing").exists())
        self.as_teacher()
        self.assertEqual(self.client.get("/staffing/").status_code, 403)

    def test_upload(self):
        self.as_principal()
        good = [self.mine.admission_no, "Mathematics", 2027, 2, 55]
        self.client.post("/upload/", {"file": workbook([good, [None] * 5])})
        self.assertEqual(Mark.objects.get(student=self.mine, year=2027).score, 55)
        self.assertTrue(self.logged(action="Mark changed").exists())
        self.assertTrue(self.logged(action="Change: upload").exists())
        self.assertContains(self.client.post("/upload/"), "Choose an .xlsx file")

    def test_upload_errors(self):
        adm = self.mine.admission_no
        cases = [(["NOPE", "Mathematics", 2027, 1, 5], "unknown admission"),
                 ([adm, "Alchemy", 2027, 1, 5], "unknown subject"),
                 ([adm, "Mathematics", 1900, 1, 5], "invalid year"),
                 ([adm, "Mathematics", 2027, 1, "x"], "score must be")]
        for row, message in cases:
            with self.subTest(message):
                self.assertIn(message, import_marks(self.principal, workbook([row]))[1][0])
        self.assertIn("First row", import_marks(self.principal, workbook([], ["a"]))[1][0])
        self.assertIn("not a readable", import_marks(self.principal, io.BytesIO(b"junk"))[1][0])
        subject = Subject.objects.exclude(teaching__teacher=self.teacher).first()
        room = sv.classes_for(self.teacher).exclude(class_teacher=self.teacher).first()
        row = [room.students.first().admission_no, subject.name, 2027, 1, 5]
        self.assertIn("do not teach", import_marks(self.teacher, workbook([row]))[1][0])
        self.assertEqual(len(import_marks(self.principal, workbook([["NOPE"] * 5] * 15))[1]), 10)


class AuditPageAndHelpers(Base):
    def test_filters_paging_and_export(self):
        self.as_principal()
        for _ in range(55):
            self.client.get("/")
        self.assertNotContains(self.client.get("/audit/"), "Opened the dashboard")
        response = self.client.get(f"/audit/?views=1&user=princ&date={dt.date.today()}")
        self.assertContains(self.client.get("/audit/?views=1&page=2"), "Page 2")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get("/audit/?date=bad").status_code, 200)
        data = self.client.get("/audit/?export=1&views=1").content
        rows = list(load_workbook(io.BytesIO(data)).active.values)
        self.assertEqual(rows[0][:3], ("Time", "User", "Activity"))
        self.assertGreater(len(rows), 55)

    def test_results_and_broken_logging(self):
        self.assertEqual([audit_text.result(x) for x in (None, 200, 403, 404, 500)],
                         ["OK", "OK", "Blocked", "Not found", "Error"])
        with self.assertLogs("school.audit", "ERROR"):
            audit.record("u", "a", status=-1)  # rejected by the database, must not raise

    def test_helpers(self):
        self.assertEqual([sv.grade_letter(x) for x in (80, 70, 55, 40, 10)], list("ABCSW"))
        self.assertEqual(sv.risk(45, 0, 85, None)[0], 30)
        self.assertEqual(str(self.room), f"Grade {self.room.grade}-{self.room.section}")
        self.assertIn(self.mine.admission_no, str(self.mine))
        self.assertTrue(str(Teaching.objects.first()))
        self.assertEqual(sv.predict_next_term([]), {})
        out = io.StringIO()
        call_command("seed", stdout=out)
        self.assertIn("nothing changed", out.getvalue())

    def test_admin_is_audited_and_cannot_touch_the_log(self):
        self.as_principal()
        self.client.get("/")
        self.assertEqual(self.client.get("/admin/school/auditlog/").status_code, 200)
        self.assertEqual(self.client.get("/admin/school/auditlog/add/").status_code, 403)
        row = AuditLog.objects.last()
        self.assertEqual(self.client.get(f"/admin/school/auditlog/{row.id}/delete/").status_code, 403)
        self.assertTrue(self.logged(path__startswith="/admin/").exists())
