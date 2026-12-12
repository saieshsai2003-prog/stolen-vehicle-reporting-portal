from django.db import migrations
from django.utils import timezone


def backfill_references(apps, schema_editor):
    StolenVehicleReport = apps.get_model("vehicles", "StolenVehicleReport")
    for report in StolenVehicleReport.objects.all().order_by("id"):
        updated_fields = []
        created_year = (
            timezone.localtime(report.created_at).year
            if report.created_at
            else timezone.localtime(timezone.now()).year
        )
        if not report.report_reference_number:
            report.report_reference_number = f"REF-{created_year}-{report.id:05d}"
            updated_fields.append("report_reference_number")
        if (
            report.status in ("Verified", "Recovery Requested", "Recovered")
            and not report.verification_reference_number
        ):
            report.verification_reference_number = f"VER-{created_year}-{report.id:05d}"
            updated_fields.append("verification_reference_number")
        if updated_fields:
            report.save(update_fields=updated_fields)


def reverse_backfill(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("vehicles", "0011_stolenvehiclereport_accused_details_and_more"),
    ]

    operations = [
        migrations.RunPython(backfill_references, reverse_backfill),
    ]
