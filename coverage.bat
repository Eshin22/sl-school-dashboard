@echo off
cd /d "%~dp0"
.venv\Scripts\coverage run manage.py test school --noinput && .venv\Scripts\coverage report && .venv\Scripts\coverage html && start htmlcov\index.html
