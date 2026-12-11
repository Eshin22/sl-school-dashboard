"""Access rules, statistics and risk scoring."""
from collections import defaultdict

from django.db.models import Avg, Count, Q

from .models import Attendance, ClassRoom, Mark, Student

PASS_MARK = 35


def is_principal(user):
    return user.is_superuser or user.groups.filter(name="Principal").exists()


def classes_for(user):
    if is_principal(user):
        return ClassRoom.objects.all()
    return ClassRoom.objects.filter(Q(class_teacher=user) | Q(teaching__teacher=user)).distinct()


def students_for(user):
    return Student.objects.filter(classroom__in=classes_for(user)).select_related("classroom")


def can_edit_marks(user, classroom, subject):
    return (is_principal(user) or classroom.class_teacher_id == user.id
            or classroom.teaching_set.filter(teacher=user, subject=subject).exists())


def periods():
    return list(Mark.objects.values_list("year", "term").distinct().order_by("year", "term"))


def grade_letter(score):
    for letter, low in (("A", 75), ("B", 65), ("C", 50), ("S", PASS_MARK)):
        if score >= low:
            return letter
    return "W"


def risk(avg, fails, attendance, change):
    """Transparent rule-based score; returns (score, level, reasons)."""
    score, reasons = 0, []
    if avg is not None and avg < 40:
        score += 40
        reasons.append(f"Very low average ({avg:.0f})")
    elif avg is not None and avg < 50:
        score += 20
        reasons.append(f"Low average ({avg:.0f})")
    if fails >= 2:
        score += 20
        reasons.append(f"{fails} subjects below {PASS_MARK}")
    if attendance is not None and attendance < 80:
        score += 30
        reasons.append(f"Poor attendance ({attendance:.0f}%)")
    elif attendance is not None and attendance < 88:
        score += 10
        reasons.append(f"Attendance slipping ({attendance:.0f}%)")
    if change is not None and change <= -8:
        score += 20
        reasons.append(f"Dropped {-change:.0f} marks since last term")
    score = min(score, 100)
    level = "High" if score >= 50 else "Medium" if score >= 20 else "Low"
    return score, level, reasons


def attendance_rates(students):
    rows = (Attendance.objects.filter(student__in=students).values("student")
            .annotate(total=Count("id"), here=Count("id", filter=Q(present=True))))
    return {r["student"]: 100 * r["here"] / r["total"] for r in rows}


def student_rows(students, year, term):
    """One summary row per student for the chosen term."""
    students = list(students)
    earlier = [p for p in periods() if p < (year, term)]
    avgs = defaultdict(dict)
    fails = {}
    for y, t in [(year, term)] + earlier[-1:]:
        qs = (Mark.objects.filter(student__in=students, year=y, term=t).values("student")
              .annotate(avg=Avg("score"), fails=Count("id", filter=Q(score__lt=PASS_MARK))))
        for r in qs:
            avgs[r["student"]][(y, t)] = float(r["avg"])
            if (y, t) == (year, term):
                fails[r["student"]] = r["fails"]
    attendance = attendance_rates(students)
    rows = []
    for s in students:
        avg = avgs[s.id].get((year, term))
        prev = avgs[s.id].get(earlier[-1]) if earlier else None
        change = avg - prev if avg is not None and prev is not None else None
        att = attendance.get(s.id)
        score, level, reasons = risk(avg, fails.get(s.id, 0), att, change)
        rows.append({"student": s, "avg": avg, "change": change, "attendance": att,
                     "fails": fails.get(s.id, 0), "score": score, "level": level,
                     "reasons": reasons})
    return rows


def predict_next_term(students):
    """Estimated chance of averaging below 40 next term, from a logistic regression
    trained on the school's own consecutive terms. Returns {} if data is too thin."""
    from sklearn.linear_model import LogisticRegression

    history = defaultdict(dict)
    for r in Mark.objects.values("student", "year", "term").annotate(avg=Avg("score")):
        history[r["student"]][(r["year"], r["term"])] = float(r["avg"])
    attendance = attendance_rates(Student.objects.all())
    X, y = [], []
    for sid, terms in history.items():
        keys = sorted(terms)
        for a, b in zip(keys, keys[1:]):
            X.append([terms[a], attendance.get(sid, 90)])
            y.append(terms[b] < 40)
    if len(X) < 50 or len(set(y)) < 2:
        return {}
    model = LogisticRegression(max_iter=1000).fit(X, y)
    ids = [s.id for s in students if s.id in history]
    if not ids:
        return {}
    features = [[history[i][max(history[i])], attendance.get(i, 90)] for i in ids]
    return {i: round(100 * float(p)) for i, p in zip(ids, model.predict_proba(features)[:, 1])}


def absence_watch(students, window=30):
    """Students with 3+ absences in a row, or under 80% over their latest school days."""
    students = list(students)
    dates = list(Attendance.objects.filter(student__in=students).values_list("date", flat=True)
                 .distinct().order_by("-date")[:window])
    history = defaultdict(list)
    for sid, present in (Attendance.objects.filter(student__in=students, date__in=dates)
                         .order_by("-date").values_list("student", "present")):
        history[sid].append(present)
    rows = []
    for s in students:
        days = history[s.id]
        if not days:
            continue
        streak = next((i for i, present in enumerate(days) if present), len(days))
        rate = 100 * sum(days) / len(days)
        if streak >= 3 or rate < 80:
            rows.append({"student": s, "streak": streak, "rate": rate})
    return sorted(rows, key=lambda r: (-r["streak"], r["rate"]))
