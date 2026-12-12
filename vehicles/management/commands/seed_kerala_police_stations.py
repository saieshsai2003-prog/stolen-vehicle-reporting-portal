import json
import os
from decimal import Decimal
from django.conf import settings
from django.core.management.base import BaseCommand
from vehicles.models import PoliceStation


def apply_kannur_jurisdictions(PoliceStationModel=PoliceStation):
    """Update existing Kannur PoliceStation rows in-place with official Police District,
    Revenue District, Jurisdiction Villages, and Kannur village GeoJSON boundaries."""
    jurisdiction_path = os.path.join(settings.BASE_DIR, "vehicles", "data", "kannur_station_jurisdictions.json")
    villages_path = os.path.join(settings.BASE_DIR, "vehicles", "data", "kannur_villages.geojson")
    if not os.path.exists(jurisdiction_path):
        return 0

    with open(jurisdiction_path, "r", encoding="utf-8") as fp:
        mappings = json.load(fp)

    villages_by_name = {}
    if os.path.exists(villages_path):
        with open(villages_path, "r", encoding="utf-8") as fp:
            gj = json.load(fp)
        for feat in gj.get("features", []):
            vname = ((feat.get("properties") or {}).get("village") or "").strip().lower()
            if vname:
                villages_by_name.setdefault(vname, []).append(feat)

    updated = 0
    for item in mappings:
        code = (item.get("station_code") or "").strip()
        name = (item.get("name") or "").strip()
        rev_dist = (item.get("revenue_district") or "Kannur").strip()
        pol_dist = (item.get("police_district") or "").strip()
        official_villages = item.get("official_villages") or []
        polygon_villages = item.get("polygon_villages") or []

        station = None
        if code:
            station = PoliceStationModel.objects.filter(station_code=code).first()
        if station is None and name:
            station = PoliceStationModel.objects.filter(
                state="Kerala", district__iexact=rev_dist, name__iexact=name
            ).first()
        if station is None:
            continue

        matched_features = []
        for vname in polygon_villages:
            matched_features.extend(villages_by_name.get(vname.strip().lower(), []))

        station.police_district = pol_dist
        station.revenue_district = rev_dist
        station.jurisdiction_villages = official_villages
        if matched_features and not station.jurisdiction_geojson:
            station.jurisdiction_geojson = {
                "type": "FeatureCollection",
                "features": matched_features,
            }
        station.save(
            update_fields=[
                "police_district",
                "revenue_district",
                "jurisdiction_villages",
                "jurisdiction_geojson",
            ]
        )
        updated += 1
    return updated


def seed_stations(PoliceStationModel=PoliceStation):
    data_path = os.path.join(settings.BASE_DIR, "vehicles", "data", "kerala_police_stations.json")
    if not os.path.exists(data_path):
        return 0

    with open(data_path, "r", encoding="utf-8") as fp:
        records = json.load(fp)

    field_names = {f.name for f in PoliceStationModel._meta.fields}
    has_pol_dist = "police_district" in field_names
    has_rev_dist = "revenue_district" in field_names
    has_villages = "jurisdiction_villages" in field_names

    seeded = 0
    for rec in records:
        state = (rec.get("state") or "Kerala").strip()
        district = (rec.get("district") or "").strip()
        pol_dist = (rec.get("kp_district_unit") or rec.get("police_district") or "").strip()
        rev_dist = (rec.get("revenue_district") or district).strip()
        name = (rec.get("name") or "").strip()
        if not district or not name:
            continue

        code = (rec.get("station_code") or "").strip() or None
        lat = rec.get("latitude")
        lng = rec.get("longitude")
        lat_val = Decimal(str(round(float(lat), 7))) if lat is not None else None
        lng_val = Decimal(str(round(float(lng), 7))) if lng is not None else None

        existing = PoliceStationModel.objects.filter(
            state=state, district=district, name=name
        ).first()
        if not existing and code:
            existing = PoliceStationModel.objects.filter(station_code=code).first()

        if existing:
            if not existing.station_code and code:
                existing.station_code = code
            if has_pol_dist and not existing.police_district and pol_dist:
                existing.police_district = pol_dist
            if has_rev_dist and not existing.revenue_district and rev_dist:
                existing.revenue_district = rev_dist
            if not existing.address and rec.get("address"):
                existing.address = rec.get("address", "")
            if not existing.phone and rec.get("phone"):
                existing.phone = rec.get("phone", "")[:30]
            if not existing.email and rec.get("email"):
                existing.email = rec.get("email", "")
            if existing.latitude is None and lat_val is not None:
                existing.latitude = lat_val
            if existing.longitude is None and lng_val is not None:
                existing.longitude = lng_val
            if not existing.jurisdiction_geojson and rec.get("jurisdiction_geojson"):
                existing.jurisdiction_geojson = rec.get("jurisdiction_geojson")
            existing.save()
        else:
            create_kwargs = dict(
                state=state,
                district=district,
                name=name,
                station_code=code,
                address=rec.get("address", ""),
                phone=(rec.get("phone", "") or "")[:30],
                email=rec.get("email", "") or "",
                latitude=lat_val,
                longitude=lng_val,
                jurisdiction_geojson=rec.get("jurisdiction_geojson"),
                is_active=True,
            )
            if has_pol_dist:
                create_kwargs["police_district"] = pol_dist
            if has_rev_dist:
                create_kwargs["revenue_district"] = rev_dist
            PoliceStationModel.objects.create(**create_kwargs)
        seeded += 1

    if has_pol_dist and has_rev_dist and has_villages:
        apply_kannur_jurisdictions(PoliceStationModel)
    return seeded


class Command(BaseCommand):
    help = "Seed verified Kerala Police stations and apply official Kannur City/Rural jurisdiction mappings without duplicating records."

    def handle(self, *args, **options):
        count = seed_stations(PoliceStation)
        self.stdout.write(self.style.SUCCESS(f"Verified {count} Kerala Police stations and updated Kannur jurisdictions."))
