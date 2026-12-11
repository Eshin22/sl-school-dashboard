from django.contrib.auth.models import User
from django.core.validators import MaxValueValidator
from django.db import models

TERMS = [(1, "Term 1"), (2, "Term 2"), (3, "Term 3")]


class ClassRoom(models.Model):
    grade = models.PositiveSmallIntegerField()
    section = models.CharField(max_length=2)
    class_teacher = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL,
                                      related_name="classes")

    class Meta:
        ordering = ["grade", "section"]
        unique_together = ("grade", "section")

    def __str__(self):
        return f"Grade {self.grade}-{self.section}"


class Subject(models.Model):
    name = models.CharField(max_length=60, unique=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Teaching(models.Model):
    """Which teacher teaches which subject to which class."""
    teacher = models.ForeignKey(User, on_delete=models.CASCADE, related_name="teaching")
    classroom = models.ForeignKey(ClassRoom, on_delete=models.CASCADE)
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE)

    class Meta:
        unique_together = ("classroom", "subject")

    def __str__(self):
        return f"{self.teacher.username}: {self.subject} {self.classroom}"


class Student(models.Model):
    admission_no = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=100)
    gender = models.CharField(max_length=1, choices=[("M", "Male"), ("F", "Female")])
    classroom = models.ForeignKey(ClassRoom, on_delete=models.PROTECT, related_name="students")
    guardian_phone = models.CharField(max_length=20, blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return f"{self.admission_no} {self.name}"


class Mark(models.Model):
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="marks")
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE)
    year = models.PositiveSmallIntegerField()
    term = models.PositiveSmallIntegerField(choices=TERMS)
    score = models.PositiveSmallIntegerField(validators=[MaxValueValidator(100)])

    class Meta:
        unique_together = ("student", "subject", "year", "term")
        indexes = [models.Index(fields=["year", "term"])]


class Attendance(models.Model):
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="attendance")
    date = models.DateField(db_index=True)
    present = models.BooleanField(default=True)

    class Meta:
        unique_together = ("student", "date")


class Intervention(models.Model):
    """A follow-up action recorded for a student."""
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="interventions")
    author = models.ForeignKey(User, on_delete=models.PROTECT)
    note = models.TextField(max_length=1000)
    done = models.BooleanField(default=False)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["done", "-created"]


class Notice(models.Model):
    title = models.CharField(max_length=120)
    body = models.TextField(max_length=1000)
    author = models.ForeignKey(User, on_delete=models.PROTECT)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created"]


class Barrier(models.Model):
    """Something making school harder for a student. Sensitive: class teacher and principal only."""
    KINDS = [("money", "Financial difficulty"), ("meals", "Missing meals"), ("transport", "Transport"),
             ("health", "Health"), ("special", "Special learning needs"), ("family", "Family situation")]
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="barriers")
    kind = models.CharField(max_length=10, choices=KINDS)
    support = models.CharField("support given", max_length=200, blank=True)

    class Meta:
        unique_together = ("student", "kind")


class Issue(models.Model):
    CATEGORIES = [("water", "Water"), ("toilet", "Sanitation"), ("safety", "Building safety"),
                  ("weather", "Flood or storm damage"), ("equipment", "Furniture or equipment")]
    category = models.CharField(max_length=10, choices=CATEGORIES)
    description = models.CharField(max_length=300)
    urgent = models.BooleanField(default=False)
    resolved = models.BooleanField(default=False)
    reporter = models.ForeignKey(User, on_delete=models.PROTECT)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["resolved", "-urgent", "-created"]


class Closure(models.Model):
    date = models.DateField(unique=True)
    reason = models.CharField(max_length=120)
    recovered = models.BooleanField("lessons recovered", default=False)

    class Meta:
        ordering = ["-date"]


class AuditLog(models.Model):
    """Append-only: a database trigger blocks updates and deletes."""
    at = models.DateTimeField(auto_now_add=True, db_index=True)
    username = models.CharField(max_length=150)
    action = models.CharField(max_length=60)
    method = models.CharField(max_length=8, blank=True)
    path = models.CharField(max_length=200, blank=True)
    status = models.PositiveSmallIntegerField(null=True)
    ip = models.GenericIPAddressField(null=True)
    details = models.CharField(max_length=1000, blank=True)

    class Meta:
        db_table = "audit_log"
        ordering = ["-id"]
