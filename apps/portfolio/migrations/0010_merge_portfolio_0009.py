"""Merge the independent audit-field and NetExpress content migrations."""

from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("portfolio", "0009_alter_project_audit_last_run_at_and_more"),
        ("portfolio", "0009_update_netexpress_four_portals"),
    ]

    operations = []
