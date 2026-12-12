<<<<<<< HEAD
from django.contrib.auth import authenticate, login, logout
from django.shortcuts import render, redirect, get_object_or_404
from django.http import HttpResponse, Http404, HttpResponseForbidden, JsonResponse
from .forms import (VehicleForm, StolenVehicleReportForm, RegistrationForm, EditProfileForm, OfficerProfileForm, OfficerChangePasswordForm)
from .models import (
    Vehicle,
    StolenVehicleReport,
    Notification,
    UserProfile,
    ContactMessage,
    ReportMessage,
    PoliceStation,
    ReportAssignmentHistory,
    VehicleUpdateHistory,
    InvestigationAuditHistory,
)
from .pdf_utils import generate_fir_pdf
from .jurisdiction import detect_jurisdiction, normalize_district_name
from .assignment import (
    ACTIVE_WORKLOAD_STATUSES,
    auto_assign_report,
    is_officer_authorized_for_report,
    manual_assign_or_reassign_report,
)
from django.contrib.auth.models import User, Group
from django.db import IntegrityError, transaction
from django.db.models import Q
import json
import os
import re
import secrets
import string
from io import BytesIO
from urllib.parse import urlencode
from urllib.request import urlopen
from django.core.mail import send_mail
from django.utils import timezone
from PIL import Image as PILImage

from django.contrib import messages
from django.contrib.auth import update_session_auth_hash

from django.conf import settings

def home_view(request):
    return render(request, "vehicles/home.html")

def login_view(request):
    if request.method == "POST":
        username = request.POST.get("username")
        password = request.POST.get("password")

        user = authenticate(request, username=username, password=password)

        if user is not None:
            login(request, user)

            if user.is_superuser:
                return redirect("admin_dashboard")

            if user.groups.filter(name="Officer").exists():
                return redirect("officer_dashboard")

            return redirect("user_dashboard")
        
        # If authentication fails, check if the account is deactivated
        from django.contrib.auth import get_user_model
        User = get_user_model()
        try:
            db_user = User.objects.get(username=username)
            if db_user.check_password(password) and not db_user.is_active:
                return render(request, "vehicles/login.html", {
                    "error": "Your account has been deactivated by the admin."
                })
        except User.DoesNotExist:
            pass

        return render(request, "vehicles/login.html", {
            "error": "Invalid username or password"
        })

    return render(request, "vehicles/login.html")

def register_view(request):

    if request.method == "POST":

        form = RegistrationForm(request.POST)

        if form.is_valid():

            full_name = form.cleaned_data["full_name"]

            # Split full name into first name and last name
            name_parts = full_name.strip().split()

            first_name = name_parts[0]

            if len(name_parts) > 1:
                last_name = " ".join(name_parts[1:])
            else:
                last_name = ""

            user = User.objects.create_user(
                username=form.cleaned_data["username"],
                password=form.cleaned_data["password"],
                first_name=first_name,
                last_name=last_name,
                email=form.cleaned_data["email"],
            )

            UserProfile.objects.create(
                user=user,
                phone_number=form.cleaned_data["phone_number"],
                address=(form.cleaned_data.get("address") or "").strip(),
            )

            login(request, user)

            return redirect("user_dashboard")

    else:

        form = RegistrationForm()

    return render(
        request,
        "vehicles/register.html",
        {
            "form": form
        },
    )

def logout_view(request):
    logout(request)
    return redirect("login")


def admin_dashboard(request):

    if not request.user.is_authenticated:
        return redirect("login")

    if not request.user.is_superuser:
        return redirect("login")

    total_users = User.objects.filter(
        is_superuser=False
    ).count()

    total_officers = User.objects.filter(
        groups__name="Officer"
    ).count()

    total_reports = StolenVehicleReport.objects.count()

    pending_reports = StolenVehicleReport.objects.filter(
        status="Pending"
    ).count()

    verified_reports = StolenVehicleReport.objects.filter(
        status="Verified"
    ).count()

    recovered_reports = StolenVehicleReport.objects.filter(
        status="Recovered"
    ).count()

    total_messages = ContactMessage.objects.count()

    unread_messages = ContactMessage.objects.filter(
        is_read=False
    ).count()

    recent_messages = ContactMessage.objects.order_by(
        "-created_at"
    )[:10]

    recent_reports = StolenVehicleReport.objects.select_related(
        "vehicle", "reported_by", "assigned_officer", "assigned_police_station"
    ).order_by("-created_at")[:10]

    unassigned_reports = StolenVehicleReport.objects.filter(
        assigned_officer__isnull=True
    ).select_related(
        "vehicle", "reported_by", "assigned_police_station"
    ).order_by("-created_at")

    unassigned_count = unassigned_reports.count()

    confirmed_fir_count = StolenVehicleReport.objects.filter(
        is_fir_confirmed=True
    ).count()

    recent_assignments = ReportAssignmentHistory.objects.select_related(
        "report", "report__vehicle", "assigned_officer", "previous_officer", "assigned_by", "police_station"
    ).order_by("-assigned_at")[:10]

    admin_notifications = Notification.objects.filter(
        user=request.user
    ).select_related("report").order_by("-created_at")[:10]

    unread_admin_notifications = Notification.objects.filter(
        user=request.user, is_read=False
    ).count()

    return render(
        request,
        "vehicles/admin_dashboard.html",
        {
            "total_users": total_users,
            "total_officers": total_officers,
            "total_reports": total_reports,
            "pending_reports": pending_reports,
            "verified_reports": verified_reports,
            "recovered_reports": recovered_reports,

            "total_messages": total_messages,
            "unread_messages": unread_messages,
            "recent_messages": recent_messages,
            "recent_reports": recent_reports,
            "unassigned_reports": unassigned_reports,
            "unassigned_count": unassigned_count,
            "confirmed_fir_count": confirmed_fir_count,
            "recent_assignments": recent_assignments,
            "admin_notifications": admin_notifications,
            "unread_admin_notifications": unread_admin_notifications,
        },
    )
def officer_dashboard(request):
    if not request.user.is_authenticated:
        return redirect("login")
    if not request.user.groups.filter(name="Officer").exists():
        return redirect("login")

    profile, _ = UserProfile.objects.get_or_create(user=request.user, defaults={"phone_number": ""})

    if profile.police_station_id:
        reports_qs = StolenVehicleReport.objects.filter(
            Q(assigned_police_station=profile.police_station)
            | Q(assigned_police_station__isnull=True, assigned_officer=request.user)
        )
        user_messages = ReportMessage.objects.filter(
            Q(report__assigned_police_station=profile.police_station)
            | Q(report__assigned_police_station__isnull=True, report__assigned_officer=request.user)
        ).select_related("report", "report__vehicle", "sender").order_by("-created_at")
    else:
        reports_qs = StolenVehicleReport.objects.filter(assigned_officer=request.user)
        user_messages = ReportMessage.objects.filter(
            report__assigned_officer=request.user
        ).select_related("report", "report__vehicle", "sender").order_by("-created_at")

    assigned_reports = reports_qs.select_related(
        "vehicle", "reported_by", "reported_by__profile", "assigned_police_station"
    ).order_by("-created_at")[:12]

    officer_notifications = Notification.objects.filter(
        user=request.user
    ).select_related("report").order_by("-created_at")[:10]

    unread_officer_notifications = Notification.objects.filter(
        user=request.user, is_read=False
    ).count()

    return render(
        request,
        "vehicles/officer_dashboard.html",
        {
            "user_messages": user_messages,
            "assigned_reports": assigned_reports,
            "officer_profile": profile,
            "officer_notifications": officer_notifications,
            "unread_officer_notifications": unread_officer_notifications,
        },
    )


def user_dashboard(request):
    if not request.user.is_authenticated:
        return redirect("login")

    notifications = Notification.objects.filter(
        user=request.user
    ).order_by("-created_at")

    unread_count = notifications.filter(
        is_read=False
    ).count()

    # User's vehicles
    vehicle_count = Vehicle.objects.filter(
        owner=request.user
    ).count()

    # User's reports
    user_reports = StolenVehicleReport.objects.filter(
        reported_by=request.user
    )

    total_reports = user_reports.count()

    # Active reports
    active_reports = user_reports.filter(
        status__in=[
            "Pending",
            "Under Verification",
            "Verified",
            "Recovery Requested",
        ]
    ).count()

    # Recovered reports
    recovered_reports = user_reports.filter(
        status="Recovered"
    ).count()

    # Recent reports
    recent_reports = user_reports.select_related(
        "vehicle"
    ).order_by("-created_at")[:5]

    return render(
        request,
        "vehicles/user_dashboard.html",
        {
            "notifications": notifications,
            "unread_count": unread_count,
            "vehicle_count": vehicle_count,
            "active_reports": active_reports,
            "recovered_reports": recovered_reports,
            "total_reports": total_reports,
            "recent_reports": recent_reports,
        },
    )

def get_place_name(latitude, longitude):
    if not latitude or not longitude:
        return ""

    api_key = settings.GOOGLE_GEOCODING_API_KEY

    if not api_key:
        print("ERROR: GOOGLE_GEOCODING_API_KEY is not set.")
        return ""

    url = (
        "https://geocode.googleapis.com/v4/geocode/location/"
        f"{latitude},{longitude}"
    )

    params = urlencode({
        "key": api_key,
        "languageCode": "en",
        "regionCode": "IN",
    })

    try:
        with urlopen(
            url + "?" + params,
            timeout=10
        ) as response:

            data = json.loads(
                response.read().decode("utf-8")
            )

        print("Google Geocoding response:", data)

        results = data.get("results", [])

        if results:
            # v4 returns the human-readable address
            # in formattedAddress.
            place_name = results[0].get(
                "formattedAddress",
                ""
            )

            if place_name:
                return place_name

        print("Google returned no address.")
        return ""

    except Exception as error:
        print(
            "Google Geocoding ERROR:",
            error
        )
        return ""

def lookup_vehicle_api(request):
    """
    Lookup vehicle particulars by registration number.
    Uses user's own saved vehicles or an authorised external API if configured via environment variables.
    Never scrapes restricted websites or bypasses auth/OTP/CAPTCHA.
    """
    if not request.user.is_authenticated:
        return JsonResponse({"error": "Authentication required."}, status=401)

    reg = (request.GET.get("registration_number") or "").upper().replace(" ", "").replace("-", "").strip()
    if not reg:
        return JsonResponse({"found": False, "message": "Please enter a registration number."})

    # 1. Check user's own registered vehicle first
    own_vehicle = Vehicle.objects.filter(registration_number=reg, owner=request.user).first()
    if own_vehicle:
        return JsonResponse({
            "found": True,
            "available": True,
            "source": "account",
            "vehicle": {
                "registration_number": own_vehicle.registration_number,
                "vehicle_type": own_vehicle.vehicle_type,
                "make": own_vehicle.make,
                "model": own_vehicle.model,
                "color": own_vehicle.color,
                "year": own_vehicle.year or "",
            },
            "message": "Populated vehicle details from your saved account record. Please review before submitting.",
        })

    # 2. Check authorised external vehicle lookup API if explicitly configured
    api_url = getattr(settings, "VEHICLE_LOOKUP_API_URL", "")
    api_key = getattr(settings, "VEHICLE_LOOKUP_API_KEY", "")
    if api_url and api_key:
        try:
            from urllib.request import Request as UrlRequest
            url = f"{api_url}?{urlencode({'registration_number': reg})}"
            req = UrlRequest(url, headers={"Authorization": f"Bearer {api_key}", "Accept": "application/json"})
            with urlopen(req, timeout=8) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            if data and (data.get("make") or data.get("model") or data.get("vehicle")):
                vdata = data.get("vehicle", data)
                return JsonResponse({
                    "found": True,
                    "available": True,
                    "source": "authorised_api",
                    "vehicle": {
                        "registration_number": reg,
                        "vehicle_type": vdata.get("vehicle_type", "Other"),
                        "make": vdata.get("make", ""),
                        "model": vdata.get("model", ""),
                        "color": vdata.get("color", ""),
                        "year": vdata.get("year", ""),
                    },
                    "message": "Vehicle details retrieved from authorised registry. Please review and confirm.",
                })
        except Exception:
            pass

    return JsonResponse({
        "found": False,
        "available": False,
        "message": "Authorised vehicle registry API is not configured or returned no record. Please enter the vehicle details you know manually.",
    })


def detect_jurisdiction_api(request):
    if not request.user.is_authenticated:
        return JsonResponse({"error": "Authentication required."}, status=401)

    lat = request.GET.get("lat")
    lng = request.GET.get("lng")
    address = request.GET.get("address", "")

    if request.method == "POST":
        if request.content_type and "application/json" in request.content_type:
            try:
                payload = json.loads(request.body.decode("utf-8"))
                lat = payload.get("lat", lat)
                lng = payload.get("lng", lng)
                address = payload.get("address", address)
            except Exception:
                pass
        else:
            lat = request.POST.get("lat", lat)
            lng = request.POST.get("lng", lng)
            address = request.POST.get("address", address)

    result = detect_jurisdiction(address=address, latitude=lat, longitude=lng)
    return JsonResponse(result)


def report_vehicle(request):
    if not request.user.is_authenticated:
        return render(
            request,
            "vehicles/login_required.html"
        )

    user_vehicles = Vehicle.objects.filter(
        owner=request.user
    ).order_by("registration_number")

    police_stations = PoliceStation.objects.filter(is_active=True).order_by("state", "district", "name")

    selected_vehicle = None
    selected_vehicle_id = request.GET.get("vehicle")

    if selected_vehicle_id:
        try:
            selected_vehicle = Vehicle.objects.get(
                id=selected_vehicle_id,
                owner=request.user
            )
        except Vehicle.DoesNotExist:
            selected_vehicle = None

    if request.method == "POST":

        report_form = StolenVehicleReportForm(
            request.POST,
            request.FILES
        )

        vehicle_form = VehicleForm(request.POST)

        mode = request.POST.get("vehicle_mode")
        vehicle = None

        # ---------------------------------
        # OPTION 1: EXISTING VEHICLE
        # ---------------------------------

        if mode == "existing":

            vehicle_id = request.POST.get("vehicle_id")

            try:
                vehicle = Vehicle.objects.get(
                    id=vehicle_id,
                    owner=request.user
                )
            except (
                Vehicle.DoesNotExist,
                ValueError,
                TypeError
            ):
                vehicle = None

            if vehicle is None:
                return render(
                    request,
                    "vehicles/report_vehicle.html",
                    {
                        "user_vehicles": user_vehicles,
                        "police_stations": police_stations,
                        "selected_vehicle": selected_vehicle,
                        "report_form": report_form,
                        "vehicle_form": VehicleForm(),
                        "error": "Please select a valid vehicle."
                    }
                )

        # ---------------------------------
        # OPTION 2: NEW VEHICLE MANUALLY
        # ---------------------------------

        elif mode == "manual":

            vehicle_form = VehicleForm(request.POST)

            if vehicle_form.is_valid():

                vehicle = vehicle_form.save(
                    commit=False
                )

                vehicle.owner = request.user
                vehicle.save()

            else:

                return render(
                    request,
                    "vehicles/report_vehicle.html",
                    {
                        "user_vehicles": user_vehicles,
                        "police_stations": police_stations,
                        "selected_vehicle": selected_vehicle,
                        "report_form": report_form,
                        "vehicle_form": vehicle_form,
                        "error": None
                    }
                )

        # ---------------------------------
        # INVALID VEHICLE MODE
        # ---------------------------------

        else:

            return render(
                request,
                "vehicles/report_vehicle.html",
                {
                    "user_vehicles": user_vehicles,
                    "police_stations": police_stations,
                    "selected_vehicle": selected_vehicle,
                    "report_form": report_form,
                    "vehicle_form": VehicleForm(),
                    "error": "Please select how you want to report the vehicle."
                }
            )

        # ---------------------------------
        # VALIDATE REPORT & DETECT JURISDICTION
        # ---------------------------------

        if report_form.is_valid() and vehicle:

            report = report_form.save(
                commit=False
            )

            report.vehicle = vehicle
            report.reported_by = request.user
            # Never allow users to choose an assigned officer
            report.assigned_officer = None
            user_profile = UserProfile.objects.filter(user=request.user).first()
            if not (report.complainant_address or "").strip() and "complainant_address" not in request.POST:
                if user_profile and user_profile.address:
                    report.complainant_address = user_profile.address.strip()

            latitude = request.POST.get("latitude", "").strip()
            longitude = request.POST.get("longitude", "").strip()

            jurisdiction_info = detect_jurisdiction(
                address=report.theft_location,
                latitude=latitude or None,
                longitude=longitude or None,
            )

            if latitude and longitude:
                report.latitude = latitude
                report.longitude = longitude
            elif jurisdiction_info.get("latitude") is not None and jurisdiction_info.get("longitude") is not None:
                report.latitude = jurisdiction_info["latitude"]
                report.longitude = jurisdiction_info["longitude"]

            if latitude and longitude and jurisdiction_info.get("formatted_address") and not report.theft_location:
                report.theft_location = jurisdiction_info["formatted_address"].upper()

            report.detected_state = jurisdiction_info.get("state", "")
            report.detected_district = jurisdiction_info.get("district", "")
            report.detected_police_station = jurisdiction_info.get("police_station", "")

            posted_district = normalize_district_name(request.POST.get("district", ""))
            posted_station_id = request.POST.get("police_station_id", "").strip()
            posted_station_name = request.POST.get("police_station", "").strip()

            # Priority: official boundary detection -> manual fallback selection -> posted text
            matched_station = None
            if jurisdiction_info.get("police_station_found") and jurisdiction_info.get("police_station_id"):
                matched_station = PoliceStation.objects.filter(
                    id=jurisdiction_info["police_station_id"],
                    is_active=True,
                ).first()
            elif posted_station_id:
                try:
                    matched_station = PoliceStation.objects.filter(
                        id=int(posted_station_id),
                        is_active=True,
                    ).first()
                except (TypeError, ValueError):
                    matched_station = None
            elif posted_station_name:
                qs = PoliceStation.objects.filter(is_active=True, name__iexact=posted_station_name)
                if posted_district:
                    d_qs = qs.filter(Q(district__iexact=posted_district) | Q(revenue_district__iexact=posted_district))
                    if d_qs.exists():
                        qs = d_qs
                matched_station = qs.first()

            report.district = report.detected_district or posted_district or (matched_station.district if matched_station else "")
            if matched_station:
                report.assigned_police_station = matched_station
                report.police_station = matched_station.name
                report.police_station_pending_confirmation = not bool(jurisdiction_info.get("police_station_found"))
            else:
                report.police_station = report.detected_police_station or posted_station_name
                report.police_station_pending_confirmation = True

            report.save()

            # Automatically assign to appropriate officer at the responsible police station
            auto_assign_report(report.id)

            return redirect("my_reports")

        # ---------------------------------
        # REPORT FORM INVALID
        # ---------------------------------

        return render(
            request,
            "vehicles/report_vehicle.html",
            {
                "user_vehicles": user_vehicles,
                "police_stations": police_stations,
                "selected_vehicle": selected_vehicle,
                "report_form": report_form,
                "vehicle_form": vehicle_form,
                "error": "Please correct the errors in the report form."
            }
        )

    # ---------------------------------
    # GET REQUEST
    # ---------------------------------

    user_profile = UserProfile.objects.filter(user=request.user).first()
    initial_report = {}
    if user_profile and user_profile.phone_number:
        initial_report["complainant_mobile"] = user_profile.phone_number
    if user_profile and user_profile.address:
        initial_report["complainant_address"] = user_profile.address
    report_form = StolenVehicleReportForm(initial=initial_report)
    vehicle_form = VehicleForm()

    return render(
        request,
        "vehicles/report_vehicle.html",
        {
            "user_vehicles": user_vehicles,
            "police_stations": police_stations,
            "selected_vehicle": selected_vehicle,
            "report_form": report_form,
            "vehicle_form": vehicle_form,
        }
    )

def my_reports(request):
    if not request.user.is_authenticated:
        return redirect("login")

    reports = StolenVehicleReport.objects.filter(
        reported_by=request.user
    ).select_related("vehicle").order_by("-created_at")

    return render(
        request,
        "vehicles/my_reports.html",
        {"reports": reports},
    )

def officer_reports(request):
    if not request.user.is_authenticated:
        return redirect("login")

    if not request.user.groups.filter(name="Officer").exists():
        return redirect("login")

    profile, _ = UserProfile.objects.get_or_create(user=request.user, defaults={"phone_number": ""})

    if profile.police_station_id:
        reports_qs = StolenVehicleReport.objects.filter(
            Q(assigned_police_station=profile.police_station)
            | Q(assigned_police_station__isnull=True, assigned_officer=request.user)
        )
    else:
        reports_qs = StolenVehicleReport.objects.filter(assigned_officer=request.user)

    reports = reports_qs.select_related(
        "vehicle",
        "reported_by",
        "reported_by__profile",
        "assigned_officer",
        "assigned_police_station",
    ).order_by("-created_at")

    return render(
        request,
        "vehicles/officer_reports.html",
        {"reports": reports, "officer_profile": profile},
    )
def _process_report_verification_and_fir(request, report, is_officer_actor=True):
    """
    Safely process status verification, atomic verification reference allocation,
    official police FIR number confirmation, and investigation notes.
    Returns (success: bool, message: str).
    """
    valid_statuses = {choice[0] for choice in StolenVehicleReport.STATUS_CHOICES}
    new_status = request.POST.get("status", report.status).strip()
    if new_status not in valid_statuses:
        return False, "Invalid report status selected."

    new_remarks = request.POST.get("officer_remarks", report.officer_remarks or "").strip()
    has_notes_in_post = "additional_fir_notes" in request.POST
    additional_fir_notes = (
        request.POST.get("additional_fir_notes", "").strip()
        if has_notes_in_post
        else (report.additional_fir_notes or "")
    )
    fir_number_input = request.POST.get("fir_number", "").strip().upper()
    confirm_fir = request.POST.get("confirm_fir") == "on"

    district = request.POST.get("district", report.district or "").strip()
    police_station = request.POST.get("police_station", report.police_station or "").strip()
    acts_and_sections = request.POST.get("acts_and_sections", report.acts_and_sections or "").strip()
    occurrence_time = request.POST.get("occurrence_time", report.occurrence_time or "").strip()
    complainant_guardian_name = request.POST.get("complainant_guardian_name", report.complainant_guardian_name or "").strip()
    complainant_address = request.POST.get("complainant_address", report.complainant_address or "").strip()
    accused_details = request.POST.get("accused_details", report.accused_details or "").strip()

    try:
        with transaction.atomic():
            locked = StolenVehicleReport.objects.select_for_update().get(pk=report.pk)
            old_status = locked.status
            old_remarks = locked.officer_remarks or ""
            old_notes = locked.additional_fir_notes or ""
            was_fir_confirmed = locked.is_fir_confirmed

            if is_officer_actor and locked.assigned_officer is None:
                locked.assigned_officer = request.user

            locked.officer_remarks = new_remarks
            if has_notes_in_post:
                locked.additional_fir_notes = additional_fir_notes
            locked.district = normalize_district_name(district) if district else ""
            locked.police_station = police_station
            if police_station:
                ps_qs = PoliceStation.objects.filter(is_active=True, name__iexact=police_station)
                if locked.district:
                    d_qs = ps_qs.filter(district__iexact=locked.district)
                    if d_qs.exists():
                        ps_qs = d_qs
                matched_ps = ps_qs.first()
                if matched_ps:
                    locked.assigned_police_station = matched_ps
                locked.police_station_pending_confirmation = False
            if acts_and_sections:
                locked.acts_and_sections = acts_and_sections
            locked.occurrence_time = occurrence_time
            locked.complainant_guardian_name = complainant_guardian_name
            locked.complainant_address = complainant_address
            if accused_details:
                locked.accused_details = accused_details

            # Handle Official Police FIR Number (immutable once confirmed)
            if locked.is_fir_confirmed and locked.fir_number:
                if fir_number_input and fir_number_input != locked.fir_number:
                    return False, "Official FIR number has already been registered and cannot be changed."
                if new_status in ("Pending", "Under Verification", "Rejected"):
                    return False, "Cannot revert status to Pending/Under Verification/Rejected after official FIR registration."
            else:
                if confirm_fir and not fir_number_input:
                    return False, "Please enter the officially registered Police FIR Number before confirming FIR registration."
                if fir_number_input and not confirm_fir:
                    return False, "Please check 'Confirm Official Police FIR Registration' to register the official FIR number."
                if confirm_fir and fir_number_input:
                    if new_status == "Rejected":
                        return False, "Cannot confirm an official FIR for a Rejected report."
                    if new_status in ("Pending", "Under Verification"):
                        new_status = "Verified"
                    if StolenVehicleReport.objects.filter(fir_number=fir_number_input).exclude(pk=locked.pk).exists():
                        return False, f"FIR Number '{fir_number_input}' is already registered to another report."
                    locked.fir_number = fir_number_input
                    locked.is_fir_confirmed = True
                    locked.fir_registered_at = timezone.now()

            locked.status = new_status

            # Automatically allocate unique Verification Reference Number upon verification
            if locked.status in ("Verified", "Recovery Requested", "Recovered") and not locked.verification_reference_number:
                year = timezone.localtime(timezone.now()).year
                locked.verification_reference_number = f"VER-{year}-{locked.pk:05d}"

            locked.save()

            if has_notes_in_post and additional_fir_notes != old_notes:
                InvestigationAuditHistory.objects.create(
                    report=locked,
                    updated_by=request.user,
                    investigating_officer_name=locked.investigating_officer_name,
                    investigating_officer_designation=locked.investigating_officer_designation,
                    investigating_officer_badge=locked.investigating_officer_badge,
                    action_taken=locked.action_taken,
                    investigation_notes=locked.additional_fir_notes,
                    previous_investigation_notes=old_notes,
                )

            # Notify report owner on verification, official FIR confirmation, or status/remarks updates
            if not was_fir_confirmed and locked.is_fir_confirmed:
                Notification.objects.create(
                    user=locked.reported_by,
                    report=locked,
                    message=(
                        f"Your vehicle report {locked.vehicle.registration_number} "
                        f"(Ref: {locked.report_reference_number}) has been verified and "
                        f"Official FIR {locked.fir_number} is now registered. "
                        f"You can now download your FIR PDF."
                    ),
                )
            elif old_status != locked.status or new_remarks != old_remarks:
                msg = (
                    f"Your vehicle report {locked.vehicle.registration_number} "
                    f"(Ref: {locked.report_reference_number}) has been updated by Police Station. "
                    f"New Status: {locked.status}."
                )
                if locked.status == "Verified" and locked.verification_reference_number and not locked.is_fir_confirmed:
                    msg += f" Verification Ref: {locked.verification_reference_number} (Awaiting official police FIR registration)."
                if new_remarks:
                    msg += f" Police Station Remarks: {new_remarks}"
                Notification.objects.create(
                    user=locked.reported_by,
                    report=locked,
                    message=msg,
                )
    except IntegrityError:
        return False, "Duplicate FIR number detected. Please enter a unique Official FIR Number."

    return True, "Report and FIR details updated successfully."


def user_report_detail(request, report_id):
    if not request.user.is_authenticated:
        return redirect("login")

    report = get_object_or_404(
        StolenVehicleReport.objects.select_related(
            "vehicle", "reported_by", "assigned_officer"
        ),
        id=report_id,
        reported_by=request.user,
    )

    return render(
        request,
        "vehicles/user_report_detail.html",
        {"report": report},
    )


def download_fir_pdf(request, report_id):
    if not request.user.is_authenticated:
        return redirect("login")

    report = get_object_or_404(
        StolenVehicleReport.objects.select_related(
            "vehicle", "reported_by", "reported_by__profile", "assigned_officer"
        ),
        id=report_id,
    )

    is_officer_or_admin = (
        request.user.is_superuser
        or request.user.is_staff
        or request.user.groups.filter(name="Officer").exists()
    )

    if not is_officer_or_admin and report.reported_by_id != request.user.id:
        return HttpResponseForbidden("You do not have permission to access this FIR document.")

    if not is_officer_or_admin and not report.is_official_fir_available:
        return HttpResponseForbidden(
            "Your FIR is not yet available. It will be accessible after official registration and verification."
        )

    pdf_bytes = generate_fir_pdf(report, is_official_copy=report.is_official_fir_available)
    reg_clean = "".join(c for c in report.vehicle.registration_number if c.isalnum() or c in ("-", "_"))
    fir_clean = "".join(
        c for c in (report.fir_number or report.report_reference_number or str(report.id))
        if c.isalnum() or c in ("-", "_")
    )
    filename = f"FIR_{fir_clean}_{reg_clean}.pdf"

    response = HttpResponse(pdf_bytes, content_type="application/pdf")
    disposition = "inline" if request.GET.get("inline") == "1" else "attachment"
    response["Content-Disposition"] = f'{disposition}; filename="{filename}"'
    return response


def _process_vehicle_verification_update(request, report):
    """Allow authorised officers/admins to update missing/verified vehicle particulars and log audit history."""
    vehicle = report.vehicle
    new_make = request.POST.get("vehicle_make", vehicle.make or "").strip().upper()
    new_model = request.POST.get("vehicle_model", vehicle.model or "").strip().upper()
    new_type = request.POST.get("vehicle_type", vehicle.vehicle_type or "Other").strip() or "Other"
    new_color = request.POST.get("vehicle_color", vehicle.color or "").strip().upper()
    year_raw = request.POST.get("vehicle_year", "").strip()
    chassis_raw = request.POST.get("vehicle_chassis_number", "").strip().replace(" ", "").upper()
    engine_raw = request.POST.get("vehicle_engine_number", "").strip().replace(" ", "").upper()
    audit_note = request.POST.get("vehicle_audit_note", "").strip()

    if not new_color:
        return False, "Vehicle colour cannot be empty."

    new_year = None
    if year_raw:
        try:
            new_year = int(year_raw)
            if new_year < 1900 or new_year > 2100:
                return False, "Enter a valid year of manufacture."
        except ValueError:
            return False, "Year of manufacture must be a valid number."

    if chassis_raw:
        if not chassis_raw.isalnum() or len(chassis_raw) != 16:
            return False, "Chassis number must be exactly 16 alphanumeric characters."
        if Vehicle.objects.filter(chassis_number=chassis_raw).exclude(pk=vehicle.pk).exists():
            return False, "Another vehicle is already registered with this chassis number."
        new_chassis = chassis_raw
    else:
        new_chassis = vehicle.chassis_number

    if engine_raw:
        if not engine_raw.isalnum() or len(engine_raw) != 16:
            return False, "Engine number must be exactly 16 alphanumeric characters."
        if Vehicle.objects.filter(engine_number=engine_raw).exclude(pk=vehicle.pk).exists():
            return False, "Another vehicle is already registered with this engine number."
        new_engine = engine_raw
    else:
        new_engine = vehicle.engine_number

    changes = []
    field_map = [
        ("vehicle_type", vehicle.vehicle_type or "", new_type),
        ("make", vehicle.make or "", new_make),
        ("model", vehicle.model or "", new_model),
        ("color", vehicle.color or "", new_color),
        ("year", str(vehicle.year) if vehicle.year else "", str(new_year) if new_year else ""),
        ("chassis_number", vehicle.chassis_number or "", new_chassis or ""),
        ("engine_number", vehicle.engine_number or "", new_engine or ""),
    ]

    with transaction.atomic():
        locked_vehicle = Vehicle.objects.select_for_update().get(pk=vehicle.pk)
        for fname, old_val, new_val in field_map:
            if old_val != new_val:
                changes.append((fname, old_val, new_val))
        if not changes:
            return True, "No vehicle details were changed."

        locked_vehicle.vehicle_type = new_type
        locked_vehicle.make = new_make
        locked_vehicle.model = new_model
        locked_vehicle.color = new_color
        locked_vehicle.year = new_year
        locked_vehicle.chassis_number = new_chassis
        locked_vehicle.engine_number = new_engine
        locked_vehicle.save()

        for fname, old_val, new_val in changes:
            VehicleUpdateHistory.objects.create(
                vehicle=locked_vehicle,
                report=report,
                updated_by=request.user,
                field_name=fname,
                old_value=old_val,
                new_value=new_val,
                notes=audit_note or "Updated during official verification",
            )

    return True, f"Updated {len(changes)} vehicle detail field(s) and recorded audit history."


def _process_investigation_assignment_update(request, report):
    """
    Update per-report Investigating Officer details, Action Taken, and Investigation Notes,
    recording an immutable audit trail in InvestigationAuditHistory.
    """
    io_name = request.POST.get("investigating_officer_name", "").strip()
    io_desig = request.POST.get("investigating_officer_designation", "").strip()
    io_badge = request.POST.get("investigating_officer_badge", "").strip()
    action_taken = request.POST.get("action_taken", "").strip()
    investigation_notes = request.POST.get("additional_fir_notes", "").strip()

    if not io_name or not io_desig:
        return False, "Investigating Officer Name and Rank / Designation are required."

    with transaction.atomic():
        locked = StolenVehicleReport.objects.select_for_update().get(pk=report.pk)
        previous_notes = locked.additional_fir_notes or ""

        changed = (
            locked.investigating_officer_name != io_name
            or locked.investigating_officer_designation != io_desig
            or locked.investigating_officer_badge != io_badge
            or locked.action_taken != action_taken
            or previous_notes != investigation_notes
        )

        locked.investigating_officer_name = io_name
        locked.investigating_officer_designation = io_desig
        locked.investigating_officer_badge = io_badge
        locked.action_taken = action_taken
        locked.additional_fir_notes = investigation_notes
        locked.save(
            update_fields=[
                "investigating_officer_name",
                "investigating_officer_designation",
                "investigating_officer_badge",
                "action_taken",
                "additional_fir_notes",
                "updated_at",
            ]
        )

        if changed:
            InvestigationAuditHistory.objects.create(
                report=locked,
                updated_by=request.user,
                investigating_officer_name=io_name,
                investigating_officer_designation=io_desig,
                investigating_officer_badge=io_badge,
                action_taken=action_taken,
                investigation_notes=investigation_notes,
                previous_investigation_notes=previous_notes,
            )

    return True, f"Case investigation assigned to {io_name} ({io_desig}) and audit history recorded."


def officer_report_detail(request, report_id):
    if not request.user.is_authenticated:
        return redirect("login")

    if not request.user.groups.filter(name="Officer").exists():
        return redirect("login")

    report = get_object_or_404(
        StolenVehicleReport.objects.select_related(
            "vehicle", "reported_by", "reported_by__profile", "assigned_officer", "assigned_police_station"
        ),
        id=report_id,
    )

    if not is_officer_authorized_for_report(request.user, report):
        return HttpResponseForbidden("You are not authorized to access a report allocated to another Police Station.")

    if request.method == "POST":
        action = request.POST.get("action", "update_fir")
        if action == "update_vehicle":
            ok, msg = _process_vehicle_verification_update(request, report)
        elif action == "update_investigation":
            ok, msg = _process_investigation_assignment_update(request, report)
        else:
            ok, msg = _process_report_verification_and_fir(request, report, is_officer_actor=True)
        if ok:
            messages.success(request, msg)
        else:
            messages.error(request, msg)

        return redirect(
            "officer_report_detail",
            report_id=report.id
        )

    assignment_history = report.assignment_history.select_related(
        "assigned_officer", "previous_officer", "assigned_by", "police_station"
    ).order_by("-assigned_at")
    vehicle_history = report.vehicle_update_history.select_related("updated_by").order_by("-updated_at")
    investigation_history = report.investigation_history.select_related("updated_by").order_by("-updated_at")

    return render(
        request,
        "vehicles/officer_report_detail.html",
        {
            "report": report,
            "assignment_history": assignment_history,
            "vehicle_history": vehicle_history,
            "investigation_history": investigation_history,
        },
    )

def officer_report_pdf(request, report_id):
    if not request.user.is_authenticated:
        return redirect("login")

    if not (request.user.groups.filter(name="Officer").exists() or request.user.is_staff or request.user.is_superuser):
        return redirect("login")

    report = get_object_or_404(
        StolenVehicleReport.objects.select_related(
            "vehicle", "reported_by", "reported_by__profile", "assigned_officer", "assigned_police_station"
        ),
        id=report_id
    )

    if not is_officer_authorized_for_report(request.user, report):
        return HttpResponseForbidden("You are not authorized to download an FIR PDF for a report belonging to another Police Station.")

    pdf_bytes = generate_fir_pdf(report, is_official_copy=report.is_official_fir_available)
    reg_clean = "".join(c for c in report.vehicle.registration_number if c.isalnum() or c in ("-", "_"))
    fir_clean = "".join(
        c for c in (report.fir_number or report.report_reference_number or str(report.id))
        if c.isalnum() or c in ("-", "_")
    )
    filename = f"FIR_{fir_clean}_{reg_clean}.pdf"
    response = HttpResponse(pdf_bytes, content_type="application/pdf")
    disposition = "attachment" if request.GET.get("download") == "1" else "inline"
    response["Content-Disposition"] = f'{disposition}; filename="{filename}"'
    return response


def request_recovery(request, report_id):
    if not request.user.is_authenticated:
        return redirect("login")

    report = StolenVehicleReport.objects.get(
        id=report_id,
        reported_by=request.user
    )

    if report.status == "Verified":
        report.status = "Recovery Requested"
        report.save()

    return redirect("my_reports")

def confirm_recovery(request, report_id):
    if not request.user.is_authenticated:
        return redirect("login")

    if not request.user.groups.filter(name="Officer").exists():
        return redirect("login")

    report = get_object_or_404(StolenVehicleReport, id=report_id)
    if not is_officer_authorized_for_report(request.user, report):
        return HttpResponseForbidden("You are not authorized to confirm recovery for a report not assigned to you.")

    if report.status == "Recovery Requested":
        report.status = "Recovered"
        if report.assigned_officer is None:
            report.assigned_officer = request.user
        report.save()

    return redirect("officer_reports")

def search_vehicle(request):
    result = None
    report_status = None
    registration_number = ""

    if request.method == "POST":
        registration_number = request.POST.get(
            "registration_number", ""
        ).upper().replace(" ", "").replace("-", "")

        reports = StolenVehicleReport.objects.filter(
            vehicle__registration_number=registration_number
        ).select_related("vehicle").order_by("-created_at")

        if reports.exists():
            report = reports.first()
            report_status = report.status

            if report.status in [
                "Pending",
                "Under Verification",
                "Verified",
                "Recovery Requested",
            ]:
                result = "stolen"

            elif report.status == "Recovered":
                result = "recovered"

            elif report.status == "Rejected":
                result = "rejected"

        else:
            result = "not_found"

    return render(
        request,
        "vehicles/search_vehicle.html",
        {
            "result": result,
            "report_status": report_status,
            "registration_number": registration_number,
        },
    )

def admin_reports(request):
    if not request.user.is_authenticated:
        return redirect("login")

    if not request.user.is_superuser:
        return redirect("login")

    assignment_filter = request.GET.get("assignment", "").strip()
    reports = StolenVehicleReport.objects.select_related(
        "vehicle",
        "reported_by",
        "assigned_officer",
        "assigned_police_station",
    ).order_by("-created_at")

    if assignment_filter == "unassigned":
        reports = reports.filter(assigned_officer__isnull=True)

    return render(
        request,
        "vehicles/admin_reports.html",
        {"reports": reports, "assignment_filter": assignment_filter},
    )

def admin_report_detail(request, report_id):
    if not request.user.is_authenticated:
        return redirect("login")

    if not request.user.is_superuser:
        return redirect("login")

    report = get_object_or_404(
        StolenVehicleReport.objects.select_related(
            "vehicle",
            "reported_by",
            "assigned_officer",
            "assigned_police_station",
        ),
        id=report_id,
    )

    officers = User.objects.filter(
        groups__name="Officer",
        is_active=True,
    ).select_related("profile", "profile__police_station").order_by("username")

    police_stations = PoliceStation.objects.filter(is_active=True).order_by("state", "district", "name")

    if request.method == "POST":
        action = request.POST.get("action", "assign_officer")

        if action == "update_fir":
            ok, msg = _process_report_verification_and_fir(request, report, is_officer_actor=False)
            if ok:
                messages.success(request, msg)
            else:
                messages.error(request, msg)
        elif action == "update_vehicle":
            ok, msg = _process_vehicle_verification_update(request, report)
            if ok:
                messages.success(request, msg)
            else:
                messages.error(request, msg)
        elif action == "update_investigation":
            ok, msg = _process_investigation_assignment_update(request, report)
            if ok:
                messages.success(request, msg)
            else:
                messages.error(request, msg)
        else:
            officer_id = request.POST.get("assigned_officer")
            reason = request.POST.get("reassignment_reason", "").strip()
            station_id = request.POST.get("assigned_police_station", "").strip()
            station_obj = None
            if station_id:
                try:
                    station_obj = PoliceStation.objects.filter(id=int(station_id), is_active=True).first()
                except (TypeError, ValueError):
                    station_obj = None
            if officer_id:
                officer = get_object_or_404(
                    User,
                    id=officer_id,
                    groups__name="Officer"
                )
                ok, msg = manual_assign_or_reassign_report(
                    report.id,
                    officer,
                    request.user,
                    reason=reason,
                    police_station=station_obj,
                )
                if ok:
                    messages.success(request, msg)
                else:
                    messages.error(request, msg)

        return redirect(
            "admin_report_detail",
            report_id=report.id
        )

    assignment_history = report.assignment_history.select_related(
        "assigned_officer", "previous_officer", "assigned_by", "police_station"
    ).order_by("-assigned_at")
    vehicle_history = report.vehicle_update_history.select_related("updated_by").order_by("-updated_at")
    investigation_history = report.investigation_history.select_related("updated_by").order_by("-updated_at")

    return render(
        request,
        "vehicles/admin_report_detail.html",
        {
            "report": report,
            "officers": officers,
            "police_stations": police_stations,
            "assignment_history": assignment_history,
            "vehicle_history": vehicle_history,
            "investigation_history": investigation_history,
        },
    )


def _generate_station_officer_username(station):
    """Generate a unique username derived from the police station name."""
    raw = re.sub(
        r"\b(police\s+station|police\s+outpost|station|ps)\b",
        " ",
        (station.name or "").lower(),
    )
    slug = re.sub(r"[^a-z0-9]+", "_", raw).strip("_") or f"station_{station.id}"
    base = f"ps_{slug}"[:24].strip("_")
    candidate = base
    if not User.objects.filter(username__iexact=candidate).exists():
        return candidate
    dist_slug = re.sub(r"[^a-z0-9]+", "", (station.district or "").lower())[:4]
    if dist_slug:
        alt = f"{base[:19]}_{dist_slug}"
        if not User.objects.filter(username__iexact=alt).exists():
            return alt
    counter = 2
    while True:
        cand = f"{base[:20]}_{counter}"
        if not User.objects.filter(username__iexact=cand).exists():
            return cand
        counter += 1


def _generate_secure_password(length=12):
    """Generate a strong random initial password using cryptographic randomness."""
    upper = "ABCDEFGHJKLMNPQRSTUVWXYZ"
    lower = "abcdefghijkmnopqrstuvwxyz"
    digits = "23456789"
    symbols = "@#%!*$"
    all_chars = upper + lower + digits + symbols
    rng = secrets.SystemRandom()
    chars = (
        [rng.choice(upper) for _ in range(2)]
        + [rng.choice(lower) for _ in range(2)]
        + [rng.choice(digits) for _ in range(2)]
        + [rng.choice(symbols) for _ in range(2)]
        + [rng.choice(all_chars) for _ in range(max(4, length - 8))]
    )
    rng.shuffle(chars)
    return "".join(chars)


def _station_designated_profile(station, exclude_user_id=None):
    qs = UserProfile.objects.filter(
        police_station=station,
        user__groups__name="Officer",
    ).select_related("user")
    if exclude_user_id:
        qs = qs.exclude(user_id=exclude_user_id)
    return qs.order_by("user_id").first()


def add_officer(request):
    if not request.user.is_authenticated:
        return redirect("login")

    if not request.user.is_superuser:
        return redirect("login")

    police_stations = PoliceStation.objects.filter(is_active=True).order_by("state", "district", "name")
    assigned_station_ids = set(
        UserProfile.objects.filter(
            police_station__isnull=False,
            user__groups__name="Officer",
        ).values_list("police_station_id", flat=True)
    )

    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        password = request.POST.get("password", "")
        first_name = request.POST.get("first_name", "").strip()
        last_name = request.POST.get("last_name", "").strip()
        email = request.POST.get("email", "").strip()
        station_id = request.POST.get("police_station", "").strip()
        phone_number = request.POST.get("phone_number", "").strip()
        is_supervisor = request.POST.get("is_supervisor") == "on"

        if not username or not password:
            return render(
                request,
                "vehicles/add_officer.html",
                {
                    "error": "Username and password are required.",
                    "police_stations": police_stations,
                    "assigned_station_ids": assigned_station_ids,
                },
            )
        if len(password) < 8:
            return render(
                request,
                "vehicles/add_officer.html",
                {
                    "error": "Password must be at least 8 characters long.",
                    "police_stations": police_stations,
                    "assigned_station_ids": assigned_station_ids,
                },
            )
        if User.objects.filter(username__iexact=username).exists():
            return render(
                request,
                "vehicles/add_officer.html",
                {
                    "error": "Username already exists.",
                    "police_stations": police_stations,
                    "assigned_station_ids": assigned_station_ids,
                },
            )

        station_obj = None
        if station_id:
            try:
                station_obj = PoliceStation.objects.filter(id=int(station_id), is_active=True).first()
            except (TypeError, ValueError):
                station_obj = None
            if station_obj and _station_designated_profile(station_obj):
                return render(
                    request,
                    "vehicles/add_officer.html",
                    {
                        "error": f"{station_obj.name} already has a designated Police Station account. Duplicate accounts for the same police station are not allowed.",
                        "police_stations": police_stations,
                        "assigned_station_ids": assigned_station_ids,
                    },
                )

        with transaction.atomic():
            if station_obj:
                locked_station = PoliceStation.objects.select_for_update().get(pk=station_obj.pk)
                if _station_designated_profile(locked_station):
                    return render(
                        request,
                        "vehicles/add_officer.html",
                        {
                            "error": f"{locked_station.name} already has a designated Police Station account.",
                            "police_stations": police_stations,
                            "assigned_station_ids": assigned_station_ids,
                        },
                    )
            officer = User.objects.create_user(
                username=username,
                password=password,
                first_name=first_name,
                last_name=last_name,
                email=email,
            )
            officer.is_staff = False
            officer.is_superuser = False
            officer.save()

            officer_group, _ = Group.objects.get_or_create(name="Officer")
            officer.groups.add(officer_group)

            UserProfile.objects.update_or_create(
                user=officer,
                defaults={
                    "phone_number": phone_number[:15],
                    "police_station": station_obj,
                    "is_available_for_assignment": True,
                    "is_supervisor": is_supervisor,
                },
            )

        messages.success(request, f"Police Station account '{officer.username}' created successfully.")
        return redirect("manage_officers")

    return render(
        request,
        "vehicles/add_officer.html",
        {
            "police_stations": police_stations,
            "assigned_station_ids": assigned_station_ids,
        },
    )


def admin_create_station_officer(request, station_id):
    if not request.user.is_authenticated:
        return redirect("login")
    if not request.user.is_superuser:
        return redirect("login")

    station = get_object_or_404(PoliceStation, id=station_id, is_active=True)
    existing_profile = _station_designated_profile(station)
    if existing_profile:
        messages.error(
            request,
            f"Police Station '{station.name}' already has a designated Police Station account ({existing_profile.user.username}). Duplicate accounts are prevented.",
        )
        return redirect("admin_police_stations")

    unassigned_officers = User.objects.filter(
        groups__name="Officer"
    ).filter(
        profile__police_station__isnull=True
    ).select_related("profile").distinct().order_by("username")

    suggested_username = _generate_station_officer_username(station)
    suggested_password = _generate_secure_password()

    if request.method == "POST":
        link_mode = request.POST.get("account_mode", "create").strip()

        if link_mode == "existing":
            existing_officer_id = request.POST.get("existing_officer_id", "").strip()
            if not existing_officer_id:
                messages.error(request, "Please select an existing login account to associate with this Police Station.")
                return redirect("admin_create_station_officer", station_id=station.id)
            officer = get_object_or_404(User, id=existing_officer_id, groups__name="Officer")
            with transaction.atomic():
                locked_station = PoliceStation.objects.select_for_update().get(pk=station.pk)
                if _station_designated_profile(locked_station):
                    messages.error(request, f"'{locked_station.name}' already has a designated Police Station account.")
                    return redirect("admin_police_stations")
                profile, _ = UserProfile.objects.get_or_create(user=officer, defaults={"phone_number": ""})
                if profile.police_station and profile.police_station_id != locked_station.id:
                    messages.error(request, f"Officer '{officer.username}' is already assigned to {profile.police_station.name}.")
                    return redirect("admin_create_station_officer", station_id=station.id)
                profile.police_station = locked_station
                profile.is_available_for_assignment = True
                profile.save()
            messages.success(
                request,
                f"Existing officer '{officer.username}' has been associated with {station.name}.",
            )
            return redirect("admin_police_stations")

        username = request.POST.get("username", "").strip() or suggested_username
        password = request.POST.get("password", "").strip()
        if request.POST.get("auto_generate_password") == "on" and not password:
            password = _generate_secure_password()
        first_name = request.POST.get("first_name", "").strip()
        last_name = request.POST.get("last_name", "").strip()
        email = request.POST.get("email", "").strip() or station.email
        phone_number = request.POST.get("phone_number", "").strip() or station.phone[:15]
        is_supervisor = request.POST.get("is_supervisor") == "on"

        error = None
        if not username:
            error = "Username is required."
        elif User.objects.filter(username__iexact=username).exists():
            error = f"Username '{username}' is already taken. Choose a unique username."
        elif not password or len(password) < 8:
            error = "Initial password must be at least 8 characters long."

        if error:
            return render(
                request,
                "vehicles/admin_station_officer_form.html",
                {
                    "station": station,
                    "suggested_username": username,
                    "suggested_password": password or suggested_password,
                    "unassigned_officers": unassigned_officers,
                    "error": error,
                    "form_values": request.POST,
                },
            )

        with transaction.atomic():
            locked_station = PoliceStation.objects.select_for_update().get(pk=station.pk)
            if _station_designated_profile(locked_station):
                messages.error(request, f"'{locked_station.name}' already has a designated officer account.")
                return redirect("admin_police_stations")

            officer = User.objects.create_user(
                username=username,
                password=password,
                first_name=first_name,
                last_name=last_name,
                email=email,
            )
            officer.is_staff = False
            officer.is_superuser = False
            officer.save()

            officer_group, _ = Group.objects.get_or_create(name="Officer")
            officer.groups.add(officer_group)

            UserProfile.objects.update_or_create(
                user=officer,
                defaults={
                    "phone_number": phone_number[:15],
                    "police_station": locked_station,
                    "is_available_for_assignment": True,
                    "is_supervisor": is_supervisor,
                },
            )

        messages.success(
            request,
            f"Police Station account '{officer.username}' created for {station.name} ({station.district}). Initial password has been set and hashed.",
        )
        return redirect("admin_police_stations")

    return render(
        request,
        "vehicles/admin_station_officer_form.html",
        {
            "station": station,
            "suggested_username": suggested_username,
            "suggested_password": suggested_password,
            "unassigned_officers": unassigned_officers,
            "form_values": {},
        },
    )


def admin_edit_officer(request, officer_id):
    if not request.user.is_authenticated:
        return redirect("login")
    if not request.user.is_superuser:
        return redirect("login")

    officer = get_object_or_404(User, id=officer_id, groups__name="Officer")
    profile, _ = UserProfile.objects.get_or_create(user=officer, defaults={"phone_number": ""})
    police_stations = PoliceStation.objects.filter(is_active=True).order_by("state", "district", "name")
    assigned_other_ids = set(
        UserProfile.objects.filter(
            police_station__isnull=False,
            user__groups__name="Officer",
        ).exclude(user=officer).values_list("police_station_id", flat=True)
    )
    next_url = request.GET.get("next") or request.POST.get("next") or ""

    if request.method == "POST":
        first_name = request.POST.get("first_name", "").strip()
        last_name = request.POST.get("last_name", "").strip()
        email = request.POST.get("email", "").strip()
        phone_number = request.POST.get("phone_number", "").strip()
        station_id = request.POST.get("police_station", "").strip()
        is_available = request.POST.get("is_available_for_assignment") == "on"
        is_supervisor = request.POST.get("is_supervisor") == "on"
        is_active = request.POST.get("is_active") == "on"
        new_password = request.POST.get("new_password", "").strip()
        confirm_password = request.POST.get("confirm_password", "").strip()

        station_obj = None
        if station_id:
            try:
                station_obj = PoliceStation.objects.filter(id=int(station_id), is_active=True).first()
            except (TypeError, ValueError):
                station_obj = None
            if station_obj and _station_designated_profile(station_obj, exclude_user_id=officer.id):
                messages.error(
                    request,
                    f"{station_obj.name} already has a designated Police Station account. Each police station can have only one account.",
                )
                return redirect("admin_edit_officer", officer_id=officer.id)

        if new_password:
            if len(new_password) < 8:
                messages.error(request, "New password must be at least 8 characters long.")
                return redirect("admin_edit_officer", officer_id=officer.id)
            if confirm_password and new_password != confirm_password:
                messages.error(request, "New password and confirmation do not match.")
                return redirect("admin_edit_officer", officer_id=officer.id)
            officer.set_password(new_password)

        officer.first_name = first_name
        officer.last_name = last_name
        officer.email = email
        officer.is_active = is_active
        officer.save()

        profile.phone_number = phone_number[:15]
        profile.police_station = station_obj
        profile.is_available_for_assignment = is_available
        profile.is_supervisor = is_supervisor
        profile.save()

        msg = f"Updated officer '{officer.username}'."
        if new_password:
            msg += " Password has been securely reset."
        messages.success(request, msg)
        if next_url and next_url.startswith("/"):
            return redirect(next_url)
        return redirect("manage_officers")

    return render(
        request,
        "vehicles/admin_edit_officer.html",
        {
            "officer": officer,
            "profile": profile,
            "police_stations": police_stations,
            "assigned_other_ids": assigned_other_ids,
            "suggested_password": _generate_secure_password(),
            "next_url": next_url,
        },
    )


def manage_officers(request):
    if not request.user.is_authenticated:
        return redirect("login")

    if not request.user.is_superuser:
        return redirect("login")

    police_stations = PoliceStation.objects.filter(is_active=True).order_by("state", "district", "name")

    if request.method == "POST":
        officer_id = request.POST.get("officer_id")
        station_id = request.POST.get("police_station", "").strip()
        is_available = request.POST.get("is_available_for_assignment") == "on"
        is_supervisor = request.POST.get("is_supervisor") == "on"

        officer = get_object_or_404(User, id=officer_id, groups__name="Officer")
        station_obj = None
        if station_id:
            try:
                station_obj = PoliceStation.objects.filter(id=int(station_id), is_active=True).first()
            except (TypeError, ValueError):
                station_obj = None

        if station_obj and _station_designated_profile(station_obj, exclude_user_id=officer.id):
            messages.error(
                request,
                f"Cannot assign '{officer.username}' to {station_obj.name}: that station already has a designated Police Station account.",
            )
            return redirect("manage_officers")

        profile, _ = UserProfile.objects.get_or_create(user=officer, defaults={"phone_number": ""})
        profile.police_station = station_obj
        profile.is_available_for_assignment = is_available
        profile.is_supervisor = is_supervisor
        profile.save()
        messages.success(request, f"Updated station & assignment settings for {officer.username}.")
        return redirect("manage_officers")

    officers = User.objects.filter(
        groups__name="Officer"
    ).select_related("profile", "profile__police_station").prefetch_related(
        "assigned_reports"
    ).distinct().order_by("username")

    officer_rows = []
    for off in officers:
        profile, _ = UserProfile.objects.get_or_create(user=off, defaults={"phone_number": ""})
        active_workload = off.assigned_reports.filter(status__in=ACTIVE_WORKLOAD_STATUSES).count()
        officer_rows.append({
            "officer": off,
            "profile": profile,
            "active_workload": active_workload,
            "total_reports": off.assigned_reports.count(),
        })

    return render(
        request,
        "vehicles/manage_officers.html",
        {
            "officers": officers,
            "officer_rows": officer_rows,
            "police_stations": police_stations,
        },
    )


def admin_police_stations(request):
    if not request.user.is_authenticated:
        return redirect("login")
    if not request.user.is_superuser:
        return redirect("login")

    if request.method == "POST":
        state = request.POST.get("state", "Kerala").strip() or "Kerala"
        district = normalize_district_name(request.POST.get("district", "").strip())
        name = request.POST.get("name", "").strip()
        station_code = request.POST.get("station_code", "").strip() or None
        address = request.POST.get("address", "").strip()
        lat_raw = request.POST.get("latitude", "").strip()
        lng_raw = request.POST.get("longitude", "").strip()
        geojson_raw = request.POST.get("jurisdiction_geojson", "").strip()

        lat_val = None
        lng_val = None
        if lat_raw or lng_raw:
            if not (lat_raw and lng_raw):
                messages.error(request, "Please provide both latitude and longitude, or leave both blank.")
                return redirect("admin_police_stations")
            try:
                lat_val = round(float(lat_raw), 7)
                lng_val = round(float(lng_raw), 7)
            except ValueError:
                messages.error(request, "Invalid latitude or longitude format.")
                return redirect("admin_police_stations")

        geojson_obj = None
        if geojson_raw:
            try:
                geojson_obj = json.loads(geojson_raw)
            except json.JSONDecodeError:
                messages.error(request, "Invalid GeoJSON syntax. Please paste valid GeoJSON.")
                return redirect("admin_police_stations")

        if name and district:
            police_district = request.POST.get("police_district", "").strip()
            villages_raw = request.POST.get("jurisdiction_villages", "").strip()

            existing_station = PoliceStation.objects.filter(
                state__iexact=state, district__iexact=district, name__iexact=name
            ).first()
            if station_code:
                code_conflict = PoliceStation.objects.filter(station_code=station_code)
                if existing_station:
                    code_conflict = code_conflict.exclude(pk=existing_station.pk)
                if code_conflict.exists():
                    messages.error(request, f"Station code '{station_code}' is already assigned to another police station.")
                    return redirect("admin_police_stations")

            if existing_station:
                existing_station.revenue_district = district
                existing_station.is_active = True
                if station_code:
                    existing_station.station_code = station_code
                if address:
                    existing_station.address = address
                if police_district:
                    existing_station.police_district = police_district
                if villages_raw:
                    existing_station.jurisdiction_villages = [v.strip() for v in villages_raw.split(",") if v.strip()]
                if lat_val is not None and lng_val is not None:
                    existing_station.latitude = lat_val
                    existing_station.longitude = lng_val
                if geojson_obj is not None:
                    existing_station.jurisdiction_geojson = geojson_obj
                existing_station.save()
            else:
                create_kwargs = {
                    "state": state,
                    "district": district,
                    "revenue_district": district,
                    "name": name,
                    "station_code": station_code,
                    "address": address,
                    "jurisdiction_geojson": geojson_obj,
                    "is_active": True,
                }
                if police_district:
                    create_kwargs["police_district"] = police_district
                if villages_raw:
                    create_kwargs["jurisdiction_villages"] = [v.strip() for v in villages_raw.split(",") if v.strip()]
                if lat_val is not None and lng_val is not None:
                    create_kwargs["latitude"] = lat_val
                    create_kwargs["longitude"] = lng_val
                PoliceStation.objects.create(**create_kwargs)
            messages.success(request, f"Police Station '{name}' ({district}) saved.")
        else:
            messages.error(request, "Station Name and District are required.")
        return redirect("admin_police_stations")

    district_filter = request.GET.get("district", "").strip()
    status_filter = request.GET.get("status", "").strip()
    search_query = request.GET.get("q", "").strip()

    stations_qs = PoliceStation.objects.order_by("state", "district", "name")
    districts = list(
        PoliceStation.objects.values_list("district", flat=True).distinct().order_by("district")
    )

    officer_profiles = (
        UserProfile.objects.filter(
            police_station__isnull=False,
            user__groups__name="Officer",
        )
        .select_related("user")
        .order_by("user_id")
    )
    station_officer_map = {}
    for prof in officer_profiles:
        if prof.police_station_id not in station_officer_map:
            station_officer_map[prof.police_station_id] = prof

    all_stations = list(stations_qs)
    created_count = 0
    not_created_count = 0
    inactive_count = 0

    station_rows = []
    for st in all_stations:
        prof = station_officer_map.get(st.id)
        if prof is None:
            account_status = "Not Created"
            not_created_count += 1
        elif prof.user.is_active:
            account_status = "Created"
            created_count += 1
        else:
            account_status = "Inactive"
            inactive_count += 1

        if district_filter and st.district.lower() != district_filter.lower():
            continue
        if status_filter and account_status.lower().replace(" ", "_") != status_filter.lower():
            continue
        if search_query:
            q_low = search_query.lower()
            off_uname = prof.user.username.lower() if prof else ""
            villages_text = " ".join(st.jurisdiction_villages or []).lower()
            if (
                q_low not in st.name.lower()
                and q_low not in st.district.lower()
                and q_low not in (st.police_district or "").lower()
                and q_low not in (st.revenue_district or "").lower()
                and q_low not in (st.station_code or "").lower()
                and q_low not in villages_text
                and q_low not in off_uname
            ):
                continue

        station_rows.append({
            "station": st,
            "officer": prof.user if prof else None,
            "profile": prof,
            "account_status": account_status,
        })

    return render(
        request,
        "vehicles/admin_police_stations.html",
        {
            "stations": all_stations,
            "station_rows": station_rows,
            "districts": districts,
            "district_filter": district_filter,
            "status_filter": status_filter,
            "search_query": search_query,
            "total_stations": len(all_stations),
            "created_count": created_count,
            "not_created_count": not_created_count,
            "inactive_count": inactive_count,
        },
    )


def toggle_officer(request, officer_id):
    if not request.user.is_authenticated:
        return redirect("login")

    if not request.user.is_superuser:
        return redirect("login")

    officer = get_object_or_404(
        User,
        id=officer_id,
        groups__name="Officer"
    )

    officer.is_active = not officer.is_active
    officer.save()

    state_label = "activated" if officer.is_active else "deactivated"
    messages.success(request, f"Police Station account '{officer.username}' {state_label}.")

    next_url = request.POST.get("next") or request.GET.get("next") or ""
    if next_url and next_url.startswith("/"):
        return redirect(next_url)
    return redirect("manage_officers")

def mark_notifications_read(request):
    if not request.user.is_authenticated:
        return redirect("login")

    Notification.objects.filter(
        user=request.user,
        is_read=False
    ).update(is_read=True)

    if request.user.is_superuser:
        return redirect("admin_dashboard")
    if request.user.groups.filter(name="Officer").exists():
        return redirect("officer_dashboard")
    return redirect("user_dashboard")

def forgot_password_view(request):

    if request.method == "POST":

        username = request.POST.get("username")
        phone_number = request.POST.get("phone_number")
        new_password = request.POST.get("new_password")
        confirm_password = request.POST.get("confirm_password")

        # Check whether passwords match
        if new_password != confirm_password:

            return render(
                request,
                "vehicles/forgot_password.html",
                {
                    "error": "Passwords do not match."
                }
            )

        # Find the user
        try:

            user = User.objects.get(
                username=username
            )

            profile = UserProfile.objects.get(
                user=user
            )

        except (
            User.DoesNotExist,
            UserProfile.DoesNotExist
        ):

            return render(
                request,
                "vehicles/forgot_password.html",
                {
                    "error": "Invalid username or phone number."
                }
            )

        # Check registered phone number
        if profile.phone_number != phone_number:

            return render(
                request,
                "vehicles/forgot_password.html",
                {
                    "error": "Invalid username or phone number."
                }
            )

        # Change the password
        user.set_password(new_password)
        user.save()

        # Go back to login page
        return redirect("login")

    return render(
        request,
        "vehicles/forgot_password.html"
    )

def add_vehicle(request):

    if not request.user.is_authenticated:
        return redirect("login")

    if request.method == "POST":

        form = VehicleForm(request.POST)

        if form.is_valid():

            vehicle = form.save(commit=False)

            # Assign the vehicle to the logged-in user
            vehicle.owner = request.user

            vehicle.save()

            return redirect("my_vehicles")

    else:

        form = VehicleForm()

    return render(
        request,
        "vehicles/add_vehicle.html",
        {
            "form": form
        }
    )

def my_vehicles(request):

    if not request.user.is_authenticated:
        return redirect("login")

    vehicles = Vehicle.objects.filter(
        owner=request.user
    ).order_by("-id")

    return render(
        request,
        "vehicles/my_vehicles.html",
        {
            "vehicles": vehicles
        }
    )

def vehicle_detail(request, vehicle_id):
    if not request.user.is_authenticated:
        return redirect("login")

    vehicle = get_object_or_404(
        Vehicle,
        id=vehicle_id,
        owner=request.user
    )

    reports = StolenVehicleReport.objects.filter(
        vehicle=vehicle,
        reported_by=request.user
    ).order_by("-created_at")

    return render(
        request,
        "vehicles/vehicle_detail.html",
        {
            "vehicle": vehicle,
            "reports": reports,
        }
    )

def user_profile(request):
    if not request.user.is_authenticated:
        return redirect("login")

    profile, created = UserProfile.objects.get_or_create(
        user=request.user,
        defaults={
            "phone_number": "",
            "address": "",
        }
    )

    vehicle_count = Vehicle.objects.filter(
        owner=request.user
    ).count()

    report_count = StolenVehicleReport.objects.filter(
        reported_by=request.user
    ).count()

    return render(
        request,
        "vehicles/user_profile.html",
        {
            "profile": profile,
            "vehicle_count": vehicle_count,
            "report_count": report_count,
        }
    )

def edit_profile(request):
    if not request.user.is_authenticated:
        return redirect("login")

    profile, created = UserProfile.objects.get_or_create(
        user=request.user,
        defaults={
            "phone_number": "",
            "address": "",
        }
    )

    if request.method == "POST":

        form = EditProfileForm(
            request.POST,
            user=request.user
        )

        if form.is_valid():

            full_name = form.cleaned_data["full_name"]

            name_parts = full_name.strip().split()

            request.user.first_name = name_parts[0]

            if len(name_parts) > 1:
                request.user.last_name = " ".join(
                    name_parts[1:]
                )
            else:
                request.user.last_name = ""

            request.user.username = form.cleaned_data[
                "username"
            ]

            request.user.email = form.cleaned_data[
                "email"
            ]

            request.user.save()

            profile.phone_number = form.cleaned_data[
                "phone_number"
            ]
            profile.address = (form.cleaned_data.get("address") or "").strip()

            profile.save()

            return redirect("user_profile")

    else:

        full_name = (
            request.user.first_name + " " +
            request.user.last_name
        ).strip()

        form = EditProfileForm(
            initial={
                "full_name": full_name,
                "username": request.user.username,
                "email": request.user.email,
                "phone_number": profile.phone_number,
                "address": profile.address,
            },
            user=request.user
        )

    return render(
        request,
        "vehicles/edit_profile.html",
        {
            "form": form
        }
    )

def remove_vehicle(request, vehicle_id):
    if not request.user.is_authenticated:
        return redirect("login")

    if request.method == "POST":

        vehicle = get_object_or_404(
            Vehicle,
            id=vehicle_id,
            owner=request.user
        )

        reports_exist = StolenVehicleReport.objects.filter(
            vehicle=vehicle
        ).exists()

        if reports_exist:
            return redirect("my_vehicles")

        vehicle.delete()

    return redirect("my_vehicles")

def about_view(request):
    return render(
        request,
        "vehicles/about.html"
    )


def contact_view(request):

    if request.method == "POST":

        name = request.POST.get("name", "").strip()
        email = request.POST.get("email", "").strip()
        subject = request.POST.get("subject", "").strip()
        message = request.POST.get("message", "").strip()

        if name and email and subject and message:

            ContactMessage.objects.create(
                name=name,
                email=email,
                subject=subject,
                message=message,
            )

            return render(
                request,
                "vehicles/contact.html",
                {
                    "success": True
                }
            )

        return render(
            request,
            "vehicles/contact.html",
            {
                "error": "Please fill in all fields."
            }
        )

    return render(
        request,
        "vehicles/contact.html"
    )

def reply_contact_message(request, message_id):

    if not request.user.is_authenticated:
        return redirect("login")

    if not request.user.is_superuser:
        return redirect("login")

    message = get_object_or_404(
        ContactMessage,
        id=message_id
    )

    if request.method == "POST":

        reply = request.POST.get(
            "reply",
            ""
        ).strip()

        if not reply:
            messages.error(
                request,
                "Reply message cannot be empty."
            )

            return redirect("admin_dashboard")

        try:

            # Use the Gmail account configured in settings.py
            sender_email = settings.EMAIL_HOST_USER

            print(
                "EMAIL USER:",
                sender_email
            )

            print(
                "EMAIL PASSWORD LOADED:",
                bool(settings.EMAIL_HOST_PASSWORD)
            )

            send_mail(
                subject="Re: " + message.subject,

                message=(
                    f"Hello {message.name},\n\n"
                    f"{reply}\n\n"
                    "Regards,\n"
                    "Stolen Vehicle Reporting "
                    "and Verification Portal"
                ),

                from_email=sender_email,

                recipient_list=[
                    message.email
                ],

                fail_silently=False,
            )

            # Save reply only after successful email
            message.admin_reply = reply

            message.replied_at = timezone.now()

            message.is_read = True

            message.save()

            messages.success(
                request,
                "Reply sent successfully."
            )

            return redirect("admin_dashboard")

        except Exception as error:

            print(
                "EMAIL ERROR:",
                error
            )

            messages.error(
                request,
                "Unable to send the email. "
                "Please check the Gmail configuration."
            )

            return redirect("admin_dashboard")

    return redirect("admin_dashboard")

def officer_profile(request):

    if not request.user.is_authenticated:
        return redirect("login")

    if not request.user.groups.filter(
        name="Officer"
    ).exists():

        return redirect("login")

    profile, created = UserProfile.objects.select_related("police_station").get_or_create(
        user=request.user,
        defaults={
            "phone_number": ""
        }
    )
    station = profile.police_station
    account_role = "Police Station Supervisor" if profile.is_supervisor else "Police Station Account"

    if request.method == "POST":

        form = OfficerProfileForm(
            request.POST,
            user=request.user
        )

        if form.is_valid():

            full_name = form.cleaned_data.get("full_name", "").strip()
            if full_name:
                name_parts = full_name.split()
                request.user.first_name = name_parts[0]
                request.user.last_name = " ".join(name_parts[1:]) if len(name_parts) > 1 else ""

            request.user.email = form.cleaned_data[
                "email"
            ]

            request.user.save()

            profile.phone_number = form.cleaned_data[
                "phone_number"
            ]

            profile.save()
            messages.success(request, "Police Station profile updated successfully.")

            return redirect(
                "officer_profile"
            )

    else:

        full_name = (
            request.user.first_name
            + " "
            + request.user.last_name
        ).strip()
        station_phone = (station.phone.split("/")[0].strip() if station and station.phone else "")
        initial_phone = profile.phone_number or "".join(ch for ch in station_phone if ch.isdigit())[:15]
        initial_email = request.user.email or (station.email if station else "")

        form = OfficerProfileForm(
            initial={
                "full_name": full_name,
                "email": initial_email,
                "phone_number": initial_phone,
            },
            user=request.user
        )

    return render(
        request,
        "vehicles/officer_profile.html",
        {
            "form": form,
            "profile": profile,
            "station": station,
            "account_role": account_role,
        }
    )

def officer_change_password(request):

    if not request.user.is_authenticated:
        return redirect("login")

    if not request.user.groups.filter(
        name="Officer"
    ).exists():

        return redirect("login")

    if request.method == "POST":

        form = OfficerChangePasswordForm(
            request.POST,
            user=request.user
        )

        if form.is_valid():

            new_password = form.cleaned_data[
                "new_password"
            ]

            request.user.set_password(
                new_password
            )

            request.user.save()

            update_session_auth_hash(
                request,
                request.user
            )

            return redirect(
                "officer_profile"
            )

    else:

        form = OfficerChangePasswordForm(
            user=request.user
        )

    return render(
        request,
        "vehicles/officer_change_password.html",
        {
            "form": form
        }
    )

def send_report_message(request, report_id):
    if not request.user.is_authenticated:
        return redirect("login")
    
    report = get_object_or_404(StolenVehicleReport, id=report_id, reported_by=request.user)
    
    if request.method == "POST":
        message_content = request.POST.get("message")
        if message_content:
            ReportMessage.objects.create(
                report=report,
                sender=request.user,
                message=message_content
            )
            # Create notification for the assigned Police Station account
            target_account = report.assigned_officer
            if not target_account and report.assigned_police_station:
                target_account = User.objects.filter(
                    is_active=True,
                    groups__name="Officer",
                    profile__police_station=report.assigned_police_station,
                ).first()
            if target_account:
                Notification.objects.create(
                    user=target_account,
                    report=report,
                    message=f"New message from {request.user.username} regarding vehicle {report.vehicle.registration_number}.",
                )
    
    referer = request.META.get('HTTP_REFERER')
    if referer:
        return redirect(referer)
=======
from django.contrib.auth import authenticate, login, logout
from django.shortcuts import render, redirect, get_object_or_404
from django.http import HttpResponse, Http404
from .forms import (VehicleForm, StolenVehicleReportForm, RegistrationForm, EditProfileForm, OfficerProfileForm, OfficerChangePasswordForm)
from .models import Vehicle, StolenVehicleReport, Notification, UserProfile,ContactMessage, ReportMessage
from django.contrib.auth.models import User, Group
import json
import os
from io import BytesIO
from urllib.parse import urlencode
from urllib.request import urlopen
from django.core.mail import send_mail
from django.utils import timezone
from PIL import Image as PILImage

from django.contrib import messages
from django.contrib.auth import update_session_auth_hash

from django.conf import settings

from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image as RLImage, KeepTogether
)

def home_view(request):
    return render(request, "vehicles/home.html")

def login_view(request):
    if request.method == "POST":
        username = request.POST.get("username")
        password = request.POST.get("password")

        user = authenticate(request, username=username, password=password)

        if user is not None:
            login(request, user)

            if user.is_superuser:
                return redirect("admin_dashboard")

            if user.groups.filter(name="Officer").exists():
                return redirect("officer_dashboard")

            return redirect("user_dashboard")
        
        # If authentication fails, check if the account is deactivated
        from django.contrib.auth import get_user_model
        User = get_user_model()
        try:
            db_user = User.objects.get(username=username)
            if db_user.check_password(password) and not db_user.is_active:
                return render(request, "vehicles/login.html", {
                    "error": "Your account has been deactivated by the admin."
                })
        except User.DoesNotExist:
            pass

        return render(request, "vehicles/login.html", {
            "error": "Invalid username or password"
        })

    return render(request, "vehicles/login.html")

def register_view(request):

    if request.method == "POST":

        form = RegistrationForm(request.POST)

        if form.is_valid():

            full_name = form.cleaned_data["full_name"]

            # Split full name into first name and last name
            name_parts = full_name.strip().split()

            first_name = name_parts[0]

            if len(name_parts) > 1:
                last_name = " ".join(name_parts[1:])
            else:
                last_name = ""

            user = User.objects.create_user(
                username=form.cleaned_data["username"],
                password=form.cleaned_data["password"],
                first_name=first_name,
                last_name=last_name,
                email=form.cleaned_data["email"],
            )

            UserProfile.objects.create(
                user=user,
                phone_number=form.cleaned_data["phone_number"],
            )

            login(request, user)

            return redirect("user_dashboard")

    else:

        form = RegistrationForm()

    return render(
        request,
        "vehicles/register.html",
        {
            "form": form
        },
    )

def logout_view(request):
    logout(request)
    return redirect("login")


def admin_dashboard(request):

    if not request.user.is_authenticated:
        return redirect("login")

    if not request.user.is_superuser:
        return redirect("login")

    total_users = User.objects.filter(
        is_superuser=False
    ).count()

    total_officers = User.objects.filter(
        groups__name="Officer"
    ).count()

    total_reports = StolenVehicleReport.objects.count()

    pending_reports = StolenVehicleReport.objects.filter(
        status="Pending"
    ).count()

    verified_reports = StolenVehicleReport.objects.filter(
        status="Verified"
    ).count()

    recovered_reports = StolenVehicleReport.objects.filter(
        status="Recovered"
    ).count()

    total_messages = ContactMessage.objects.count()

    unread_messages = ContactMessage.objects.filter(
        is_read=False
    ).count()

    recent_messages = ContactMessage.objects.order_by(
        "-created_at"
    )[:10]

    return render(
        request,
        "vehicles/admin_dashboard.html",
        {
            "total_users": total_users,
            "total_officers": total_officers,
            "total_reports": total_reports,
            "pending_reports": pending_reports,
            "verified_reports": verified_reports,
            "recovered_reports": recovered_reports,

            "total_messages": total_messages,
            "unread_messages": unread_messages,
            "recent_messages": recent_messages,
        },
    )
def officer_dashboard(request):
    if not request.user.is_authenticated:
        return redirect("login")
    if not request.user.groups.filter(name="Officer").exists():
        return redirect("login")
        
    user_messages = ReportMessage.objects.filter(
        report__assigned_officer=request.user
    ).select_related('report', 'report__vehicle', 'sender').order_by('-created_at')
    
    return render(request, "vehicles/officer_dashboard.html", {"user_messages": user_messages})


def user_dashboard(request):
    if not request.user.is_authenticated:
        return redirect("login")

    notifications = Notification.objects.filter(
        user=request.user
    ).order_by("-created_at")

    unread_count = notifications.filter(
        is_read=False
    ).count()

    # User's vehicles
    vehicle_count = Vehicle.objects.filter(
        owner=request.user
    ).count()

    # User's reports
    user_reports = StolenVehicleReport.objects.filter(
        reported_by=request.user
    )

    total_reports = user_reports.count()

    # Active reports
    active_reports = user_reports.filter(
        status__in=[
            "Pending",
            "Under Verification",
            "Verified",
            "Recovery Requested",
        ]
    ).count()

    # Recovered reports
    recovered_reports = user_reports.filter(
        status="Recovered"
    ).count()

    # Recent reports
    recent_reports = user_reports.select_related(
        "vehicle"
    ).order_by("-created_at")[:5]

    return render(
        request,
        "vehicles/user_dashboard.html",
        {
            "notifications": notifications,
            "unread_count": unread_count,
            "vehicle_count": vehicle_count,
            "active_reports": active_reports,
            "recovered_reports": recovered_reports,
            "total_reports": total_reports,
            "recent_reports": recent_reports,
        },
    )

def get_place_name(latitude, longitude):
    if not latitude or not longitude:
        return ""

    api_key = settings.GOOGLE_GEOCODING_API_KEY

    if not api_key:
        print("ERROR: GOOGLE_GEOCODING_API_KEY is not set.")
        return ""

    url = (
        "https://geocode.googleapis.com/v4/geocode/location/"
        f"{latitude},{longitude}"
    )

    params = urlencode({
        "key": api_key,
        "languageCode": "en",
        "regionCode": "IN",
    })

    try:
        with urlopen(
            url + "?" + params,
            timeout=10
        ) as response:

            data = json.loads(
                response.read().decode("utf-8")
            )

        print("Google Geocoding response:", data)

        results = data.get("results", [])

        if results:
            # v4 returns the human-readable address
            # in formattedAddress.
            place_name = results[0].get(
                "formattedAddress",
                ""
            )

            if place_name:
                return place_name

        print("Google returned no address.")
        return ""

    except Exception as error:
        print(
            "Google Geocoding ERROR:",
            error
        )
        return ""

def report_vehicle(request):
    if not request.user.is_authenticated:
        return render(
            request,
            "vehicles/login_required.html"
        )

    user_vehicles = Vehicle.objects.filter(
        owner=request.user
    ).order_by("registration_number")

    selected_vehicle = None
    selected_vehicle_id = request.GET.get("vehicle")

    if selected_vehicle_id:
        try:
            selected_vehicle = Vehicle.objects.get(
                id=selected_vehicle_id,
                owner=request.user
            )
        except Vehicle.DoesNotExist:
            selected_vehicle = None

    if request.method == "POST":

        report_form = StolenVehicleReportForm(
            request.POST,
            request.FILES
        )

        vehicle_form = VehicleForm(request.POST)

        mode = request.POST.get("vehicle_mode")
        vehicle = None

        # ---------------------------------
        # OPTION 1: EXISTING VEHICLE
        # ---------------------------------

        if mode == "existing":

            vehicle_id = request.POST.get("vehicle_id")

            try:
                vehicle = Vehicle.objects.get(
                    id=vehicle_id,
                    owner=request.user
                )
            except (
                Vehicle.DoesNotExist,
                ValueError,
                TypeError
            ):
                vehicle = None

            if vehicle is None:
                return render(
                    request,
                    "vehicles/report_vehicle.html",
                    {
                        "user_vehicles": user_vehicles,
                        "selected_vehicle": selected_vehicle,
                        "report_form": report_form,
                        "vehicle_form": VehicleForm(),
                        "error": "Please select a valid vehicle."
                    }
                )

        # ---------------------------------
        # OPTION 2: NEW VEHICLE MANUALLY
        # ---------------------------------

        elif mode == "manual":

            vehicle_form = VehicleForm(request.POST)

            if vehicle_form.is_valid():

                vehicle = vehicle_form.save(
                    commit=False
                )

                vehicle.owner = request.user
                vehicle.save()

            else:

                return render(
                    request,
                    "vehicles/report_vehicle.html",
                    {
                        "user_vehicles": user_vehicles,
                        "selected_vehicle": selected_vehicle,
                        "report_form": report_form,
                        "vehicle_form": vehicle_form,
                        "error": None
                    }
                )

        # ---------------------------------
        # INVALID VEHICLE MODE
        # ---------------------------------

        else:

            return render(
                request,
                "vehicles/report_vehicle.html",
                {
                    "user_vehicles": user_vehicles,
                    "selected_vehicle": selected_vehicle,
                    "report_form": report_form,
                    "vehicle_form": VehicleForm(),
                    "error": "Please select how you want to report the vehicle."
                }
            )

        # ---------------------------------
        # VALIDATE REPORT
        # ---------------------------------

        if report_form.is_valid() and vehicle:

            report = report_form.save(
                commit=False
            )

            report.vehicle = vehicle
            report.reported_by = request.user

            # ---------------------------------
            # GPS LOCATION
            # ---------------------------------

            latitude = request.POST.get("latitude")
            longitude = request.POST.get("longitude")

            if latitude and longitude:

                report.latitude = latitude
                report.longitude = longitude

                # Convert GPS coordinates
                # into a human-readable place name
                place_name = get_place_name(
                    latitude,
                    longitude
                )

                if place_name:
                    report.theft_location = place_name

            report.save()

            return redirect("my_reports")

        # ---------------------------------
        # REPORT FORM INVALID
        # ---------------------------------

        return render(
            request,
            "vehicles/report_vehicle.html",
            {
                "user_vehicles": user_vehicles,
                "selected_vehicle": selected_vehicle,
                "report_form": report_form,
                "vehicle_form": vehicle_form,
                "error": "Please correct the errors in the report form."
            }
        )

    # ---------------------------------
    # GET REQUEST
    # ---------------------------------

    report_form = StolenVehicleReportForm()
    vehicle_form = VehicleForm()

    return render(
        request,
        "vehicles/report_vehicle.html",
        {
            "user_vehicles": user_vehicles,
            "selected_vehicle": selected_vehicle,
            "report_form": report_form,
            "vehicle_form": vehicle_form,
        }
    )

def my_reports(request):
    if not request.user.is_authenticated:
        return redirect("login")

    reports = StolenVehicleReport.objects.filter(
        reported_by=request.user
    ).select_related("vehicle").order_by("-created_at")

    return render(
        request,
        "vehicles/my_reports.html",
        {"reports": reports},
    )

def officer_reports(request):
    if not request.user.is_authenticated:
        return redirect("login")

    if not request.user.groups.filter(name="Officer").exists():
        return redirect("login")

    reports = StolenVehicleReport.objects.filter(
        assigned_officer=request.user
    ).select_related(
        "vehicle",
        "reported_by",
        "assigned_officer"
    ).order_by("-created_at")

    return render(
        request,
        "vehicles/officer_reports.html",
        {"reports": reports},
    )
def officer_report_detail(request, report_id):
    if not request.user.is_authenticated:
        return redirect("login")

    if not request.user.groups.filter(name="Officer").exists():
        return redirect("login")

    report = StolenVehicleReport.objects.select_related(
        "vehicle", "reported_by", "assigned_officer"
    ).get(id=report_id)

    if request.method == "POST":
        new_status = request.POST.get("status")
        new_remarks = request.POST.get("officer_remarks")

        old_status = report.status

        report.status = new_status
        report.officer_remarks = new_remarks
        report.assigned_officer = request.user
        report.save()

        message = (
            f"Your vehicle report "
            f"{report.vehicle.registration_number} "
            f"has been updated. "
            f"New Status: {new_status}"
        )

        if new_remarks:
            message += f" Officer Remarks: {new_remarks}"

        Notification.objects.create(
            user=report.reported_by,
            report=report,
            message=message,
        )

        return redirect(
            "officer_report_detail",
            report_id=report.id
        )

    return render(
        request,
        "vehicles/officer_report_detail.html",
        {"report": report},
    )

def officer_report_pdf(request, report_id):
    if not request.user.is_authenticated:
        return redirect("login")

    if not (request.user.groups.filter(name="Officer").exists() or request.user.is_staff or request.user.is_superuser):
        return redirect("login")

    report = get_object_or_404(
        StolenVehicleReport.objects.select_related(
            "vehicle", "reported_by", "assigned_officer"
        ),
        id=report_id
    )

    buffer = BytesIO()
    # A4: 210mm x 297mm (595.27 x 841.89 pt). Margins: 12mm left/right, 10mm top/bottom.
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=10 * mm,
        bottomMargin=10 * mm,
    )

    styles = getSampleStyleSheet()

    style_normal = ParagraphStyle(
        'DocNormal',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=8,
        leading=10.5,
        textColor=colors.HexColor('#0f172a'),
    )

    style_right = ParagraphStyle(
        'DocRight',
        parent=style_normal,
        alignment=2,
    )

    style_center = ParagraphStyle(
        'DocCenter',
        parent=style_normal,
        alignment=1,
    )

    style_heading = ParagraphStyle(
        'DocSectionHeading',
        parent=style_normal,
        fontName='Helvetica-Bold',
        fontSize=8.5,
        leading=11,
        textColor=colors.HexColor('#1e3a8a'),
        spaceAfter=3,
    )

    def make_cell(label, val, highlight=False, mono=False):
        val_clean = str(val).strip() if val is not None and str(val).strip() else "Not Specified"
        color = "#1e3a8a" if highlight else "#0f172a"
        face = "Courier-Bold" if mono else "Helvetica-Bold"
        return Paragraph(
            f'<font size="6.5" color="#64748b"><b>{label.upper()}</b></font><br/>'
            f'<font size="8" color="{color}" face="{face}">{val_clean}</font>',
            style_normal
        )

    story = []

    # 1. HEADER
    logo_path = os.path.join(settings.BASE_DIR, "logo.png")
    if not os.path.exists(logo_path):
        logo_path = os.path.join(settings.BASE_DIR, "vehicles", "static", "images", "logo.png")

    logo_flowable = None
    if os.path.exists(logo_path):
        try:
            logo_flowable = RLImage(logo_path, width=42, height=42)
        except Exception:
            logo_flowable = None

    header_title = Paragraph(
        '<font size="13" color="#0f172a"><b>STOLEN VEHICLE INCIDENT REPORT</b></font><br/>'
        '<font size="7.5" color="#475569"><b>OFFICIAL LAW ENFORCEMENT &amp; VERIFICATION DOSSIER</b></font><br/>'
        '<font size="6.5" color="#64748b">Central Stolen Vehicle Portal • Law Enforcement Network</font>',
        style_normal
    )

    gen_time = timezone.localtime(timezone.now()).strftime('%b %d, %Y %I:%M %p')
    header_meta = Paragraph(
        f'<font size="9.5" color="#1e3a8a"><b>CASE #{report.id:05d}</b></font><br/>'
        f'<font size="7" color="#475569"><b>Generated:</b> {gen_time}</font><br/>'
        f'<font size="6.5" color="#dc2626"><b>OFFICIAL POLICE RECORD</b></font>',
        style_right
    )

    if logo_flowable:
        header_table = Table([[logo_flowable, header_title, header_meta]], colWidths=[48, 340, 139.2])
    else:
        header_table = Table([[header_title, header_meta]], colWidths=[388, 139.2])

    header_table.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('LEFTPADDING', (0,0), (-1,-1), 0),
        ('RIGHTPADDING', (0,0), (-1,-1), 0),
        ('TOPPADDING', (0,0), (-1,-1), 0),
        ('BOTTOMPADDING', (0,0), (-1,-1), 2),
    ]))
    story.append(header_table)

    # Thin Divider
    divider = Table([['']], colWidths=[527.2], rowHeights=[1.5])
    divider.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), colors.HexColor('#1e3a8a')),
        ('TOPPADDING', (0,0), (-1,-1), 0),
        ('BOTTOMPADDING', (0,0), (-1,-1), 0),
    ]))
    story.append(divider)
    story.append(Spacer(1, 4))

    # 2. STATUS BANNER
    status_bg = colors.HexColor("#1e3a8a")
    if report.status in ("Verified", "Recovered"):
        status_bg = colors.HexColor("#15803d")
    elif report.status in ("Under Verification", "Recovery Requested"):
        status_bg = colors.HexColor("#d97706")
    elif report.status == "Rejected":
        status_bg = colors.HexColor("#b91c1c")

    status_left = Paragraph(
        f'<font size="7.5" color="#ffffff"><b>CURRENT INVESTIGATION STATUS:</b></font> '
        f'<font size="9.5" color="#ffffff"><b>{report.status.upper()}</b></font>',
        style_normal
    )
    status_right = Paragraph(
        f'<font size="7.5" color="#ffffff"><b>REGISTRATION:</b></font> '
        f'<font size="9.5" color="#ffffff"><b>{report.vehicle.registration_number}</b></font>',
        style_right
    )
    status_table = Table([[status_left, status_right]], colWidths=[330, 197.2])
    status_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), status_bg),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('TOPPADDING', (0,0), (-1,-1), 3),
        ('BOTTOMPADDING', (0,0), (-1,-1), 3),
        ('LEFTPADDING', (0,0), (-1,-1), 8),
        ('RIGHTPADDING', (0,0), (-1,-1), 8),
    ]))
    story.append(status_table)
    story.append(Spacer(1, 5))

    # 3. VEHICLE PARTICULARS
    story.append(Paragraph('<b>1. VEHICLE PARTICULARS</b>', style_heading))
    veh_data = [
        [
            make_cell("Registration Number", report.vehicle.registration_number, highlight=True, mono=True),
            make_cell("Vehicle Type", report.vehicle.vehicle_type),
            make_cell("Make & Model", f"{report.vehicle.make} {report.vehicle.model}")
        ],
        [
            make_cell("Color & Year", f"{report.vehicle.color} ({report.vehicle.year})"),
            make_cell("Chassis / VIN Number", report.vehicle.chassis_number, mono=True),
            make_cell("Engine Number", report.vehicle.engine_number, mono=True)
        ]
    ]
    veh_table = Table(veh_data, colWidths=[175.7, 175.7, 175.8])
    veh_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), colors.HexColor("#f8fafc")),
        ('BOX', (0,0), (-1,-1), 0.75, colors.HexColor("#cbd5e1")),
        ('INNERGRID', (0,0), (-1,-1), 0.5, colors.HexColor("#e2e8f0")),
        ('TOPPADDING', (0,0), (-1,-1), 3),
        ('BOTTOMPADDING', (0,0), (-1,-1), 4),
        ('LEFTPADDING', (0,0), (-1,-1), 6),
        ('RIGHTPADDING', (0,0), (-1,-1), 6),
    ]))
    story.append(veh_table)
    story.append(Spacer(1, 5))

    # 4. THEFT LOCATION & COORDINATES (NO LIVE GOOGLE MAP)
    story.append(Paragraph('<b>2. THEFT LOCATION &amp; GEOLOCATION COORDINATES (LIVE MAP EXCLUDED)</b>', style_heading))
    loc_cell = Paragraph(
        f'<font size="6.5" color="#1d4ed8"><b>REPORTED THEFT LOCATION / ADDRESS</b></font><br/>'
        f'<font size="8.5" color="#1e3a8a"><b>{report.theft_location}</b></font>',
        style_normal
    )
    lat_val = f"{report.latitude}" if report.latitude else "Not Recorded"
    lng_val = f"{report.longitude}" if report.longitude else "Not Recorded"

    lat_cell = make_cell("GPS Latitude", lat_val, mono=True)
    lng_cell = make_cell("GPS Longitude", lng_val, mono=True)

    if report.latitude and report.longitude:
        geo_status = f"✓ Geolocation coordinates ({report.latitude}, {report.longitude}) recorded in official portal (Live Map omitted per print specification)"
        geo_color = "#166534"
    else:
        geo_status = "Exact GPS coordinates not recorded for this incident."
        geo_color = "#92400e"

    geo_note = Paragraph(f'<font size="6.5" color="{geo_color}"><b>{geo_status}</b></font>', style_normal)

    loc_table = Table([
        [loc_cell, ""],
        [lat_cell, lng_cell],
        [geo_note, ""]
    ], colWidths=[263.6, 263.6])
    loc_table.setStyle(TableStyle([
        ('SPAN', (0,0), (1,0)),
        ('SPAN', (0,2), (1,2)),
        ('BACKGROUND', (0,0), (1,0), colors.HexColor("#eff6ff")),
        ('BACKGROUND', (0,1), (1,1), colors.HexColor("#f8fafc")),
        ('BACKGROUND', (0,2), (1,2), colors.HexColor("#f8fafc")),
        ('BOX', (0,0), (-1,-1), 0.75, colors.HexColor("#bfdbfe")),
        ('INNERGRID', (0,0), (-1,-1), 0.5, colors.HexColor("#e2e8f0")),
        ('TOPPADDING', (0,0), (-1,-1), 3),
        ('BOTTOMPADDING', (0,0), (-1,-1), 4),
        ('LEFTPADDING', (0,0), (-1,-1), 6),
        ('RIGHTPADDING', (0,0), (-1,-1), 6),
    ]))
    story.append(loc_table)
    story.append(Spacer(1, 5))

    # 5. INCIDENT DETAILS & TIMELINE
    story.append(Paragraph('<b>3. INCIDENT DETAILS &amp; TIMELINE</b>', style_heading))
    inc_data = [
        [
            make_cell("Reported By", report.reported_by.username),
            make_cell("Date of Theft", str(report.theft_date)),
            make_cell("Report Logged Date", report.created_at.strftime('%b %d, %Y %I:%M %p'))
        ]
    ]
    inc_table = Table(inc_data, colWidths=[175.7, 175.7, 175.8])
    inc_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), colors.HexColor("#f8fafc")),
        ('BOX', (0,0), (-1,-1), 0.75, colors.HexColor("#cbd5e1")),
        ('INNERGRID', (0,0), (-1,-1), 0.5, colors.HexColor("#e2e8f0")),
        ('TOPPADDING', (0,0), (-1,-1), 3),
        ('BOTTOMPADDING', (0,0), (-1,-1), 4),
        ('LEFTPADDING', (0,0), (-1,-1), 6),
        ('RIGHTPADDING', (0,0), (-1,-1), 6),
    ]))
    story.append(inc_table)
    story.append(Spacer(1, 3))

    desc_clean = (report.description or "No incident description provided.").replace('\n', '<br/>')
    desc_cell = Paragraph(
        f'<font size="6.5" color="#64748b"><b>INCIDENT DESCRIPTION &amp; NARRATIVE</b></font><br/>'
        f'<font size="7.5" color="#0f172a">{desc_clean}</font>',
        style_normal
    )
    desc_table = Table([[desc_cell]], colWidths=[527.2])
    desc_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), colors.HexColor("#f8fafc")),
        ('BOX', (0,0), (-1,-1), 0.75, colors.HexColor("#cbd5e1")),
        ('TOPPADDING', (0,0), (-1,-1), 3),
        ('BOTTOMPADDING', (0,0), (-1,-1), 4),
        ('LEFTPADDING', (0,0), (-1,-1), 6),
        ('RIGHTPADDING', (0,0), (-1,-1), 6),
    ]))
    story.append(desc_table)
    story.append(Spacer(1, 5))

    # 6. OFFICER INVESTIGATION & REMARKS
    story.append(Paragraph('<b>4. OFFICER INVESTIGATION &amp; FINDINGS</b>', style_heading))
    if report.assigned_officer:
        officer_name = report.assigned_officer.get_full_name() or report.assigned_officer.username
    elif request.user.is_authenticated:
        officer_name = request.user.get_full_name() or request.user.username or "Authorized Officer"
    else:
        officer_name = "Authorized Officer"
    off_data = [
        [
            make_cell("Assigned Investigating Officer", officer_name),
            make_cell("Current Status", report.status, highlight=True)
        ]
    ]
    off_table = Table(off_data, colWidths=[263.6, 263.6])
    off_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), colors.HexColor("#f8fafc")),
        ('BOX', (0,0), (-1,-1), 0.75, colors.HexColor("#cbd5e1")),
        ('INNERGRID', (0,0), (-1,-1), 0.5, colors.HexColor("#e2e8f0")),
        ('TOPPADDING', (0,0), (-1,-1), 3),
        ('BOTTOMPADDING', (0,0), (-1,-1), 4),
        ('LEFTPADDING', (0,0), (-1,-1), 6),
        ('RIGHTPADDING', (0,0), (-1,-1), 6),
    ]))
    story.append(off_table)
    story.append(Spacer(1, 3))

    remarks_clean = (report.officer_remarks or "No officer investigation remarks entered on record.").replace('\n', '<br/>')
    remarks_cell = Paragraph(
        f'<font size="6.5" color="#64748b"><b>OFFICER REMARKS &amp; FINDINGS</b></font><br/>'
        f'<font size="7.5" color="#0f172a">{remarks_clean}</font>',
        style_normal
    )
    remarks_table = Table([[remarks_cell]], colWidths=[527.2])
    remarks_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), colors.HexColor("#f8fafc")),
        ('BOX', (0,0), (-1,-1), 0.75, colors.HexColor("#cbd5e1")),
        ('TOPPADDING', (0,0), (-1,-1), 3),
        ('BOTTOMPADDING', (0,0), (-1,-1), 4),
        ('LEFTPADDING', (0,0), (-1,-1), 6),
        ('RIGHTPADDING', (0,0), (-1,-1), 6),
    ]))
    story.append(remarks_table)
    story.append(Spacer(1, 5))

    # 7. VEHICLE PHOTO & SUPPORTING DOCUMENTS
    story.append(Paragraph('<b>5. EVIDENCE, PHOTOGRAPH &amp; SUPPORTING DOCUMENTS</b>', style_heading))
    img_element = None
    if report.vehicle_image and hasattr(report.vehicle_image, 'path') and os.path.exists(report.vehicle_image.path):
        try:
            with PILImage.open(report.vehicle_image.path) as img:
                iw, ih = img.size
            max_w = 230.0
            max_h = 75.0
            if iw > 0 and ih > 0:
                aspect = ih / float(iw)
                if max_w * aspect <= max_h:
                    rw = max_w
                    rh = max_w * aspect
                else:
                    rh = max_h
                    rw = max_h / aspect
                img_element = RLImage(report.vehicle_image.path, width=rw, height=rh)
        except Exception:
            img_element = None

    if img_element:
        img_box = [
            Paragraph('<font size="6.5" color="#64748b"><b>REGISTERED VEHICLE PHOTOGRAPH</b></font>', style_normal),
            Spacer(1, 2),
            img_element
        ]
    else:
        img_box = [
            Paragraph('<font size="6.5" color="#64748b"><b>REGISTERED VEHICLE PHOTOGRAPH</b></font>', style_normal),
            Spacer(1, 6),
            Paragraph('<font size="7.5" color="#94a3b8">No registered vehicle photograph on file.</font>', style_normal),
            Spacer(1, 6)
        ]

    if report.document:
        doc_name = os.path.basename(report.document.name)
        doc_box = [
            Paragraph('<font size="6.5" color="#64748b"><b>SUPPORTING DOCUMENT INFORMATION</b></font>', style_normal),
            Spacer(1, 2),
            Paragraph(f'<font size="7.5" color="#1e3a8a"><b>📄 Document File:</b> {doc_name}</font>', style_normal),
            Spacer(1, 2),
            Paragraph('<font size="7" color="#166534">✓ Supporting identification/ownership document on official record.</font>', style_normal),
            Spacer(1, 2),
            Paragraph('<font size="6.5" color="#64748b">Electronic copy attached to digital dossier.</font>', style_normal)
        ]
    else:
        doc_box = [
            Paragraph('<font size="6.5" color="#64748b"><b>SUPPORTING DOCUMENT INFORMATION</b></font>', style_normal),
            Spacer(1, 2),
            Paragraph('<font size="7.5" color="#64748b">No supporting documents uploaded for this report.</font>', style_normal),
            Spacer(1, 2),
            Paragraph('<font size="6.5" color="#94a3b8">No external attachment on file.</font>', style_normal)
        ]

    media_table = Table([[img_box, doc_box]], colWidths=[258.6, 268.6])
    media_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), colors.HexColor("#f8fafc")),
        ('BOX', (0,0), (-1,-1), 0.75, colors.HexColor("#cbd5e1")),
        ('INNERGRID', (0,0), (-1,-1), 0.5, colors.HexColor("#e2e8f0")),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('TOPPADDING', (0,0), (-1,-1), 4),
        ('BOTTOMPADDING', (0,0), (-1,-1), 4),
        ('LEFTPADDING', (0,0), (-1,-1), 6),
        ('RIGHTPADDING', (0,0), (-1,-1), 6),
    ]))
    story.append(media_table)
    story.append(Spacer(1, 6))

    # 8. OFFICIAL SIGN-OFF & VERIFICATION BLOCK (Protected from splitting)
    sign_col1 = [
        Spacer(1, 12),
        Paragraph('<font size="7" color="#334155">_______________________________________</font>', style_center),
        Paragraph('<font size="6.5" color="#64748b"><b>INVESTIGATING OFFICER SIGNATURE</b></font>', style_center),
        Paragraph(f'<font size="7" color="#1e293b">{officer_name}</font>', style_center)
    ]

    sign_col2 = [
        Paragraph(
            '<font size="6.5" color="#94a3b8">┌────────────────────┐<br/>'
            '│ &nbsp; &nbsp; <b>OFFICIAL SEAL</b> &nbsp; &nbsp; │<br/>'
            '│ &nbsp; LAW ENFORCEMENT &nbsp;│<br/>'
            '└────────────────────┘</font>',
            style_center
        ),
        Paragraph('<font size="6.5" color="#64748b"><b>VERIFICATION STAMP</b></font>', style_center)
    ]

    today_str = timezone.localtime(timezone.now()).strftime('%b %d, %Y')
    sign_col3 = [
        Spacer(1, 12),
        Paragraph('<font size="7" color="#334155">_______________________________________</font>', style_center),
        Paragraph('<font size="6.5" color="#64748b"><b>DATE OF ENDORSEMENT</b></font>', style_center),
        Paragraph(f'<font size="7" color="#1e293b">{today_str}</font>', style_center)
    ]

    sign_table = Table([[sign_col1, sign_col2, sign_col3]], colWidths=[185, 157.2, 185])
    sign_table.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'BOTTOM'),
        ('LEFTPADDING', (0,0), (-1,-1), 2),
        ('RIGHTPADDING', (0,0), (-1,-1), 2),
        ('TOPPADDING', (0,0), (-1,-1), 0),
        ('BOTTOMPADDING', (0,0), (-1,-1), 0),
    ]))

    footer_p = Paragraph(
        '<font size="6" color="#94a3b8">This document is an electronically authenticated record generated from the '
        'Stolen Vehicle Reporting &amp; Recovery Portal. Any unauthorized alteration or reproduction is strictly prohibited by law.</font>',
        style_center
    )

    story.append(KeepTogether([sign_table, Spacer(1, 4), footer_p]))

    doc.build(story)

    reg_clean = "".join(c for c in report.vehicle.registration_number if c.isalnum() or c in ("-", "_"))
    filename = f"Stolen_Vehicle_Report_{reg_clean}_{report.id}.pdf"
    response = HttpResponse(buffer.getvalue(), content_type="application/pdf")
    disposition = "attachment" if request.GET.get("download") == "1" else "inline"
    response["Content-Disposition"] = f'{disposition}; filename="{filename}"'
    return response


def request_recovery(request, report_id):
    if not request.user.is_authenticated:
        return redirect("login")

    report = StolenVehicleReport.objects.get(
        id=report_id,
        reported_by=request.user
    )

    if report.status == "Verified":
        report.status = "Recovery Requested"
        report.save()

    return redirect("my_reports")

def confirm_recovery(request, report_id):
    if not request.user.is_authenticated:
        return redirect("login")

    if not request.user.groups.filter(name="Officer").exists():
        return redirect("login")

    report = StolenVehicleReport.objects.get(id=report_id)

    if report.status == "Recovery Requested":
        report.status = "Recovered"
        report.assigned_officer = request.user
        report.save()

    return redirect("officer_reports")

def search_vehicle(request):
    result = None
    report_status = None
    registration_number = ""

    if request.method == "POST":
        registration_number = request.POST.get(
            "registration_number", ""
        ).upper().replace(" ", "").replace("-", "")

        reports = StolenVehicleReport.objects.filter(
            vehicle__registration_number=registration_number
        ).select_related("vehicle").order_by("-created_at")

        if reports.exists():
            report = reports.first()
            report_status = report.status

            if report.status in [
                "Pending",
                "Under Verification",
                "Verified",
                "Recovery Requested",
            ]:
                result = "stolen"

            elif report.status == "Recovered":
                result = "recovered"

            elif report.status == "Rejected":
                result = "rejected"

        else:
            result = "not_found"

    return render(
        request,
        "vehicles/search_vehicle.html",
        {
            "result": result,
            "report_status": report_status,
            "registration_number": registration_number,
        },
    )

def admin_reports(request):
    if not request.user.is_authenticated:
        return redirect("login")

    if not request.user.is_superuser:
        return redirect("login")

    reports = StolenVehicleReport.objects.select_related(
        "vehicle",
        "reported_by",
        "assigned_officer"
    ).order_by("-created_at")

    return render(
        request,
        "vehicles/admin_reports.html",
        {"reports": reports},
    )

def admin_report_detail(request, report_id):
    if not request.user.is_authenticated:
        return redirect("login")

    if not request.user.is_superuser:
        return redirect("login")

    report = StolenVehicleReport.objects.select_related(
        "vehicle",
        "reported_by",
        "assigned_officer"
    ).get(id=report_id)

    officers = User.objects.filter(
        groups__name="Officer"
    ).order_by("username")

    if request.method == "POST":
        officer_id = request.POST.get("assigned_officer")

        if officer_id:
            officer = User.objects.get(
                id=officer_id,
                groups__name="Officer"
            )

            report.assigned_officer = officer
            report.save()

        return redirect(
            "admin_report_detail",
            report_id=report.id
        )

    return render(
        request,
        "vehicles/admin_report_detail.html",
        {
            "report": report,
            "officers": officers,
        },
    )


def add_officer(request):
    if not request.user.is_authenticated:
        return redirect("login")

    if not request.user.is_superuser:
        return redirect("login")

    if request.method == "POST":
        username = request.POST.get("username")
        password = request.POST.get("password")

        if username and password:
            if User.objects.filter(username=username).exists():
                return render(
                    request,
                    "vehicles/add_officer.html",
                    {"error": "Username already exists."},
                )

            officer = User.objects.create_user(
                username=username,
                password=password
            )

            officer.is_staff = False
            officer.is_superuser = False
            officer.save()

            officer_group, created = Group.objects.get_or_create(
                name="Officer"
            )

            officer.groups.add(officer_group)

            return redirect("admin_dashboard")

    return render(
        request,
        "vehicles/add_officer.html"
    )

def manage_officers(request):
    if not request.user.is_authenticated:
        return redirect("login")

    if not request.user.is_superuser:
        return redirect("login")

    officers = User.objects.filter(
        groups__name="Officer"
    ).prefetch_related(
        "assigned_reports"
    ).distinct().order_by("username")

    return render(
        request,
        "vehicles/manage_officers.html",
        {"officers": officers},
    )

def toggle_officer(request, officer_id):
    if not request.user.is_authenticated:
        return redirect("login")

    if not request.user.is_superuser:
        return redirect("login")

    officer = User.objects.get(
        id=officer_id,
        groups__name="Officer"
    )

    officer.is_active = not officer.is_active
    officer.save()

    return redirect("manage_officers")

def mark_notifications_read(request):
    if not request.user.is_authenticated:
        return redirect("login")

    Notification.objects.filter(
        user=request.user,
        is_read=False
    ).update(is_read=True)

    return redirect("user_dashboard")

def forgot_password_view(request):

    if request.method == "POST":

        username = request.POST.get("username")
        phone_number = request.POST.get("phone_number")
        new_password = request.POST.get("new_password")
        confirm_password = request.POST.get("confirm_password")

        # Check whether passwords match
        if new_password != confirm_password:

            return render(
                request,
                "vehicles/forgot_password.html",
                {
                    "error": "Passwords do not match."
                }
            )

        # Find the user
        try:

            user = User.objects.get(
                username=username
            )

            profile = UserProfile.objects.get(
                user=user
            )

        except (
            User.DoesNotExist,
            UserProfile.DoesNotExist
        ):

            return render(
                request,
                "vehicles/forgot_password.html",
                {
                    "error": "Invalid username or phone number."
                }
            )

        # Check registered phone number
        if profile.phone_number != phone_number:

            return render(
                request,
                "vehicles/forgot_password.html",
                {
                    "error": "Invalid username or phone number."
                }
            )

        # Change the password
        user.set_password(new_password)
        user.save()

        # Go back to login page
        return redirect("login")

    return render(
        request,
        "vehicles/forgot_password.html"
    )

def add_vehicle(request):

    if not request.user.is_authenticated:
        return redirect("login")

    if request.method == "POST":

        form = VehicleForm(request.POST)

        if form.is_valid():

            vehicle = form.save(commit=False)

            # Assign the vehicle to the logged-in user
            vehicle.owner = request.user

            vehicle.save()

            return redirect("my_vehicles")

    else:

        form = VehicleForm()

    return render(
        request,
        "vehicles/add_vehicle.html",
        {
            "form": form
        }
    )

def my_vehicles(request):

    if not request.user.is_authenticated:
        return redirect("login")

    vehicles = Vehicle.objects.filter(
        owner=request.user
    ).order_by("-id")

    return render(
        request,
        "vehicles/my_vehicles.html",
        {
            "vehicles": vehicles
        }
    )

def vehicle_detail(request, vehicle_id):
    if not request.user.is_authenticated:
        return redirect("login")

    vehicle = get_object_or_404(
        Vehicle,
        id=vehicle_id,
        owner=request.user
    )

    reports = StolenVehicleReport.objects.filter(
        vehicle=vehicle,
        reported_by=request.user
    ).order_by("-created_at")

    return render(
        request,
        "vehicles/vehicle_detail.html",
        {
            "vehicle": vehicle,
            "reports": reports,
        }
    )

def user_profile(request):
    if not request.user.is_authenticated:
        return redirect("login")

    profile, created = UserProfile.objects.get_or_create(
        user=request.user,
        defaults={
            "phone_number": ""
        }
    )

    vehicle_count = Vehicle.objects.filter(
        owner=request.user
    ).count()

    report_count = StolenVehicleReport.objects.filter(
        reported_by=request.user
    ).count()

    return render(
        request,
        "vehicles/user_profile.html",
        {
            "profile": profile,
            "vehicle_count": vehicle_count,
            "report_count": report_count,
        }
    )

def edit_profile(request):
    if not request.user.is_authenticated:
        return redirect("login")

    profile, created = UserProfile.objects.get_or_create(
        user=request.user,
        defaults={
            "phone_number": ""
        }
    )

    if request.method == "POST":

        form = EditProfileForm(
            request.POST,
            user=request.user
        )

        if form.is_valid():

            full_name = form.cleaned_data["full_name"]

            name_parts = full_name.strip().split()

            request.user.first_name = name_parts[0]

            if len(name_parts) > 1:
                request.user.last_name = " ".join(
                    name_parts[1:]
                )
            else:
                request.user.last_name = ""

            request.user.username = form.cleaned_data[
                "username"
            ]

            request.user.email = form.cleaned_data[
                "email"
            ]

            request.user.save()

            profile.phone_number = form.cleaned_data[
                "phone_number"
            ]

            profile.save()

            return redirect("user_profile")

    else:

        full_name = (
            request.user.first_name + " " +
            request.user.last_name
        ).strip()

        form = EditProfileForm(
            initial={
                "full_name": full_name,
                "username": request.user.username,
                "email": request.user.email,
                "phone_number": profile.phone_number,
            },
            user=request.user
        )

    return render(
        request,
        "vehicles/edit_profile.html",
        {
            "form": form
        }
    )

def remove_vehicle(request, vehicle_id):
    if not request.user.is_authenticated:
        return redirect("login")

    if request.method == "POST":

        vehicle = get_object_or_404(
            Vehicle,
            id=vehicle_id,
            owner=request.user
        )

        reports_exist = StolenVehicleReport.objects.filter(
            vehicle=vehicle
        ).exists()

        if reports_exist:
            return redirect("my_vehicles")

        vehicle.delete()

    return redirect("my_vehicles")

def about_view(request):
    return render(
        request,
        "vehicles/about.html"
    )


def contact_view(request):

    if request.method == "POST":

        name = request.POST.get("name", "").strip()
        email = request.POST.get("email", "").strip()
        subject = request.POST.get("subject", "").strip()
        message = request.POST.get("message", "").strip()

        if name and email and subject and message:

            ContactMessage.objects.create(
                name=name,
                email=email,
                subject=subject,
                message=message,
            )

            return render(
                request,
                "vehicles/contact.html",
                {
                    "success": True
                }
            )

        return render(
            request,
            "vehicles/contact.html",
            {
                "error": "Please fill in all fields."
            }
        )

    return render(
        request,
        "vehicles/contact.html"
    )

def reply_contact_message(request, message_id):

    if not request.user.is_authenticated:
        return redirect("login")

    if not request.user.is_superuser:
        return redirect("login")

    message = get_object_or_404(
        ContactMessage,
        id=message_id
    )

    if request.method == "POST":

        reply = request.POST.get(
            "reply",
            ""
        ).strip()

        if not reply:
            messages.error(
                request,
                "Reply message cannot be empty."
            )

            return redirect("admin_dashboard")

        try:

            # Use the Gmail account configured in settings.py
            sender_email = settings.EMAIL_HOST_USER

            print(
                "EMAIL USER:",
                sender_email
            )

            print(
                "EMAIL PASSWORD LOADED:",
                bool(settings.EMAIL_HOST_PASSWORD)
            )

            send_mail(
                subject="Re: " + message.subject,

                message=(
                    f"Hello {message.name},\n\n"
                    f"{reply}\n\n"
                    "Regards,\n"
                    "Stolen Vehicle Reporting "
                    "and Verification Portal"
                ),

                from_email=sender_email,

                recipient_list=[
                    message.email
                ],

                fail_silently=False,
            )

            # Save reply only after successful email
            message.admin_reply = reply

            message.replied_at = timezone.now()

            message.is_read = True

            message.save()

            messages.success(
                request,
                "Reply sent successfully."
            )

            return redirect("admin_dashboard")

        except Exception as error:

            print(
                "EMAIL ERROR:",
                error
            )

            messages.error(
                request,
                "Unable to send the email. "
                "Please check the Gmail configuration."
            )

            return redirect("admin_dashboard")

    return redirect("admin_dashboard")

def officer_profile(request):

    if not request.user.is_authenticated:
        return redirect("login")

    if not request.user.groups.filter(
        name="Officer"
    ).exists():

        return redirect("login")

    profile, created = UserProfile.objects.get_or_create(
        user=request.user,
        defaults={
            "phone_number": ""
        }
    )

    if request.method == "POST":

        form = OfficerProfileForm(
            request.POST,
            user=request.user
        )

        if form.is_valid():

            full_name = form.cleaned_data[
                "full_name"
            ]

            name_parts = full_name.strip().split()

            request.user.first_name = name_parts[0]

            if len(name_parts) > 1:

                request.user.last_name = " ".join(
                    name_parts[1:]
                )

            else:

                request.user.last_name = ""

            request.user.email = form.cleaned_data[
                "email"
            ]

            request.user.save()

            profile.phone_number = form.cleaned_data[
                "phone_number"
            ]

            profile.save()

            return redirect(
                "officer_profile"
            )

    else:

        full_name = (
            request.user.first_name
            + " "
            + request.user.last_name
        ).strip()

        form = OfficerProfileForm(
            initial={
                "full_name": full_name,
                "email": request.user.email,
                "phone_number": profile.phone_number,
            },
            user=request.user
        )

    return render(
        request,
        "vehicles/officer_profile.html",
        {
            "form": form,
            "profile": profile,
        }
    )

def officer_change_password(request):

    if not request.user.is_authenticated:
        return redirect("login")

    if not request.user.groups.filter(
        name="Officer"
    ).exists():

        return redirect("login")

    if request.method == "POST":

        form = OfficerChangePasswordForm(
            request.POST,
            user=request.user
        )

        if form.is_valid():

            new_password = form.cleaned_data[
                "new_password"
            ]

            request.user.set_password(
                new_password
            )

            request.user.save()

            update_session_auth_hash(
                request,
                request.user
            )

            return redirect(
                "officer_profile"
            )

    else:

        form = OfficerChangePasswordForm(
            user=request.user
        )

    return render(
        request,
        "vehicles/officer_change_password.html",
        {
            "form": form
        }
    )

def send_report_message(request, report_id):
    if not request.user.is_authenticated:
        return redirect("login")
    
    report = get_object_or_404(StolenVehicleReport, id=report_id, reported_by=request.user)
    
    if request.method == "POST":
        message_content = request.POST.get("message")
        if message_content:
            ReportMessage.objects.create(
                report=report,
                sender=request.user,
                message=message_content
            )
            # Create notification for the assigned officer if there is one
            if report.assigned_officer:
                Notification.objects.create(
                    user=report.assigned_officer,
                    report=report,
                    message=f"New message from {request.user.username} regarding vehicle {report.vehicle.registration_number}."
                )
    
    referer = request.META.get('HTTP_REFERER')
    if referer:
        return redirect(referer)
>>>>>>> d0afe44a9b289cdeadb6bbb7fb45e9ba7022b1dc
    return redirect("user_dashboard")