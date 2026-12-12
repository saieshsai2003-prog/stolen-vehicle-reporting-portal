import json
import os
from django.conf import settings
from django.db import migrations
from vehicles.management.commands.seed_kerala_police_stations import apply_kannur_jurisdictions


def forwards_populate(apps, schema_editor):
    PoliceStationModel = apps.get_model("vehicles", "PoliceStation")

    # Populate police_district & revenue_district across all existing Kerala stations without inserting duplicates
    data_path = os.path.join(settings.BASE_DIR, "vehicles", "data", "kerala_police_stations.json")
    if os.path.exists(data_path):
        with open(data_path, "r", encoding="utf-8") as fp:
            records = json.load(fp)
        by_code = {
            (r.get("station_code") or "").strip(): r
            for r in records
            if r.get("station_code")
        }
        for st in PoliceStationModel.objects.all():
            changed = False
            if not st.revenue_district and st.district:
                st.revenue_district = st.district
                changed = True
            rec = by_code.get((st.station_code or "").strip())
            if rec and not st.police_district and rec.get("kp_district_unit"):
                st.police_district = rec["kp_district_unit"]
                changed = True
            if changed:
                st.save(update_fields=["police_district", "revenue_district"])

    # Apply official Kannur City & Kannur Rural jurisdiction villages + village GeoJSON boundaries
    apply_kannur_jurisdictions(PoliceStationModel)


def backwards_noop(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("vehicles", "0020_policestation_jurisdiction_villages_and_more"),
    ]

    operations = [
        migrations.RunPython(forwards_populate, backwards_noop),
    ]
