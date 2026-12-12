from django.db import migrations
from vehicles.management.commands.seed_kerala_police_stations import seed_stations


def forwards_seed(apps, schema_editor):
    PoliceStationModel = apps.get_model("vehicles", "PoliceStation")
    seed_stations(PoliceStationModel)


def backwards_noop(apps, schema_editor):
    # Preserve stations in database on rollback
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("vehicles", "0016_policestation_latitude_policestation_longitude_and_more"),
    ]

    operations = [
        migrations.RunPython(forwards_seed, backwards_noop),
    ]
