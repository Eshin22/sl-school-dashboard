import datetime as dt

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.db import transaction

from school.models import (Attendance, Barrier, ClassRoom, Closure, Intervention, Issue, Notice, Student,
                           Subject, Teaching)


class Command(BaseCommand):
    help = "Add dummy records to the newer pages. Run after seed, on demo data only."

    @transaction.atomic
    def handle(self, *args, **options):
        principal = User.objects.get(username="principal")
        students = list(Student.objects.order_by("admission_no"))

        if not Barrier.objects.exists():
            kinds = [k for k, _ in Barrier.KINDS]
            support = ["Free books arranged", "Mid-day meal", "", "Referred to clinic", "Extra class", ""]
            for i, student in enumerate(students[::11][:24]):
                Barrier.objects.create(student=student, kind=kinds[i % 6], support=support[(i // 2) % 6])

        if not Issue.objects.exists():
            for category, text, urgent, resolved in [
                    ("water", "Drinking water tank leaking near Grade 6 block", True, False),
                    ("toilet", "Two girls' toilets out of order", True, False),
                    ("safety", "Cracked wall in the old hall", False, False),
                    ("weather", "Roof sheets lifted in Grade 9 classroom", True, True),
                    ("equipment", "12 desks and chairs need repair", False, False)]:
                Issue.objects.create(category=category, description=text, urgent=urgent,
                                     resolved=resolved, reporter=principal)

        if not Closure.objects.exists():
            for day, reason, recovered in [(dt.date(2026, 8, 4), "Flooding", True),
                                           (dt.date(2026, 12, 8), "Heavy rain", False),
                                           (dt.date(2026, 12, 9), "Heavy rain", False)]:
                if not Attendance.objects.filter(date=day).exists():
                    Closure.objects.create(date=day, reason=reason, recovered=recovered)

        # Dropout watch: give a few students a recent run of absences
        recent = list(Attendance.objects.values_list("date", flat=True).distinct().order_by("-date")[:5])
        picked = students[3::47][:6]
        Attendance.objects.filter(student__in=picked, date__in=recent).update(present=False)

        if Intervention.objects.count() < 2:
            for i, student in enumerate(picked):
                Intervention.objects.create(student=student, author=principal, done=i % 3 == 0,
                                            note="Phoned guardian about repeated absence.")

        if Notice.objects.count() < 2:
            Notice.objects.create(author=principal, title="Term 3 reports",
                                  body="Class teachers, please check all marks are entered.")

        # Staffing gaps: leave a few class subjects without a teacher, once
        if Teaching.objects.count() == ClassRoom.objects.count() * Subject.objects.count():
            Teaching.objects.filter(pk__in=[t.pk for t in Teaching.objects.order_by("pk")[5::23][:4]]).delete()

        self.stdout.write(f"barriers={Barrier.objects.count()} issues={Issue.objects.count()} "
                          f"closures={Closure.objects.count()} notes={Intervention.objects.count()} "
                          f"watch_students={len(picked)} teaching={Teaching.objects.count()}")
