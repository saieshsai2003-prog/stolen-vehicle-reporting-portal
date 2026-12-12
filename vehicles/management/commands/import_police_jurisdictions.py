import json
from django.core.management.base import BaseCommand, CommandError
from vehicles.models import PoliceStation


class Command(BaseCommand):
    help = "Import official police station jurisdiction boundaries from a GeoJSON FeatureCollection."

    def add_arguments(self, parser):
        parser.add_argument("geojson_path", type=str, help="Path to GeoJSON FeatureCollection file")
        parser.add_argument("--state", type=str, default="Kerala", help="Default state name if omitted in feature properties")

    def handle(self, *args, **options):
        path = options["geojson_path"]
        default_state = options["state"]
        try:
            with open(path, "r", encoding="utf-8") as fp:
                data = json.load(fp)
        except Exception as exc:
            raise CommandError(f"Unable to read GeoJSON file: {exc}")

        features = data.get("features", [])
        if not features:
            raise CommandError("GeoJSON contains no features.")

        imported = 0
        for feat in features:
            props = feat.get("properties", {})
            geom = feat.get("geometry")
            name = (props.get("police_station") or props.get("station_name") or props.get("name") or "").strip()
            district = (props.get("district") or "").strip()
            state = (props.get("state") or default_state).strip()
            code = (props.get("station_code") or props.get("code") or "").strip() or None
            if not name or not district or not geom:
                continue

            PoliceStation.objects.update_or_create(
                state=state,
                district=district,
                name=name,
                defaults={
                    "station_code": code,
                    "address": props.get("address", ""),
                    "phone": props.get("phone", ""),
                    "email": props.get("email", ""),
                    "jurisdiction_geojson": geom,
                    "is_active": True,
                },
            )
            imported += 1

        self.stdout.write(self.style.SUCCESS(f"Imported/updated {imported} police station jurisdictions."))
