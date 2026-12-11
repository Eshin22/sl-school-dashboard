from django.db import migrations

SQL = """
create or replace function audit_log_readonly() returns trigger language plpgsql as
$$ begin raise exception 'audit_log is append-only'; end $$;
create trigger audit_log_no_change before update or delete on audit_log
for each row execute function audit_log_readonly();
"""


class Migration(migrations.Migration):
    dependencies = [("school", "0005_audit_log")]
    operations = [migrations.RunSQL(
        SQL, "drop trigger audit_log_no_change on audit_log; drop function audit_log_readonly();")]
