# EduPulse: Sri Lanka school performance dashboard

Django + PostgreSQL 18 (port 5433), database `sl_school_dashboard`.

![Principal dashboard with summary cards and charts](docs/dashboard.png)

*Preview with synthetic demo data.*

## Audit log
Every request, sign-in and mark change is stored in the append-only `audit_log` table. The principal can filter and export it under **Audit log**.

## Run
Double-click `run.bat`, then open http://127.0.0.1:8000

## Demo logins (change before real use)
Users `principal` and `teacher1` to `teacher14`; the password is `DEMO_PASSWORD` in your `.env`.

## New machine
    python -m venv .venv
    .venv\Scripts\pip install -r requirements.txt
Create the database and a `.env` file (DB_NAME, DB_USER, DB_PASSWORD, DB_HOST, DB_PORT, SECRET_KEY, DEMO_PASSWORD; see `.env.example`), then:
    .venv\Scripts\python manage.py migrate
    .venv\Scripts\python manage.py seed
    .venv\Scripts\python manage.py seed_extras

## Tests
    .venv\Scripts\python manage.py test school

## Before using real student data
All data here is synthetic. Get permission first, change all passwords, set DEBUG = False,
host behind HTTPS, use a dedicated database user instead of `postgres`, and arrange backups.
Charts and styling load from a CDN, so the browser needs internet access.

## Features for common school problems
- **Dropout watch:** repeated or frequent absence
- **Welfare:** barriers such as money, meals, transport or health (class teacher and principal only)
- **Facility issues:** water, sanitation, safety and storm damage
- **Closures:** days lost and whether lessons were recovered
- **Staffing gaps:** class subjects with no teacher
