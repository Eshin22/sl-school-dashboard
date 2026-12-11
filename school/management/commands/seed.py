import datetime as dt
import random

from django.conf import settings
from django.contrib.auth.models import Group, User
from django.core.management.base import BaseCommand
from django.db import transaction

from school.models import (Attendance, ClassRoom, Intervention, Mark, Notice, Student,
                           Subject, Teaching)

DEMO_PASSWORD = settings.DEMO_PASSWORD
SUBJECTS = ["Mathematics", "Science", "English", "Sinhala", "History", "Religion", "ICT"]
HARDNESS = {"Mathematics": -8, "Science": -4, "English": -6, "Sinhala": 5, "History": 2,
            "Religion": 8, "ICT": 3}
FIRST_M = ["Kasun", "Nimal", "Tharindu", "Sahan", "Dinuka", "Ravindu", "Arun", "Kavin", "Fazil", "Pradeep"]
FIRST_F = ["Nethmi", "Sanduni", "Dilini", "Hiruni", "Kavya", "Priya", "Fathima", "Ishara", "Amaya", "Tharushi"]
LAST = ["Perera", "Fernando", "Silva", "Jayasinghe", "Bandara", "Wickramasinghe", "Rajapaksha",
        "Selvarajah", "Nazeer", "Gunawardena", "Kumarasinghe", "Sivakumar"]


class Command(BaseCommand):
    help = "Fill an empty database with synthetic demo data."

    def add_arguments(self, parser):
        parser.add_argument("--every", type=int, default=1, help="keep every Nth school day (faster tests)")

    @transaction.atomic
    def handle(self, *args, **options):
        if Student.objects.exists():
            self.stdout.write("Data already exists; nothing changed.")
            return
        rnd = random.Random(7)
        principal = User.objects.create_user("principal", password=DEMO_PASSWORD, first_name="Demo",
                                             last_name="Principal", is_staff=True, is_superuser=True)
        principal.groups.add(Group.objects.get_or_create(name="Principal")[0])
        role = Group.objects.get_or_create(name="Teacher")[0]
        teachers = []
        for i in range(1, 15):
            t = User.objects.create_user(f"teacher{i}", password=DEMO_PASSWORD,
                                         first_name="Teacher", last_name=str(i))
            t.groups.add(role)
            teachers.append(t)
        subjects = [Subject.objects.create(name=n) for n in SUBJECTS]
        classes = []
        for i, (grade, section) in enumerate((g, s) for g in range(6, 12) for s in "AB"):
            c = ClassRoom.objects.create(grade=grade, section=section, class_teacher=teachers[i])
            classes.append(c)
            for j, subj in enumerate(subjects):
                Teaching.objects.create(teacher=teachers[j * 2 + i % 2], classroom=c, subject=subj)
        days, d = [], dt.date(2026, 1, 5)
        while d <= dt.date(2026, 12, 4):
            if d.weekday() < 5 and d.month not in (4, 8):
                days.append(d)
            d += dt.timedelta(1)
        days = days[::options["every"]]
        marks, attendance, number = [], [], 1000
        for c in classes:
            for _ in range(25):
                number += 1
                gender = rnd.choice("MF")
                s = Student.objects.create(
                    admission_no=f"ADM{number}", gender=gender, classroom=c,
                    name=f"{rnd.choice(FIRST_M if gender == 'M' else FIRST_F)} {rnd.choice(LAST)}")
                ability = rnd.gauss(57, 14)
                rate = min(0.99, max(0.55, rnd.gauss(0.91, 0.07) + (ability - 57) / 600))
                drift = rnd.gauss(0, 5)
                for term in (1, 2, 3):
                    for subj in subjects:
                        score = ability + HARDNESS[subj.name] + drift * (term - 1) + rnd.gauss(0, 7)
                        marks.append(Mark(student=s, subject=subj, year=2026, term=term,
                                          score=max(0, min(100, round(score)))))
                attendance += [Attendance(student=s, date=day, present=rnd.random() < rate) for day in days]
        Mark.objects.bulk_create(marks, batch_size=5000)
        Attendance.objects.bulk_create(attendance, batch_size=5000)
        Notice.objects.create(author=principal, title="Welcome",
                              body="This system holds synthetic demo data only.")
        Intervention.objects.create(student=Student.objects.first(), author=principal,
                                    note="Demo: discuss progress at the next parent meeting.")
        self.stdout.write(f"Seeded {Student.objects.count()} students, {len(marks)} marks, "
                          f"{len(attendance)} attendance records.")
