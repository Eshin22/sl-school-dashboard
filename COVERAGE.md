# Test coverage

34 tests, all passing. Line and branch coverage of `school/` and `config/` (migrations and tests excluded).

Run `coverage.bat` for the full HTML report. The run can take over 10 minutes.

```
Name                                        Stmts   Miss Branch BrPart  Cover   Missing
---------------------------------------------------------------------------------------
config/__init__.py                              0      0      0      0   100%
config/settings.py                             24      0      2      1    96%   44->46
config/urls.py                                  4      0      0      0   100%
school/__init__.py                              0      0      0      0   100%
school/admin.py                                15      0      2      0   100%
school/apps.py                                  5      0      0      0   100%
school/audit.py                                34      0      2      0   100%
school/audit_text.py                           32      1     14      1    96%   41
school/forms.py                                29      0      0      0   100%
school/management/__init__.py                   0      0      0      0   100%
school/management/commands/__init__.py          0      0      0      0   100%
school/management/commands/seed.py             63      0     20      0   100%
school/management/commands/seed_extras.py      34      0     22      1    98%   39->36
school/models.py                              102      0      0      0   100%
school/services.py                            104      2     44      2    97%   116, 138
school/urls.py                                  3      0      0      0   100%
school/views.py                               404      0    132      6    99%   72->76, 301->318, 334->336, 389->392, 460->465, 482->485
---------------------------------------------------------------------------------------
TOTAL                                         853      3    238     11    99%
```
