from django.db import migrations


def backfill_assignments(apps, schema_editor):
    User = apps.get_model("auth", "User")
    UserProfile = apps.get_model("vehicles", "UserProfile")
    StolenVehicleReport = apps.get_model("vehicles", "StolenVehicleReport")

    for user in User.objects.all():
        UserProfile.objects.get_or_create(user=user, defaults={"phone_number": ""})

    for report in StolenVehicleReport.objects.all():
        if report.assigned_officer_id:
            report.assignment_status = "Assigned"
            if not report.assigned_at:
                report.assigned_at = report.updated_at or report.created_at
            report.save(update_fields=["assignment_status", "assigned_at"])


def reverse_backfill(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("vehicles", "0013_locationcache_stolenvehiclereport_assigned_at_and_more"),
    ]

    operations = [
        migrations.RunPython(backfill_assignments, reverse_backfill),
    ]
