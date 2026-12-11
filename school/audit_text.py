"""Turns raw audit rows into plain sentences."""
import re

from .models import ClassRoom, Student, Subject

PAGES = {"": "the dashboard", "students": "the student list", "at-risk": "the at-risk list", "watch": "dropout watch",
         "welfare": "student welfare", "subjects": "subject analysis", "teachers": "the teachers page",
         "staffing": "staffing gaps", "marks": "mark entry", "attendance": "attendance", "closures": "school closures",
         "issues": "facility issues", "upload": "Excel upload", "upload/template": "the marks template",
         "export": "the student list (Excel)", "audit": "the audit log", "password": "the password page",
         "students/new": "the new student form", "admin": "the administration panel"}
CHANGES = {"": "Posted a notice", "attendance": "Saved attendance", "marks": "Submitted the mark sheet",
           "upload": "Uploaded a marks file", "welfare": "Recorded a student support need",
           "issues": "Reported or updated a facility issue", "closures": "Added or updated a school closure",
           "staffing": "Assigned a teacher to a subject", "password": "Changed their password",
           "students/new": "Added a student", "teachers": "Added a teacher"}


def lookups():
    return ({str(c.id): str(c) for c in ClassRoom.objects.all()},
            {str(s.id): f"{s.name} ({s.admission_no})" for s in Student.objects.all()},
            {str(s.id): s.name for s in Subject.objects.all()})


def describe(item, classes, students, subjects):
    if not (item.action.startswith("View: ") or item.action.startswith("Change: ")):
        if item.action == "Mark changed":
            return "Changed a mark: " + item.details.replace(" -> ", " to ").replace(": none to", ": new,")
        return {"Sign in": "Signed in", "Sign out": "Signed out",
                "Failed sign in": "Tried to sign in with a wrong password"}.get(item.action, item.action)
    path = item.path.strip("/")
    values = dict(p.split("=", 1) for p in item.details.split("; ") if "=" in p)
    change = item.action.startswith("Change: ")
    match = re.fullmatch(r"students/(\d+)(/.*)?", path)
    if match:
        who = students.get(match[1], "a student")
        if match[2] and match[2].startswith("/edit"):
            return ("Edited the details of " if change else "Opened the edit form for ") + who
        return ("Updated follow-up notes for " if change else "Viewed the profile of ") + who
    if path.startswith("interventions/"):
        return "Updated a follow-up note"
    if change:
        text = CHANGES.get(path) or ("Updated " + PAGES.get(path.split("/")[0], path))
    else:
        text = "Opened " + PAGES.get(path, path)
    extra = [classes.get(values.get("class")), subjects.get(values.get("subject")),
             f"date {values['date']}" if values.get("date") else None,
             f'search "{values["q"]}"' if values.get("q") else None]
    extra = ", ".join(x for x in extra if x)
    return f"{text} ({extra})" if extra else text


def result(status):
    if status is None or status < 400:
        return "OK"
    return {403: "Blocked", 404: "Not found"}.get(status, "Error")
