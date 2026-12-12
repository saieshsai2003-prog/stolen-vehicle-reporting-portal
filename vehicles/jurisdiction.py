import json
import os
import re
from urllib.parse import quote, urlencode
from urllib.request import urlopen

from django.conf import settings
from django.db.models import Q

from .models import LocationCache, PoliceStation


STATE_ALIASES = {
    "keralam": "Kerala",
    "kerala": "Kerala",
}

DISTRICT_ALIASES = {
    "trivandrum": "Thiruvananthapuram",
    "thiruvananthapuram": "Thiruvananthapuram",
    "quilon": "Kollam",
    "kollam": "Kollam",
    "pathanamthitta": "Pathanamthitta",
    "alleppey": "Alappuzha",
    "alappuzha": "Alappuzha",
    "kottayam": "Kottayam",
    "idukki": "Idukki",
    "cochin": "Ernakulam",
    "ernakulam": "Ernakulam",
    "trichur": "Thrissur",
    "thrissur": "Thrissur",
    "palghat": "Palakkad",
    "palakkad": "Palakkad",
    "malapuram": "Malappuram",
    "malappuram": "Malappuram",
    "calicut": "Kozhikode",
    "kozhikode": "Kozhikode",
    "wayanad": "Wayanad",
    "cannanore": "Kannur",
    "kannur": "Kannur",
    "kasaragod": "Kasaragod",
    "kasargod": "Kasaragod",
}

_DISTRICT_BOUNDARIES_CACHE = None
_VILLAGE_BOUNDARIES_CACHE = None


def normalize_state_name(name):
    if not name:
        return ""
    cleaned = str(name).strip()
    return STATE_ALIASES.get(cleaned.lower(), cleaned)


def normalize_district_name(name):
    if not name:
        return ""
    cleaned = str(name).strip()
    for suffix in (" district", " District", " city", " City", " rural", " Rural"):
        if cleaned.endswith(suffix):
            cleaned = cleaned[: -len(suffix)].strip()
    return DISTRICT_ALIASES.get(cleaned.lower(), cleaned)


def _ring_bbox(ring):
    xs = [pt[0] for pt in ring]
    ys = [pt[1] for pt in ring]
    return (min(xs), min(ys), max(xs), max(ys))


def _point_in_ring(lng, lat, ring):
    """Ray-casting point-in-ring test. Ring coordinates are [lng, lat]."""
    n = len(ring)
    if n < 3:
        return False
    inside = False
    j = n - 1
    for i in range(n):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        # Check if point lies on boundary segment
        if min(xi, xj) - 1e-12 <= lng <= max(xi, xj) + 1e-12 and min(yi, yj) - 1e-12 <= lat <= max(yi, yj) + 1e-12:
            cross = (lat - yi) * (xj - xi) - (lng - xi) * (yj - yi)
            if abs(cross) <= 1e-10:
                return True
        if ((yi > lat) != (yj > lat)) and (
            lng < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-15) + xi
        ):
            inside = not inside
        j = i
    return inside


def _point_in_polygon_coords(lng, lat, polygon_coords):
    """Test point against GeoJSON Polygon coordinates (outer ring + optional hole rings)."""
    if not polygon_coords:
        return False
    outer = polygon_coords[0]
    minx, miny, maxx, maxy = _ring_bbox(outer)
    if not (minx <= lng <= maxx and miny <= lat <= maxy):
        return False
    if not _point_in_ring(lng, lat, outer):
        return False
    for hole in polygon_coords[1:]:
        if _point_in_ring(lng, lat, hole):
            return False
    return True


def point_in_geometry(lng, lat, geojson_obj):
    """
    Test if (lng, lat) falls inside a GeoJSON Polygon, MultiPolygon,
    Feature, or FeatureCollection.
    """
    if not geojson_obj or not isinstance(geojson_obj, dict):
        return False
    gtype = geojson_obj.get("type")
    if gtype == "Feature":
        return point_in_geometry(lng, lat, geojson_obj.get("geometry"))
    if gtype == "FeatureCollection":
        return any(
            point_in_geometry(lng, lat, feat)
            for feat in geojson_obj.get("features", [])
        )
    if gtype == "Polygon":
        return _point_in_polygon_coords(lng, lat, geojson_obj.get("coordinates", []))
    if gtype == "MultiPolygon":
        return any(
            _point_in_polygon_coords(lng, lat, poly)
            for poly in geojson_obj.get("coordinates", [])
        )
    return False


def _load_district_boundaries():
    global _DISTRICT_BOUNDARIES_CACHE
    if _DISTRICT_BOUNDARIES_CACHE is not None:
        return _DISTRICT_BOUNDARIES_CACHE

    loaded = []
    data_dir = os.path.join(settings.BASE_DIR, "vehicles", "data")
    if os.path.isdir(data_dir):
        for fname in sorted(os.listdir(data_dir)):
            if fname.endswith("_districts.geojson"):
                fpath = os.path.join(data_dir, fname)
                try:
                    with open(fpath, "r", encoding="utf-8") as fp:
                        gj = json.load(fp)
                    for feat in gj.get("features", []):
                        props = feat.get("properties", {})
                        geom = feat.get("geometry")
                        state = normalize_state_name(props.get("state", "Kerala"))
                        district = normalize_district_name(
                            props.get("district") or props.get("name", "")
                        )
                        if geom and district:
                            loaded.append((state, district, geom))
                except Exception:
                    pass

    _DISTRICT_BOUNDARIES_CACHE = loaded
    return _DISTRICT_BOUNDARIES_CACHE


def detect_district_from_boundaries(lat, lng):
    """Match (lat, lng) against local official GeoJSON district boundary polygons."""
    try:
        lat_f = float(lat)
        lng_f = float(lng)
    except (TypeError, ValueError):
        return "", ""

    for state, district, geom in _load_district_boundaries():
        if point_in_geometry(lng_f, lat_f, geom):
            return state, district
    return "", ""


def _load_village_boundaries():
    global _VILLAGE_BOUNDARIES_CACHE
    if _VILLAGE_BOUNDARIES_CACHE is not None:
        return _VILLAGE_BOUNDARIES_CACHE

    loaded = []
    data_dir = os.path.join(settings.BASE_DIR, "vehicles", "data")
    if os.path.isdir(data_dir):
        for fname in sorted(os.listdir(data_dir)):
            if fname.endswith("_villages.geojson"):
                fpath = os.path.join(data_dir, fname)
                try:
                    with open(fpath, "r", encoding="utf-8") as fp:
                        gj = json.load(fp)
                    for feat in gj.get("features", []):
                        props = feat.get("properties", {})
                        geom = feat.get("geometry")
                        district = normalize_district_name(props.get("district", ""))
                        village = str(props.get("village") or props.get("NAME") or "").strip()
                        if geom and village:
                            loaded.append((district, village, geom))
                except Exception:
                    pass

    _VILLAGE_BOUNDARIES_CACHE = loaded
    return _VILLAGE_BOUNDARIES_CACHE


def detect_village_from_boundaries(lat, lng, district=""):
    """Match (lat, lng) against local verified GeoJSON village boundary polygons."""
    try:
        lat_f = float(lat)
        lng_f = float(lng)
    except (TypeError, ValueError):
        return "", ""

    norm_d = normalize_district_name(district).lower() if district else ""
    for v_district, village, geom in _load_village_boundaries():
        if norm_d and v_district and v_district.lower() != norm_d:
            continue
        if point_in_geometry(lng_f, lat_f, geom):
            return v_district, village
    return "", ""


def _extract_state_district_from_v4(result):
    state = ""
    district = ""
    level2 = ""
    level3 = ""
    for comp in result.get("addressComponents", []):
        types = comp.get("types", [])
        long_text = comp.get("longText", "")
        if "administrative_area_level_1" in types and not state:
            state = normalize_state_name(long_text)
        elif "administrative_area_level_3" in types and not level3:
            level3 = normalize_district_name(long_text)
        elif "administrative_area_level_2" in types and not level2:
            level2 = normalize_district_name(long_text)

    # In Google Geocoding v4 for India, districts are frequently in level_3 (or level_2 in some states)
    if level3:
        district = level3
    elif level2:
        district = level2
    return state, district


def reverse_geocode_coords(lat, lng):
    """Reverse-geocode (lat, lng) with DB caching + local Kerala district polygon check."""
    try:
        lat_f = float(lat)
        lng_f = float(lng)
    except (TypeError, ValueError):
        return {"formatted_address": "", "state": "", "district": ""}

    cache_key = f"latlng:{lat_f:.4f},{lng_f:.4f}"
    cached = LocationCache.objects.filter(cache_key=cache_key).first()
    if cached:
        state = cached.state
        district = cached.district
        if not district:
            b_state, b_district = detect_district_from_boundaries(lat_f, lng_f)
            if b_district:
                state = b_state or state
                district = b_district
        return {
            "formatted_address": cached.formatted_address,
            "state": state,
            "district": district,
        }

    formatted_address = ""
    state = ""
    district = ""

    api_key = getattr(settings, "GOOGLE_GEOCODING_API_KEY", None)
    if api_key:
        url = f"https://geocode.googleapis.com/v4/geocode/location/{lat_f},{lng_f}"
        params = urlencode({"key": api_key, "languageCode": "en", "regionCode": "IN"})
        try:
            with urlopen(f"{url}?{params}", timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            results = data.get("results", [])
            if results:
                formatted_address = results[0].get("formattedAddress", "")
                state, district = _extract_state_district_from_v4(results[0])
        except Exception:
            pass

    # Authoritative local boundary cross-check / offline fallback for Kerala districts
    b_state, b_district = detect_district_from_boundaries(lat_f, lng_f)
    if b_district:
        state = b_state or state
        district = b_district

    if formatted_address or district or state:
        LocationCache.objects.update_or_create(
            cache_key=cache_key,
            defaults={
                "latitude": round(lat_f, 7),
                "longitude": round(lng_f, 7),
                "formatted_address": formatted_address[:500],
                "state": state[:100],
                "district": district[:100],
            },
        )

    return {
        "formatted_address": formatted_address,
        "state": state,
        "district": district,
    }


def forward_geocode_address(address):
    """Forward-geocode a text address to coordinates, state, and district with caching."""
    cleaned = " ".join(str(address or "").strip().split())
    if not cleaned:
        return None

    cache_key = f"addr:{cleaned.lower()[:220]}"
    cached = LocationCache.objects.filter(cache_key=cache_key).first()
    if cached and cached.latitude is not None and cached.longitude is not None:
        return {
            "latitude": float(cached.latitude),
            "longitude": float(cached.longitude),
            "formatted_address": cached.formatted_address or cleaned,
            "state": cached.state,
            "district": cached.district,
        }

    api_key = getattr(settings, "GOOGLE_GEOCODING_API_KEY", None)
    if not api_key:
        return None

    url = f"https://geocode.googleapis.com/v4/geocode/address/{quote(cleaned)}"
    params = urlencode({"key": api_key, "languageCode": "en", "regionCode": "IN"})
    try:
        with urlopen(f"{url}?{params}", timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        results = data.get("results", [])
        if not results:
            return None
        top = results[0]
        loc = top.get("location", {})
        lat_f = loc.get("latitude")
        lng_f = loc.get("longitude")
        if lat_f is None or lng_f is None:
            return None

        formatted_address = top.get("formattedAddress", cleaned)
        state, district = _extract_state_district_from_v4(top)

        b_state, b_district = detect_district_from_boundaries(lat_f, lng_f)
        if b_district:
            state = b_state or state
            district = b_district

        LocationCache.objects.update_or_create(
            cache_key=cache_key,
            defaults={
                "latitude": round(float(lat_f), 7),
                "longitude": round(float(lng_f), 7),
                "formatted_address": formatted_address[:500],
                "state": state[:100],
                "district": district[:100],
            },
        )
        return {
            "latitude": float(lat_f),
            "longitude": float(lng_f),
            "formatted_address": formatted_address,
            "state": state,
            "district": district,
        }
    except Exception:
        return None


def _geometry_bbox_area(geojson_obj):
    """Approximate bbox area in degrees^2 to prefer tighter specific boundaries on overlap."""
    pts = []

    def _collect(obj):
        if not obj or not isinstance(obj, dict):
            return
        t = obj.get("type")
        if t == "Feature":
            _collect(obj.get("geometry"))
        elif t == "FeatureCollection":
            for f in obj.get("features", []):
                _collect(f)
        elif t == "Polygon":
            for ring in obj.get("coordinates", [])[:1]:
                pts.extend(ring)
        elif t == "MultiPolygon":
            for poly in obj.get("coordinates", []):
                if poly:
                    pts.extend(poly[0])

    _collect(geojson_obj)
    if not pts:
        return float("inf")
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return max(0.0, (max(xs) - min(xs)) * (max(ys) - min(ys)))


def _is_specialized_non_territorial_station(station):
    low = (station.name or "").lower()
    return any(k in low for k in ("traffic", "vanitha", "coastal", "cyber", "railway", "airport"))


def detect_police_station_by_boundary(lat, lng, district="", state=""):
    """
    Strictly match (lat, lng) against active PoliceStation jurisdiction boundary polygons.
    Never falls back to nearest-station distance.
    """
    try:
        lat_f = float(lat)
        lng_f = float(lng)
    except (TypeError, ValueError):
        return None

    qs = PoliceStation.objects.filter(
        is_active=True,
        jurisdiction_geojson__isnull=False,
    )
    if state:
        state_qs = qs.filter(state__iexact=normalize_state_name(state))
        if state_qs.exists():
            qs = state_qs
    if district:
        norm_d = normalize_district_name(district)
        dist_qs = qs.filter(Q(district__iexact=norm_d) | Q(revenue_district__iexact=norm_d))
        if dist_qs.exists():
            qs = dist_qs

    matches = [
        station
        for station in qs
        if point_in_geometry(lng_f, lat_f, station.jurisdiction_geojson)
    ]

    # Fallback scan across all active stations with boundaries in case district naming differed
    if not matches and (district or state):
        matches = [
            station
            for station in PoliceStation.objects.filter(is_active=True, jurisdiction_geojson__isnull=False)
            if point_in_geometry(lng_f, lat_f, station.jurisdiction_geojson)
        ]

    if not matches:
        return None
    if len(matches) == 1:
        return matches[0]
    matches.sort(key=lambda st: (_is_specialized_non_territorial_station(st), _geometry_bbox_area(st.jurisdiction_geojson), st.id))
    return matches[0]


def _normalize_village_key(name):
    cleaned = re.sub(r"\b(village|grama\s*panchayat|panchayat|municipality|corporation|taluk)\b", " ", str(name or "").lower())
    return re.sub(r"[^a-z0-9]+", "", cleaned)


def detect_police_station_by_village(lat=None, lng=None, district="", state="", address="", formatted_address=""):
    """
    Verified village-level jurisdiction fallback when boundary GeoJSON did not yield a station match.
    Matches against station.jurisdiction_villages only when unambiguous (never picks nearest distance).
    Returns (station_or_None, detected_village_name).
    """
    detected_village = ""
    candidate_keys = []

    if lat not in (None, "") and lng not in (None, ""):
        _, boundary_village = detect_village_from_boundaries(lat, lng, district=district)
        if boundary_village:
            detected_village = boundary_village
            candidate_keys.append(_normalize_village_key(boundary_village))

    for addr_blob in (formatted_address, address):
        if not addr_blob:
            continue
        for part in str(addr_blob).split(","):
            token = re.sub(r"\b\d{6}\b", "", part).strip()
            k = _normalize_village_key(token)
            if len(k) >= 4 and k not in ("kerala", "india", "kannur", "kannurdistrict"):
                candidate_keys.append(k)

    if not candidate_keys:
        return None, detected_village

    qs = PoliceStation.objects.filter(is_active=True)
    if state:
        s_qs = qs.filter(state__iexact=normalize_state_name(state))
        if s_qs.exists():
            qs = s_qs
    if district:
        norm_d = normalize_district_name(district)
        d_qs = qs.filter(Q(district__iexact=norm_d) | Q(revenue_district__iexact=norm_d))
        if d_qs.exists():
            qs = d_qs

    stations_with_villages = [st for st in qs if st.jurisdiction_villages]
    for key in candidate_keys:
        matched = []
        for st in stations_with_villages:
            vkeys = {_normalize_village_key(v) for v in st.jurisdiction_villages}
            if key in vkeys:
                matched.append(st)
        territorial = [st for st in matched if not _is_specialized_non_territorial_station(st)]
        pool = territorial if territorial else matched
        if len(pool) == 1:
            return pool[0], (detected_village or pool[0].jurisdiction_villages[0])

    return None, detected_village


def get_fallback_stations(district="", state=""):
    """
    Return active police stations filtered strictly by detected district
    (or state if district is unknown) for manual fallback selection.
    """
    qs = PoliceStation.objects.filter(is_active=True).order_by("district", "name")
    if district:
        norm_district = normalize_district_name(district)
        d_qs = qs.filter(Q(district__iexact=norm_district) | Q(revenue_district__iexact=norm_district))
        if state:
            norm_state = normalize_state_name(state)
            sd_qs = d_qs.filter(state__iexact=norm_state)
            if sd_qs.exists():
                d_qs = sd_qs
        return list(
            d_qs.order_by("name").values(
                "id", "name", "district", "police_district", "revenue_district", "state", "address", "jurisdiction_villages"
            )
        )
    if state:
        s_qs = qs.filter(state__iexact=normalize_state_name(state))
        return list(
            s_qs.values(
                "id", "name", "district", "police_district", "revenue_district", "state", "address", "jurisdiction_villages"
            )
        )
    return list(
        qs.values(
            "id", "name", "district", "police_district", "revenue_district", "state", "address", "jurisdiction_villages"
        )
    )


def detect_jurisdiction(address=None, latitude=None, longitude=None):
    """
    Detect coordinates, Indian state, district, and jurisdictional police station.
    """
    lat_val = None
    lng_val = None
    formatted_address = ""
    state = ""
    district = ""

    if latitude not in (None, "") and longitude not in (None, ""):
        try:
            lat_val = float(latitude)
            lng_val = float(longitude)
        except (TypeError, ValueError):
            lat_val = None
            lng_val = None

    if lat_val is not None and lng_val is not None:
        geo = reverse_geocode_coords(lat_val, lng_val)
        formatted_address = geo["formatted_address"]
        state = geo["state"]
        district = geo["district"]
    elif address and str(address).strip():
        fwd = forward_geocode_address(address)
        if fwd:
            lat_val = fwd["latitude"]
            lng_val = fwd["longitude"]
            formatted_address = fwd["formatted_address"]
            state = fwd["state"]
            district = fwd["district"]

    station = None
    detected_village = ""
    jurisdiction_source = "unavailable"

    if lat_val is not None and lng_val is not None:
        _, detected_village = detect_village_from_boundaries(lat_val, lng_val, district=district)
        station = detect_police_station_by_boundary(lat_val, lng_val, district=district, state=state)
        if station:
            jurisdiction_source = "boundary_polygon"
        else:
            station, fallback_village = detect_police_station_by_village(
                lat=lat_val,
                lng=lng_val,
                district=district,
                state=state,
                address=address or "",
                formatted_address=formatted_address,
            )
            if fallback_village and not detected_village:
                detected_village = fallback_village
            if station:
                jurisdiction_source = "verified_village"

        if station and not district:
            district = station.revenue_district or station.district
        if station and not state:
            state = station.state

    available_stations = get_fallback_stations(district=district, state=state)

    if station:
        jurisdiction_status = "matched"
        police_unit = f" - {station.police_district}" if station.police_district else ""
        village_note = f" ({detected_village} Village)" if detected_village else ""
        message = f"Jurisdiction detected: {station.name}{village_note}, {district or station.district}{police_unit}."
    elif district:
        jurisdiction_status = "boundary_unavailable"
        if available_stations:
            message = (
                f"Automatic police station jurisdiction detection is unavailable for {district} District. "
                f"Please select a police station from {district} District below, or submit for confirmation."
            )
        else:
            message = (
                f"Automatic police station jurisdiction detection is unavailable for {district} District. "
                "You may enter the police station manually or submit for confirmation."
            )
    else:
        jurisdiction_status = "location_not_detected"
        message = (
            "Automatic police station jurisdiction detection is unavailable for this location. "
            "Please select or enter the police station, or submit for confirmation."
        )

    return {
        "success": lat_val is not None and lng_val is not None,
        "latitude": round(lat_val, 7) if lat_val is not None else None,
        "longitude": round(lng_val, 7) if lng_val is not None else None,
        "formatted_address": formatted_address,
        "state": state,
        "district": district,
        "police_district": station.police_district if station else "",
        "revenue_district": (station.revenue_district or station.district) if station else district,
        "detected_village": detected_village,
        "jurisdiction_villages": list(station.jurisdiction_villages or []) if station else [],
        "jurisdiction_source": jurisdiction_source,
        "police_station": station.name if station else "",
        "police_station_id": station.id if station else None,
        "police_station_found": bool(station),
        "jurisdiction_status": jurisdiction_status,
        "available_stations": available_stations,
        "message": message,
    }
