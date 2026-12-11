import datetime as dt

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Avg, Count, Q
from django.db.models.functions import TruncMonth
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from openpyxl import Workbook, load_workbook

from . import audit, audit_text
from . import services as sv
from .forms import ClosureForm, IssueForm, BarrierForm, InterventionForm, NoticeForm, StudentForm
from .models import (TERMS, AuditLog, Attendance, Barrier, Closure, Issue, ClassRoom, Intervention, Mark, Notice, Student,
                     Subject, Teaching)

HEADERS = ["admission_no", "subject", "year", "term", "score"]


def save_mark(user, student, subject, year, term, score):
    """Save a mark and log the old and new value if it changed."""
    old = Mark.objects.filter(student=student, subject=subject, year=year, term=term).values_list(
        "score", flat=True).first()
    if old == score:
        return
    Mark.objects.update_or_create(student=student, subject=subject, year=year, term=term,
                                  defaults={"score": score})
    audit.record(user.get_username(), "Mark changed", details=(
        f"{student.admission_no} {subject.name} {year} T{term}: {'none' if old is None else old} -> {score}"))


def to_int(value, default=None):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def base_context(request):
    """Selected term and class filter, shared by the analysis pages."""
    all_periods = sv.periods() or [(timezone.localdate().year, 1)]
    chosen = tuple(to_int(x) for x in request.GET.get("period", "").split("-"))
    year, term = chosen if chosen in all_periods else all_periods[-1]
    classes = sv.classes_for(request.user)
    classroom = classes.filter(pk=to_int(request.GET.get("class"))).first()
    students = sv.students_for(request.user)
    if classroom:
        students = students.filter(classroom=classroom)
    return {"periods": all_periods, "year": year, "term": term, "classes": classes,
            "classroom": classroom, "students_qs": students,
            "principal": sv.is_principal(request.user)}


def mean(values):
    values = [v for v in values if v is not None]
    return round(sum(values) / len(values), 1) if values else None


@login_required
def dashboard(request):
    ctx = base_context(request)
    form = NoticeForm(request.POST or None)
    if request.method == "POST":
        if not ctx["principal"]:
            raise PermissionDenied
        if form.is_valid():
            form.instance.author = request.user
            form.save()
            return redirect("dashboard")
    rows = sv.student_rows(ctx["students_qs"], ctx["year"], ctx["term"])
    marks = Mark.objects.filter(student__in=ctx["students_qs"])
    now = marks.filter(year=ctx["year"], term=ctx["term"])
    total = now.count()
    by_subject = list(now.values("subject__name").annotate(a=Avg("score")).order_by("subject__name"))
    trend = list(marks.values("year", "term").annotate(a=Avg("score")).order_by("year", "term"))
    by_grade = list(now.values("student__classroom__grade").annotate(a=Avg("score"))
                    .order_by("student__classroom__grade"))
    letters = {k: 0 for k in "ABCSW"}
    for score in now.values_list("score", flat=True):
        letters[sv.grade_letter(score)] += 1
    ol = now.filter(student__classroom__grade__in=[10, 11],
                    subject__name__in=["Mathematics", "Science", "English"])
    ol_ready = ol.values("subject__name").annotate(
        n=Count("id"), ok=Count("id", filter=Q(score__gte=sv.PASS_MARK))).order_by("subject__name")
    followups = Intervention.objects.filter(student__in=ctx["students_qs"], done=False).count()
    actions = [
        ("watch", "On dropout watch", len(sv.absence_watch(ctx["students_qs"]))),
        ("students", "Open follow-ups", followups),
        ("issues", "Urgent facility issues", Issue.objects.filter(urgent=True, resolved=False).count()),
        ("closures", "Lost days to recover", Closure.objects.filter(recovered=False).count()),
    ]
    if ctx["principal"]:
        gaps = ClassRoom.objects.count() * Subject.objects.count() - Teaching.objects.count()
        actions.append(("staffing", "Subjects without teacher", gaps))
    months = list(Attendance.objects.filter(student__in=ctx["students_qs"])
                  .annotate(m=TruncMonth("date")).values("m")
                  .annotate(n=Count("id"), here=Count("id", filter=Q(present=True))).order_by("m"))
    genders = list(now.values("student__gender").annotate(a=Avg("score")).order_by("student__gender"))
    ranking = list(now.values("student__classroom__grade", "student__classroom__section")
                   .annotate(a=Avg("score")).order_by("-a"))
    extra = {
        "months": {"labels": [r["m"].strftime("%b %Y") for r in months],
                   "data": [round(100 * r["here"] / r["n"], 1) for r in months]},
        "gender": {"labels": [{"M": "Boys", "F": "Girls"}[r["student__gender"]] for r in genders],
                   "data": [round(float(r["a"]), 1) for r in genders]},
        "risk": {"labels": ["Low", "Medium", "High"],
                 "data": [sum(r["level"] == x for r in rows) for x in ("Low", "Medium", "High")]},
        "ranking": {"labels": [f"{r['student__classroom__grade']}-{r['student__classroom__section']}" for r in ranking],
                    "data": [round(float(r["a"]), 1) for r in ranking]},
    }
    ctx.update(
        extra=extra, actions=actions, form=form, total_students=len(rows),
        avg=mean(r["avg"] for r in rows), attendance=mean(r["attendance"] for r in rows),
        pass_rate=round(100 * now.filter(score__gte=sv.PASS_MARK).count() / total, 1) if total else None,
        high=sum(r["level"] == "High" for r in rows),
        top=sorted((r for r in rows if r["avg"] is not None), key=lambda r: -r["avg"])[:5],
        worry=sorted((r for r in rows if r["level"] != "Low"), key=lambda r: -r["score"])[:6],
        notices=Notice.objects.select_related("author")[:3],
        charts={
            "subject": {"labels": [r["subject__name"] for r in by_subject],
                        "data": [round(float(r["a"]), 1) for r in by_subject]},
            "trend": {"labels": [f"{r['year']} T{r['term']}" for r in trend],
                      "data": [round(float(r["a"]), 1) for r in trend]},
            "grade": {"labels": [f"Grade {r['student__classroom__grade']}" for r in by_grade],
                      "data": [round(float(r["a"]), 1) for r in by_grade]},
            "letters": {"labels": list(letters), "data": list(letters.values())},
        },
        ol_ready=[{"name": r["subject__name"], "pct": round(100 * r["ok"] / r["n"])} for r in ol_ready],
    )
    return render(request, "school/dashboard.html", ctx)


@login_required
def students(request):
    ctx = base_context(request)
    q = request.GET.get("q", "").strip()
    qs = ctx["students_qs"]
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(admission_no__icontains=q))
    page = Paginator(qs.order_by("classroom__grade", "classroom__section", "name"), 25).get_page(
        request.GET.get("page"))
    ctx.update(page=page, q=q, rows=sv.student_rows(page.object_list, ctx["year"], ctx["term"]))
    return render(request, "school/students.html", ctx)


@login_required
def student_detail(request, pk):
    ctx = base_context(request)
    student = get_object_or_404(sv.students_for(request.user), pk=pk)
    form = InterventionForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.instance.student, form.instance.author = student, request.user
        form.save()
        messages.success(request, "Follow-up saved.")
        return redirect("student", pk=pk)
    marks = list(student.marks.select_related("subject"))
    terms = sorted({(m.year, m.term) for m in marks})
    table = {}
    for m in marks:
        table.setdefault(m.subject.name, {})[(m.year, m.term)] = m.score
    key = (ctx["year"], ctx["term"])
    now = {s: t[key] for s, t in table.items() if key in t}
    ctx.update(
        s=student, row=sv.student_rows([student], *key)[0], form=form,
        prediction=sv.predict_next_term([student]).get(student.id),
        headers=[f"{y} T{t}" for y, t in terms],
        table=[(name, [t.get(p) for p in terms], sv.grade_letter(now[name]) if name in now else "-")
               for name, t in sorted(table.items())],
        notes=student.interventions.select_related("author"),
        charts={
            "radar": {"labels": sorted(now), "data": [now[k] for k in sorted(now)]},
            "trend": {"labels": [f"{y} T{t}" for y, t in terms],
                      "data": [mean(m.score for m in marks if (m.year, m.term) == p) for p in terms]},
        },
    )
    return render(request, "school/student.html", ctx)


@login_required
def student_edit(request, pk=None):
    if not sv.is_principal(request.user):
        raise PermissionDenied
    student = get_object_or_404(Student, pk=pk) if pk else None
    form = StudentForm(request.POST or None, instance=student)
    if request.method == "POST" and form.is_valid():
        saved = form.save()
        messages.success(request, "Student saved.")
        return redirect("student", pk=saved.pk)
    return render(request, "school/student_form.html", {"form": form, "s": student, "principal": True})


@login_required
def at_risk(request):
    ctx = base_context(request)
    rows = [r for r in sv.student_rows(ctx["students_qs"], ctx["year"], ctx["term"])
            if r["level"] != "Low"]
    chances = sv.predict_next_term([r["student"] for r in rows])
    for r in rows:
        r["chance"] = chances.get(r["student"].id)
    ctx["rows"] = sorted(rows, key=lambda r: (-r["score"], r["avg"] or 0))
    return render(request, "school/at_risk.html", ctx)


@login_required
def subjects(request):
    ctx = base_context(request)
    marks = Mark.objects.filter(student__in=ctx["students_qs"], year=ctx["year"], term=ctx["term"])
    rows = list(marks.values("subject__name").annotate(
        avg=Avg("score"), n=Count("id"),
        passed=Count("id", filter=Q(score__gte=sv.PASS_MARK)),
        a=Count("id", filter=Q(score__gte=75))).order_by("avg"))
    for r in rows:
        r["pass_rate"] = round(100 * r["passed"] / r["n"], 1)
    heat = {(r["student__classroom"], r["subject__name"]): round(float(r["a"]))
            for r in marks.values("student__classroom", "subject__name").annotate(a=Avg("score"))}
    names = sorted(r["subject__name"] for r in rows)
    shown = [ctx["classroom"]] if ctx["classroom"] else ctx["classes"]
    ctx.update(rows=rows, names=names,
               heat=[(c, [heat.get((c.id, n)) for n in names]) for c in shown])
    return render(request, "school/subjects.html", ctx)


@login_required
def teachers(request):
    if not sv.is_principal(request.user):
        raise PermissionDenied
    ctx = base_context(request)
    result = {}
    for t in Teaching.objects.select_related("teacher", "subject", "classroom"):
        item = result.setdefault(t.teacher_id, {"user": t.teacher, "subjects": set(),
                                                "classes": [], "scores": []})
        item["subjects"].add(t.subject.name)
        item["classes"].append(str(t.classroom))
        a = Mark.objects.filter(student__classroom=t.classroom, subject=t.subject,
                                year=ctx["year"], term=ctx["term"]).aggregate(a=Avg("score"))["a"]
        item["scores"].append(float(a) if a is not None else None)
    ctx["rows"] = [{**v, "subjects": ", ".join(sorted(v["subjects"])),
                    "load": len(v["classes"]), "avg": mean(v["scores"])} for v in result.values()]
    return render(request, "school/teachers.html", ctx)


@login_required
def mark_entry(request):
    ctx = base_context(request)
    data = request.POST if request.method == "POST" else request.GET
    classroom = ctx["classes"].filter(pk=to_int(data.get("class"))).first()
    subject = Subject.objects.filter(pk=to_int(data.get("subject"))).first()
    year = to_int(data.get("year"), ctx["year"])
    term = to_int(data.get("term"), ctx["term"])
    rows = []
    if classroom and subject and term in (1, 2, 3) and 2000 <= year <= 2100:
        if not sv.can_edit_marks(request.user, classroom, subject):
            messages.error(request, "You do not teach this subject to this class.")
            return redirect("marks")
        students = list(classroom.students.all())
        existing = dict(Mark.objects.filter(student__in=students, subject=subject, year=year,
                                            term=term).values_list("student", "score"))
        if request.method == "POST":
            saved, bad = 0, []
            for s in students:
                raw = request.POST.get(f"s{s.id}", "").strip()
                if not raw:
                    continue
                score = to_int(raw)
                if score is None or not 0 <= score <= 100:
                    bad.append(s.name)
                    continue
                save_mark(request.user, s, subject, year, term, score)
                saved += 1
            messages.success(request, f"{saved} marks saved.")
            if bad:
                messages.error(request, "Not saved (must be 0-100): " + ", ".join(bad))
            return redirect(f"{request.path}?class={classroom.id}&subject={subject.id}&year={year}&term={term}")
        rows = [(s, existing.get(s.id)) for s in students]
    ctx.update(classroom=classroom, subject=subject, year=year, term=term, rows=rows,
               subjects=Subject.objects.all(), terms=TERMS)
    return render(request, "school/marks.html", ctx)


@login_required
def attendance(request):
    ctx = base_context(request)
    data = request.POST if request.method == "POST" else request.GET
    allowed = ctx["classes"] if ctx["principal"] else ClassRoom.objects.filter(class_teacher=request.user)
    wanted = to_int(data.get("class"))
    classroom = allowed.filter(pk=wanted).first() if wanted else allowed.first()
    if wanted and not classroom:
        raise PermissionDenied
    today = timezone.localdate()
    try:
        date = min(dt.date.fromisoformat(data.get("date", "")), today)
    except ValueError:
        date = today
    rows = []
    if classroom:
        students = list(classroom.students.all())
        if request.method == "POST":
            if Closure.objects.filter(date=date).exists():
                messages.error(request, f"School was closed on {date}; attendance not saved.")
                return redirect("attendance")
            present = set(request.POST.getlist("present"))
            with transaction.atomic():
                for s in students:
                    Attendance.objects.update_or_create(
                        student=s, date=date, defaults={"present": str(s.id) in present})
            messages.success(request, f"Attendance saved for {classroom} on {date}.")
            return redirect(f"{request.path}?class={classroom.id}&date={date}")
        saved = dict(Attendance.objects.filter(student__in=students, date=date)
                     .values_list("student", "present"))
        rows = [(s, saved.get(s.id, True)) for s in students]
        ctx["already"] = bool(saved)
    ctx.update(classroom=classroom, classes=allowed, date=date, rows=rows)
    return render(request, "school/attendance.html", ctx)


def xlsx_response(book, name):
    response = HttpResponse(content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    response["Content-Disposition"] = f'attachment; filename="{name}"'
    book.save(response)
    return response


@login_required
def upload_template(request):
    book = Workbook()
    book.active.append(HEADERS)
    first = sv.students_for(request.user).first()
    if first:
        book.active.append([first.admission_no, "Mathematics", timezone.localdate().year, 1, 65])
    return xlsx_response(book, "marks_template.xlsx")


def import_marks(user, file):
    """All-or-nothing import. Returns (count, errors)."""
    try:
        rows = load_workbook(file, read_only=True, data_only=True).active.iter_rows(values_only=True)
        header = [str(c).strip().lower() for c in next(rows)][:5]
    except Exception:
        return 0, ["The file is not a readable .xlsx workbook."]
    if header != HEADERS:
        return 0, [f"First row must be: {', '.join(HEADERS)}"]
    students = {s.admission_no: s for s in sv.students_for(user)}
    subjects = {s.name.lower(): s for s in Subject.objects.all()}
    items, errors = {}, []
    for n, row in enumerate(rows, start=2):
        if not any(c is not None for c in row):
            continue
        adm, subject, year, term, score = (list(row) + [None] * 5)[:5]
        student = students.get(str(adm).strip())
        subj = subjects.get(str(subject).strip().lower())
        year, term, score = to_int(year), to_int(term), to_int(score)
        if not student:
            errors.append(f"Row {n}: unknown admission number, or not your student")
        elif not subj:
            errors.append(f"Row {n}: unknown subject")
        elif not sv.can_edit_marks(user, student.classroom, subj):
            errors.append(f"Row {n}: you do not teach this subject to this class")
        elif year is None or not 2000 <= year <= 2100 or term not in (1, 2, 3):
            errors.append(f"Row {n}: invalid year or term")
        elif score is None or not 0 <= score <= 100:
            errors.append(f"Row {n}: score must be 0-100")
        else:
            items[(student, subj, year, term)] = score
        if len(errors) >= 10:
            break
    if errors:
        return 0, errors
    with transaction.atomic():
        for (student, subj, year, term), score in items.items():
            save_mark(user, student, subj, year, term, score)
    return len(items), []


@login_required
def upload(request):
    errors = []
    if request.method == "POST":
        file = request.FILES.get("file")
        if not file or file.size > 5_000_000:
            errors = ["Choose an .xlsx file smaller than 5 MB."]
        else:
            count, errors = import_marks(request.user, file)
            if not errors:
                messages.success(request, f"Imported {count} marks.")
                return redirect("upload")
    return render(request, "school/upload.html",
                  {"errors": errors, "principal": sv.is_principal(request.user)})


@login_required
def export(request):
    ctx = base_context(request)
    book = Workbook()
    sheet = book.active
    sheet.append(["Admission no", "Name", "Class", "Average", "Attendance %", "Risk", "Reasons"])
    for r in sv.student_rows(ctx["students_qs"], ctx["year"], ctx["term"]):
        s = r["student"]
        sheet.append([s.admission_no, s.name, str(s.classroom),
                      round(r["avg"], 1) if r["avg"] is not None else None,
                      round(r["attendance"], 1) if r["attendance"] is not None else None,
                      r["level"], "; ".join(r["reasons"])])
        for cell in sheet[sheet.max_row][:3]:
            cell.data_type = "s"  # never treat names as formulas
    return xlsx_response(book, f"students_{ctx['year']}_T{ctx['term']}.xlsx")


@login_required
@require_POST
def intervention_done(request, pk):
    item = get_object_or_404(Intervention, pk=pk, student__in=sv.students_for(request.user))
    item.done = not item.done
    item.save(update_fields=["done"])
    return redirect("student", pk=item.student_id)


@login_required
def watch(request):
    ctx = base_context(request)
    ctx["rows"] = sv.absence_watch(ctx["students_qs"])
    return render(request, "school/watch.html", ctx)


@login_required
def welfare(request):
    ctx = base_context(request)
    mine = sv.students_for(request.user)
    if not ctx["principal"]:
        mine = mine.filter(classroom__class_teacher=request.user)
    form = BarrierForm(request.POST or None)
    form.fields["student"].queryset = mine
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Support need recorded.")
        return redirect("welfare")
    items = Barrier.objects.filter(student__in=mine).select_related("student__classroom")
    summary = [(label, sum(i.kind == key for i in items)) for key, label in Barrier.KINDS]
    ctx.update(form=form, items=items.order_by("student__name"), summary=summary)
    return render(request, "school/welfare.html", ctx)


@login_required
def issues(request):
    principal = sv.is_principal(request.user)
    form = IssueForm()
    if request.method == "POST":
        if "toggle" in request.POST:
            if not principal:
                raise PermissionDenied
            item = get_object_or_404(Issue, pk=to_int(request.POST["toggle"]))
            item.resolved = not item.resolved
            item.save(update_fields=["resolved"])
            return redirect("issues")
        form = IssueForm(request.POST)
        if form.is_valid():
            form.instance.reporter = request.user
            form.save()
            messages.success(request, "Issue reported.")
            return redirect("issues")
    return render(request, "school/issues.html", {
        "form": form, "principal": principal, "items": Issue.objects.select_related("reporter")})


@login_required
def closures(request):
    principal = sv.is_principal(request.user)
    form = ClosureForm()
    if request.method == "POST":
        if not principal:
            raise PermissionDenied
        if "toggle" in request.POST:
            item = get_object_or_404(Closure, pk=to_int(request.POST["toggle"]))
            item.recovered = not item.recovered
            item.save(update_fields=["recovered"])
            return redirect("closures")
        form = ClosureForm(request.POST)
        if form.is_valid():
            form.save()
            return redirect("closures")
    items = Closure.objects.all()
    return render(request, "school/closures.html", {
        "form": form, "principal": principal, "items": items,
        "owed": sum(not i.recovered for i in items)})


@login_required
def staffing(request):
    if not sv.is_principal(request.user):
        raise PermissionDenied
    teachers = User.objects.filter(groups__name="Teacher", is_active=True).annotate(
        load=Count("teaching")).order_by("load", "username")
    if request.method == "POST":
        room = get_object_or_404(ClassRoom, pk=to_int(request.POST.get("class")))
        subject = get_object_or_404(Subject, pk=to_int(request.POST.get("subject")))
        teacher = get_object_or_404(teachers, pk=to_int(request.POST.get("teacher")))
        Teaching.objects.update_or_create(classroom=room, subject=subject,
                                          defaults={"teacher": teacher})
        messages.success(request, f"{subject} in {room} assigned.")
        return redirect("staffing")
    taken = set(Teaching.objects.values_list("classroom", "subject"))
    gaps = [(c, s) for c in ClassRoom.objects.all() for s in Subject.objects.all()
            if (c.id, s.id) not in taken]
    return render(request, "school/staffing.html",
                  {"gaps": gaps, "teachers": teachers, "principal": True})


@login_required
def audit_log(request):
    if not sv.is_principal(request.user):
        raise PermissionDenied
    who, what, day = (request.GET.get(k, "").strip() for k in ("user", "action", "date"))
    show_views = request.GET.get("views") == "1"
    items = AuditLog.objects.all()
    if not show_views:
        items = items.exclude(action__startswith="View: ")
    names = audit_text.lookups()
    if who:
        items = items.filter(username__icontains=who)
    if what:
        items = items.filter(action__icontains=what)
    try:
        items = items.filter(at__date=dt.date.fromisoformat(day))
    except ValueError:
        day = ""
    if "export" in request.GET:
        book = Workbook()
        sheet = book.active
        sheet.append(["Time", "User", "Activity", "Result", "IP", "Action", "Path", "Details"])
        for i in items[:10000]:
            sheet.append([timezone.localtime(i.at).strftime("%Y-%m-%d %H:%M:%S"), i.username,
                          audit_text.describe(i, *names), audit_text.result(i.status), i.ip,
                          i.action, i.path, i.details])
            for cell in sheet[sheet.max_row]:
                if isinstance(cell.value, str):
                    cell.data_type = "s"  # never treat logged text as a formula
        return xlsx_response(book, "audit_log.xlsx")
    page = Paginator(items, 50).get_page(request.GET.get("page"))
    for i in page:
        i.text, i.result = audit_text.describe(i, *names), audit_text.result(i.status)
    return render(request, "school/audit.html", {"page": page, "who": who, "what": what, "day": day,
                                                 "views": "1" if show_views else "", "principal": True})
