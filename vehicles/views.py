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
    return redirect("user_dashboard")