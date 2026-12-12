<<<<<<< HEAD
import tempfile
from django.contrib.auth.models import Group, User
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from .forms import VehicleForm
from .jurisdiction import detect_district_from_boundaries, detect_jurisdiction
from .models import (
    LocationCache,
    Notification,
    PoliceStation,
    ReportAssignmentHistory,
    StolenVehicleReport,
    UserProfile,
    Vehicle,
    VehicleUpdateHistory,
    mask_vehicle_number,
)
from .pdf_utils import generate_fir_pdf


class StolenVehiclePortalEnhancementsTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.officer_group, _ = Group.objects.get_or_create(name="Officer")

        self.owner = User.objects.create_user(
            username="owner1",
            password="Password123!",
            first_name="Aarav",
            last_name="Menon",
            email="aarav@example.com",
        )
        UserProfile.objects.create(user=self.owner, phone_number="9876543210")

        self.other_user = User.objects.create_user(
            username="otheruser",
            password="Password123!",
            first_name="Other",
            last_name="User",
            email="other@example.com",
        )
        UserProfile.objects.create(user=self.other_user, phone_number="9123456780")

        self.officer = User.objects.create_user(
            username="officer1",
            password="Password123!",
            first_name="Vikram",
            last_name="Nair",
            email="officer@example.com",
        )
        self.officer.groups.add(self.officer_group)

        self.admin_user = User.objects.create_superuser(
            username="admin1",
            password="Password123!",
            email="admin@example.com",
        )

        self.vehicle = Vehicle.objects.create(
            owner=self.owner,
            registration_number="KL07AB1234",
            vehicle_type="Car",
            make="MARUTI",
            model="SWIFT",
            color="WHITE",
            year=2022,
            chassis_number="MA3EUA61S0012345",
            engine_number="K12MN98765467890",
        )

    def test_vehicle_number_masking_and_validation(self):
        self.assertEqual(mask_vehicle_number("MA3EUA61S0012345"), "***********12345")
        self.assertEqual(mask_vehicle_number("K12MN98765467890"), "***********67890")
        self.assertEqual(self.vehicle.masked_chassis_number, "***********12345")
        self.assertEqual(self.vehicle.masked_engine_number, "***********67890")
        # Full original values remain intact in DB
        self.vehicle.refresh_from_db()
        self.assertEqual(self.vehicle.chassis_number, "MA3EUA61S0012345")
        self.assertEqual(self.vehicle.engine_number, "K12MN98765467890")

        # Validate 16-character length in VehicleForm
        bad_form = VehicleForm(data={
            "registration_number": "KL07CD5678",
            "vehicle_type": "Car",
            "make": "Hyundai",
            "model": "i20",
            "color": "Blue",
            "year": 2023,
            "chassis_number": "SHORT123",
            "engine_number": "SHORT456",
        })
        self.assertFalse(bad_form.is_valid())
        self.assertIn("chassis_number", bad_form.errors)
        self.assertIn("engine_number", bad_form.errors)

        good_form = VehicleForm(data={
            "registration_number": "KL07CD5678",
            "vehicle_type": "Car",
            "make": "Hyundai",
            "model": "i20",
            "color": "Blue",
            "year": 2023,
            "chassis_number": "ABCDEFGHIJK12345",
            "engine_number": "1234567890167890",
        })
        self.assertTrue(good_form.is_valid(), good_form.errors)

    def test_report_submission_and_parivahan_link(self):
        self.client.login(username="owner1", password="Password123!")

        resp = self.client.get(reverse("report_vehicle"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Don't Know Your Vehicle Details?")
        self.assertContains(resp, "Visit Parivahan Portal")
        self.assertContains(resp, "https://parivahan.gov.in/")
        self.assertContains(resp, 'target="_blank"')

        post_resp = self.client.post(reverse("report_vehicle"), {
            "vehicle_mode": "existing",
            "vehicle_id": self.vehicle.id,
            "theft_date": "2026-12-01",
            "occurrence_time": "10:15 PM",
            "theft_location": "MG ROAD KOCHI",
            "complainant_mobile": "9876543210",
            "complainant_guardian_name": "Rajan Menon",
            "complainant_address": "12 Marine Drive, Kochi",
            "description": "Parked outside office building and found missing at night.",
        })
        self.assertRedirects(post_resp, reverse("my_reports"))

        report = StolenVehicleReport.objects.get(vehicle=self.vehicle)
        self.assertEqual(report.status, "Pending")
        self.assertIsNotNone(report.report_reference_number)
        self.assertTrue(report.report_reference_number.startswith("REF-"))
        self.assertIsNone(report.verification_reference_number)
        self.assertIsNone(report.fir_number)
        self.assertFalse(report.is_fir_confirmed)
        self.assertFalse(report.is_official_fir_available)

        # User pages show masked chassis & engine, and no official FIR download yet
        my_reports_resp = self.client.get(reverse("my_reports"))
        self.assertContains(my_reports_resp, "***********12345")
        self.assertContains(my_reports_resp, "***********67890")
        self.assertNotContains(my_reports_resp, "MA3EUA61S0012345")
        self.assertContains(my_reports_resp, report.report_reference_number)
        self.assertContains(
            my_reports_resp,
            "Your FIR is not yet available. It will be accessible after official registration and verification.",
        )

    def test_verification_fir_confirmation_immutability_and_pdf(self):
        report = StolenVehicleReport.objects.create(
            vehicle=self.vehicle,
            reported_by=self.owner,
            assigned_officer=self.officer,
            theft_date="2026-12-01",
            theft_location="MG ROAD KOCHI",
            description="Vehicle stolen from parking bay.",
        )

        # Pending report PDF blocked for owner
        self.client.login(username="owner1", password="Password123!")
        blocked_pdf = self.client.get(reverse("download_fir_pdf", args=[report.id]))
        self.assertEqual(blocked_pdf.status_code, 403)

        # Officer verifies WITHOUT official FIR yet -> gets Verification Reference Number only
        self.client.login(username="officer1", password="Password123!")
        self.client.post(reverse("officer_report_detail", args=[report.id]), {
            "status": "Verified",
            "officer_remarks": "Initial verification complete.",
            "district": "Ernakulam",
            "police_station": "Central PS",
        })
        report.refresh_from_db()
        self.assertEqual(report.status, "Verified")
        self.assertIsNotNone(report.verification_reference_number)
        self.assertTrue(report.verification_reference_number.startswith("VER-"))
        self.assertFalse(report.is_fir_confirmed)
        self.assertIsNone(report.fir_number)

        # Owner still cannot download official FIR PDF until police FIR is confirmed
        self.client.login(username="owner1", password="Password123!")
        self.assertEqual(self.client.get(reverse("download_fir_pdf", args=[report.id])).status_code, 403)

        # Officer enters Official FIR Number and confirms registration + adds investigation notes
        self.client.login(username="officer1", password="Password123!")
        self.client.post(reverse("officer_report_detail", args=[report.id]), {
            "status": "Verified",
            "fir_number": "FIR/2026/00991",
            "confirm_fir": "on",
            "district": "Ernakulam",
            "police_station": "Central PS",
            "acts_and_sections": "BNS Section 303(2)",
            "occurrence_time": "10:15 PM",
            "complainant_guardian_name": "Rajan Menon",
            "complainant_address": "12 Marine Drive, Kochi",
            "accused_details": "Unknown",
            "officer_remarks": "FIR registered at station.",
            "additional_fir_notes": "CCTV footage from Gate 2 collected for analysis.",
        })
        report.refresh_from_db()
        self.assertTrue(report.is_fir_confirmed)
        self.assertEqual(report.fir_number, "FIR/2026/00991")
        self.assertIsNotNone(report.fir_registered_at)
        self.assertTrue(report.is_official_fir_available)

        # Notification created for user
        self.assertTrue(
            Notification.objects.filter(
                user=self.owner, report=report, message__icontains="FIR/2026/00991"
            ).exists()
        )

        # Attempting to alter already-confirmed FIR number must fail and preserve original
        self.client.post(reverse("officer_report_detail", args=[report.id]), {
            "status": "Verified",
            "fir_number": "FIR/2026/99999",
            "officer_remarks": "Attempted overwrite.",
        })
        report.refresh_from_db()
        self.assertEqual(report.fir_number, "FIR/2026/00991")

        # Duplicate FIR number on second report must be rejected
        vehicle2 = Vehicle.objects.create(
            owner=self.owner,
            registration_number="KL07EF9999",
            vehicle_type="Bike",
            make="HONDA",
            model="ACTIVA",
            color="BLACK",
            year=2024,
            chassis_number="ME4JF502J0054321",
            engine_number="JF50E80123454321",
        )
        report2 = StolenVehicleReport.objects.create(
            vehicle=vehicle2,
            reported_by=self.owner,
            assigned_officer=self.officer,
            theft_date="2026-12-02",
            theft_location="EDAPPALLY",
            description="Scooter stolen.",
        )
        self.client.post(reverse("officer_report_detail", args=[report2.id]), {
            "status": "Verified",
            "fir_number": "FIR/2026/00991",
            "confirm_fir": "on",
        })
        report2.refresh_from_db()
        self.assertFalse(report2.is_fir_confirmed)
        self.assertIsNone(report2.fir_number)

        # Owner can now download FIR PDF and view user_report_detail
        self.client.login(username="owner1", password="Password123!")
        detail_resp = self.client.get(reverse("user_report_detail", args=[report.id]))
        self.assertEqual(detail_resp.status_code, 200)
        self.assertContains(detail_resp, "FIR/2026/00991")
        self.assertContains(detail_resp, "Download FIR PDF")
        self.assertContains(detail_resp, "***********12345")

        pdf_resp = self.client.get(reverse("download_fir_pdf", args=[report.id]))
        self.assertEqual(pdf_resp.status_code, 200)
        self.assertEqual(pdf_resp["Content-Type"], "application/pdf")
        self.assertTrue(pdf_resp.content.startswith(b"%PDF-"))

        # Other user cannot view or download owner's report/FIR (IDOR protection)
        self.client.login(username="otheruser", password="Password123!")
        self.assertEqual(self.client.get(reverse("user_report_detail", args=[report.id])).status_code, 404)
        self.assertEqual(self.client.get(reverse("download_fir_pdf", args=[report.id])).status_code, 403)
        self.assertEqual(self.client.get(reverse("officer_report_detail", args=[report.id])).status_code, 302)
        self.assertEqual(self.client.get(reverse("admin_report_detail", args=[report.id])).status_code, 302)

    def test_admin_permissions_and_multipage_fir_pdf_overflow(self):
        report = StolenVehicleReport.objects.create(
            vehicle=self.vehicle,
            reported_by=self.owner,
            theft_date="2026-12-01",
            theft_location="MG ROAD KOCHI",
            description="Car missing from parking lot.",
        )

        # Admin assigns officer and confirms official FIR
        self.client.login(username="admin1", password="Password123!")
        self.client.post(reverse("admin_report_detail", args=[report.id]), {
            "action": "assign_officer",
            "assigned_officer": self.officer.id,
        })
        report.refresh_from_db()
        self.assertEqual(report.assigned_officer, self.officer)

        long_notes = "\n".join(
            [f"Investigation entry #{i}: Checked toll plaza ANPR records and nearby CCTV." for i in range(1, 35)]
        )
        self.client.post(reverse("admin_report_detail", args=[report.id]), {
            "action": "update_fir",
            "status": "Verified",
            "fir_number": "FIR/2026/00777",
            "confirm_fir": "on",
            "district": "Ernakulam",
            "police_station": "North PS",
            "additional_fir_notes": long_notes,
        })
        report.refresh_from_db()
        self.assertTrue(report.is_fir_confirmed)
        self.assertEqual(report.fir_number, "FIR/2026/00777")

        # Officer/Admin PDF endpoint works and generates multi-page PDF for long notes
        pdf_resp = self.client.get(reverse("officer_report_pdf", args=[report.id]) + "?download=1")
        self.assertEqual(pdf_resp.status_code, 200)
        self.assertEqual(pdf_resp["Content-Type"], "application/pdf")
        self.assertGreaterEqual(pdf_resp.content.count(b"/Type /Page"), 2)

    def test_existing_features_and_search_work(self):
        StolenVehicleReport.objects.create(
            vehicle=self.vehicle,
            reported_by=self.owner,
            theft_date="2026-12-01",
            theft_location="KOCHI",
            description="Stolen car",
            status="Verified",
        )
        self.assertEqual(self.client.get(reverse("home")).status_code, 200)
        search_resp = self.client.post(reverse("search_vehicle"), {"registration_number": "KL07AB1234"})
        self.assertEqual(search_resp.status_code, 200)
        self.assertContains(search_resp, "Verified")


class JurisdictionAndAutoAssignmentTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.officer_group, _ = Group.objects.get_or_create(name="Officer")

        self.owner = User.objects.create_user(
            username="j_owner",
            password="Password123!",
            first_name="Meera",
            last_name="K",
            email="meera@example.com",
        )
        UserProfile.objects.create(user=self.owner, phone_number="9876500001")

        self.admin_user = User.objects.create_superuser(
            username="j_admin",
            password="Password123!",
            email="jadmin@example.com",
        )

        self.vehicle = Vehicle.objects.create(
            owner=self.owner,
            registration_number="KL58XY1234",
            vehicle_type="Car",
            make="MARUTI",
            model="BALENO",
            color="BLUE",
            year=2023,
            chassis_number="MA3TESTCHASSIS01",
            engine_number="K12TESTENGINE001",
        )

        # Station A: closer centroid to (11.7480, 75.4929) is NOT containing it
        # Point (11.7480, 75.4929) is Thalassery, Kannur.
        # Station B boundary actually encloses (11.7480, 75.4929) even though its eastern tail shifts its centroid farther!
        # Disable seeded KL-KP-1299 polygon in this synthetic unit test so custom test polygon self.station_b owns (11.7480, 75.4929)
        PoliceStation.objects.filter(station_code="KL-KP-1299").update(jurisdiction_geojson=None, jurisdiction_villages=[])
        self.station_a, _ = PoliceStation.objects.update_or_create(
            state="Kerala",
            district="Kannur",
            name="Dharmadam Police Station",
            defaults={
                "station_code": "KL-KNR-DHM",
                "jurisdiction_geojson": {
                    "type": "Polygon",
                    "coordinates": [[
                        [75.4500, 11.7600],
                        [75.4850, 11.7600],
                        [75.4850, 11.7900],
                        [75.4500, 11.7900],
                        [75.4500, 11.7600],
                    ]],
                },
            },
        )

        self.station_b, _ = PoliceStation.objects.update_or_create(
            state="Kerala",
            district="Kannur",
            name="Thalassery Police Station",
            defaults={
                "station_code": "KL-KNR-TSY",
                "jurisdiction_geojson": {
                    "type": "Polygon",
                    "coordinates": [[
                        [75.4850, 11.7300],
                        [75.5800, 11.7300],
                        [75.5800, 11.7580],
                        [75.4850, 11.7580],
                        [75.4850, 11.7300],
                    ]],
                },
            },
        )

        self.station_empty, _ = PoliceStation.objects.update_or_create(
            state="Kerala",
            district="Ernakulam",
            name="Ernakulam North Police Station",
            defaults={
                "station_code": "KL-EKM-NTH",
                "jurisdiction_geojson": {
                    "type": "Polygon",
                    "coordinates": [[
                        [76.2500, 9.9600],
                        [76.3100, 9.9600],
                        [76.3100, 10.0100],
                        [76.2500, 10.0100],
                        [76.2500, 9.9600],
                    ]],
                },
            },
        )

        # Officers at Station B (2 active available, 1 inactive, 1 unavailable)
        self.off_b1 = User.objects.create_user(username="tsy_off1", password="Password123!")
        self.off_b1.groups.add(self.officer_group)
        UserProfile.objects.create(
            user=self.off_b1, phone_number="9000000001", police_station=self.station_b, is_available_for_assignment=True
        )

        self.off_b2 = User.objects.create_user(username="tsy_off2", password="Password123!")
        self.off_b2.groups.add(self.officer_group)
        UserProfile.objects.create(
            user=self.off_b2, phone_number="9000000002", police_station=self.station_b, is_available_for_assignment=True
        )

        self.off_inactive = User.objects.create_user(username="tsy_inactive", password="Password123!", is_active=False)
        self.off_inactive.groups.add(self.officer_group)
        UserProfile.objects.create(
            user=self.off_inactive, phone_number="9000000003", police_station=self.station_b, is_available_for_assignment=True
        )

        self.off_unavail = User.objects.create_user(username="tsy_unavail", password="Password123!")
        self.off_unavail.groups.add(self.officer_group)
        UserProfile.objects.create(
            user=self.off_unavail, phone_number="9000000004", police_station=self.station_b, is_available_for_assignment=False
        )

        # Officer at unrelated Station A
        self.off_a = User.objects.create_user(username="dhm_off1", password="Password123!")
        self.off_a.groups.add(self.officer_group)
        UserProfile.objects.create(
            user=self.off_a, phone_number="9000000005", police_station=self.station_a, is_available_for_assignment=True
        )

        # Supervisor at Station B
        self.sup_b = User.objects.create_user(username="tsy_sup", password="Password123!")
        self.sup_b.groups.add(self.officer_group)
        UserProfile.objects.create(
            user=self.sup_b,
            phone_number="9000000006",
            police_station=self.station_b,
            is_available_for_assignment=False,
            is_supervisor=True,
        )

    def test_kerala_district_boundary_detection_and_station_jurisdiction(self):
        # Verify real OpenDataKerala district boundary polygons
        self.assertEqual(detect_district_from_boundaries(11.7480, 75.4929), ("Kerala", "Kannur"))
        self.assertEqual(detect_district_from_boundaries(9.9800, 76.2800), ("Kerala", "Ernakulam"))
        self.assertEqual(detect_district_from_boundaries(8.5241, 76.9366), ("Kerala", "Thiruvananthapuram"))

        # API requires login
        self.assertEqual(self.client.get(reverse("detect_jurisdiction_api")).status_code, 401)

        # Authenticated API returns boundary-matched station (Station B, NOT Station A)
        self.client.login(username="j_owner", password="Password123!")
        api_resp = self.client.get(reverse("detect_jurisdiction_api"), {"lat": "11.7480", "lng": "75.4929"})
        self.assertEqual(api_resp.status_code, 200)
        data = api_resp.json()
        self.assertEqual(data["state"], "Kerala")
        self.assertEqual(data["district"], "Kannur")
        self.assertTrue(data["police_station_found"])
        self.assertEqual(data["police_station"], "Thalassery Police Station")

        # Location outside all station boundaries -> exact district-filtered fallback + unavailable notice
        outside_resp = self.client.get(reverse("detect_jurisdiction_api"), {"lat": "8.5241", "lng": "76.9366"})
        outside_data = outside_resp.json()
        self.assertEqual(outside_data["district"], "Thiruvananthapuram")
        self.assertFalse(outside_data["police_station_found"])
        self.assertEqual(outside_data["jurisdiction_status"], "boundary_unavailable")
        self.assertIn("Automatic police station jurisdiction detection is unavailable", outside_data["message"])
        self.assertGreater(len(outside_data["available_stations"]), 0)
        self.assertTrue(
            all(st["district"] == "Thiruvananthapuram" for st in outside_data["available_stations"])
        )

        # Verify LocationCache populated
        self.assertTrue(LocationCache.objects.filter(cache_key="latlng:11.7480,75.4929").exists())

    def test_auto_assignment_fair_workload_round_robin_permissions_and_reassignment(self):
        self.client.login(username="j_owner", password="Password123!")

        # Submit Report 1 at Thalassery coordinates -> assigns to off_b1
        self.client.post(reverse("report_vehicle"), {
            "vehicle_mode": "existing",
            "vehicle_id": self.vehicle.id,
            "theft_date": "2026-12-01",
            "theft_location": "LOGANS ROAD THALASSERY",
            "complainant_mobile": "9876500001",
            "latitude": "11.7480",
            "longitude": "75.4929",
            "description": "Stolen near market.",
            "assigned_officer": self.off_a.id,  # User attempt to pick officer must be ignored
        })
        r1 = StolenVehicleReport.objects.order_by("-id").first()
        self.assertEqual(r1.detected_district, "Kannur")
        self.assertEqual(r1.district, "Kannur")
        self.assertEqual(r1.police_station, "Thalassery Police Station")
        self.assertEqual(r1.assigned_police_station, self.station_b)
        self.assertEqual(r1.assigned_officer, self.off_b1)
        self.assertEqual(r1.assignment_status, "Assigned")
        self.assertIsNotNone(r1.assigned_at)
        self.assertTrue(
            ReportAssignmentHistory.objects.filter(report=r1, assigned_officer=self.off_b1, assignment_type="Automatic").exists()
        )
        # Notifications sent to officer & owner
        self.assertTrue(Notification.objects.filter(user=self.off_b1, report=r1).exists())
        self.assertTrue(Notification.objects.filter(user=self.owner, report=r1, message__icontains="Thalassery Police Station").exists())

        # Submit Report 2 -> off_b1 has workload 1, off_b2 has workload 0 -> assigns to off_b2
        self.client.post(reverse("report_vehicle"), {
            "vehicle_mode": "existing",
            "vehicle_id": self.vehicle.id,
            "theft_date": "2026-12-02",
            "theft_location": "MAIN ROAD THALASSERY",
            "complainant_mobile": "9876500001",
            "latitude": "11.7490",
            "longitude": "75.4950",
            "description": "Second incident.",
        })
        r2 = StolenVehicleReport.objects.order_by("-id").first()
        self.assertEqual(r2.assigned_officer, self.off_b2)

        # Submit Report 3 -> both off_b1 & off_b2 have workload 1; off_b1 has older last_assigned_at -> round-robin assigns to off_b1
        self.client.post(reverse("report_vehicle"), {
            "vehicle_mode": "existing",
            "vehicle_id": self.vehicle.id,
            "theft_date": "2026-12-03",
            "theft_location": "BUS STAND THALASSERY",
            "complainant_mobile": "9876500001",
            "latitude": "11.7470",
            "longitude": "75.4930",
            "description": "Third incident.",
        })
        r3 = StolenVehicleReport.objects.order_by("-id").first()
        self.assertEqual(r3.assigned_officer, self.off_b1)

        # Station-based access control: Station A (dhm_off1) CANNOT access Station B's report r1
        self.client.login(username="dhm_off1", password="Password123!")
        self.assertEqual(self.client.get(reverse("officer_report_detail", args=[r1.id])).status_code, 403)
        self.assertEqual(self.client.get(reverse("officer_report_pdf", args=[r1.id])).status_code, 403)
        dhm_dash = self.client.get(reverse("officer_dashboard"))
        self.assertNotContains(dhm_dash, r1.report_reference_number)

        # Station B account CAN see Station B reports on Police Station Dashboard & detail
        self.client.login(username="tsy_off2", password="Password123!")
        dash_resp = self.client.get(reverse("officer_dashboard"))
        self.assertContains(dash_resp, r2.report_reference_number)
        self.assertContains(dash_resp, r1.report_reference_number)

        # Supervisor at Station B CAN access r1
        self.client.login(username="tsy_sup", password="Password123!")
        self.assertEqual(self.client.get(reverse("officer_report_detail", args=[r1.id])).status_code, 200)

        # Admin manual reassignment recorded in history
        self.client.login(username="j_admin", password="Password123!")
        self.client.post(reverse("admin_report_detail", args=[r1.id]), {
            "action": "assign_officer",
            "assigned_officer": self.off_b2.id,
            "assigned_police_station": self.station_b.id,
            "reassignment_reason": "Balancing field shift coverage",
        })
        r1.refresh_from_db()
        self.assertEqual(r1.assigned_officer, self.off_b2)
        self.assertEqual(r1.assignment_status, "Reassigned")
        self.assertTrue(
            ReportAssignmentHistory.objects.filter(
                report=r1,
                previous_officer=self.off_b1,
                assigned_officer=self.off_b2,
                assigned_by=self.admin_user,
                assignment_type="Reassignment",
                reason="Balancing field shift coverage",
            ).exists()
        )

        # Check PDF bytes include valid structure and auto-detected district/station
        pdf_bytes = generate_fir_pdf(r1, is_official_copy=False)
        self.assertTrue(pdf_bytes.startswith(b"%PDF-"))

    def test_no_eligible_officer_queues_for_admin_and_notifies_admin(self):
        self.client.login(username="j_owner", password="Password123!")
        # Ernakulam North PS has zero registered officers
        self.client.post(reverse("report_vehicle"), {
            "vehicle_mode": "existing",
            "vehicle_id": self.vehicle.id,
            "theft_date": "2026-12-04",
            "theft_location": "ERNAKULAM NORTH",
            "complainant_mobile": "9876500001",
            "latitude": "9.9850",
            "longitude": "76.2800",
            "description": "Parked near railway station.",
        })
        r_unassigned = StolenVehicleReport.objects.order_by("-id").first()
        self.assertEqual(r_unassigned.district, "Ernakulam")
        self.assertEqual(r_unassigned.police_station, "Ernakulam North Police Station")
        self.assertIsNone(r_unassigned.assigned_officer)
        self.assertEqual(r_unassigned.assignment_status, "Awaiting Officer Assignment")
        self.assertTrue(
            Notification.objects.filter(user=self.admin_user, report=r_unassigned).exists()
        )

        # Admin dashboard displays unassigned queue
        self.client.login(username="j_admin", password="Password123!")
        admin_dash = self.client.get(reverse("admin_dashboard"))
        self.assertContains(admin_dash, r_unassigned.report_reference_number)
        self.assertContains(admin_dash, "Ernakulam North Police Station")


class OptionalChassisEngineReportingTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.officer_group, _ = Group.objects.get_or_create(name="Officer")

        self.owner = User.objects.create_user(
            username="opt_owner",
            password="Password123!",
            first_name="Kiran",
            last_name="Das",
            email="kiran@example.com",
        )
        UserProfile.objects.create(user=self.owner, phone_number="9876511111")

        # Disable seeded KL-KP-1299 polygon in this synthetic unit test so synthetic Thalassery Town Station owns (11.7480, 75.4929)
        PoliceStation.objects.filter(station_code="KL-KP-1299").update(jurisdiction_geojson=None, jurisdiction_villages=[])
        self.station = PoliceStation.objects.create(
            state="Kerala",
            district="Kannur",
            name="Thalassery Town Station",
            jurisdiction_geojson={
                "type": "Polygon",
                "coordinates": [[
                    [75.4850, 11.7300],
                    [75.5800, 11.7300],
                    [75.5800, 11.7580],
                    [75.4850, 11.7580],
                    [75.4850, 11.7300],
                ]],
            },
        )

        self.officer = User.objects.create_user(username="opt_officer", password="Password123!")
        self.officer.groups.add(self.officer_group)
        UserProfile.objects.create(
            user=self.officer, phone_number="9000011111", police_station=self.station, is_available_for_assignment=True
        )

    def _extract_pdf_streams_text(self, pdf_bytes):
        import base64, re, zlib
        chunks = []
        for match in re.finditer(rb"stream\r?\n(.*?)endstream", pdf_bytes, re.S):
            raw = match.group(1).strip(b"\r\n")
            data = raw
            if data.endswith(b"~>"):
                data = base64.a85decode(data, adobe=True)
            try:
                decompressed = zlib.decompress(data).decode("latin-1", "replace")
            except Exception:
                decompressed = data.decode("latin-1", "replace")
            strings = re.findall(r"\((.*?)\)\s*Tj", decompressed)
            chunks.append(" ".join(strings) if strings else decompressed)
        return re.sub(r"\s+", " ", " ".join(chunks))

    def test_minimal_report_without_chassis_engine_and_officer_audit_update(self):
        self.client.login(username="opt_owner", password="Password123!")

        # Page contains "I don't know" checkboxes
        page = self.client.get(reverse("report_vehicle"))
        self.assertContains(page, "I don't know my chassis number.")
        self.assertContains(page, "I don't know my engine number.")

        # Submit Report 1 using ONLY registration number, colour, theft date, location, description
        resp1 = self.client.post(reverse("report_vehicle"), {
            "vehicle_mode": "manual",
            "registration_number": "KL58MM1111",
            "color": "Silver",
            "dont_know_chassis": "on",
            "dont_know_engine": "on",
            "complainant_mobile": "9876511111",
            "theft_date": "2026-12-05",
            "theft_location": "THALASSERY TOWN",
            "latitude": "11.7480",
            "longitude": "75.4929",
            "description": "Vehicle parked outside railway gate.",
        })
        self.assertRedirects(resp1, reverse("my_reports"))

        # Submit Report 2 also without chassis/engine (verifies NULL uniqueness allows multiple blank records!)
        resp2 = self.client.post(reverse("report_vehicle"), {
            "vehicle_mode": "manual",
            "registration_number": "KL58MM2222",
            "color": "Red",
            "complainant_mobile": "9876511111",
            "theft_date": "2026-12-05",
            "theft_location": "THALASSERY MARKET",
            "latitude": "11.7480",
            "longitude": "75.4929",
            "description": "Second vehicle without chassis/engine.",
        })
        self.assertRedirects(resp2, reverse("my_reports"))

        v1 = Vehicle.objects.get(registration_number="KL58MM1111")
        v2 = Vehicle.objects.get(registration_number="KL58MM2222")
        self.assertIsNone(v1.chassis_number)
        self.assertIsNone(v1.engine_number)
        self.assertIsNone(v2.chassis_number)
        self.assertIsNone(v2.engine_number)

        r1 = StolenVehicleReport.objects.get(vehicle=v1)
        self.assertEqual(r1.assigned_officer, self.officer)

        # Lookup API returns user's saved vehicle details
        lookup_resp = self.client.get(reverse("lookup_vehicle_api"), {"registration_number": "KL58MM1111"})
        self.assertEqual(lookup_resp.status_code, 200)
        self.assertTrue(lookup_resp.json()["found"])
        self.assertEqual(lookup_resp.json()["vehicle"]["color"], "SILVER")

        # FIR PDF before officer update shows "Chassis Number: Not Provided" and "Engine Number: Not Provided"
        pdf_before = generate_fir_pdf(r1, is_official_copy=False)
        pdf_text_before = self._extract_pdf_streams_text(pdf_before)
        self.assertIn("Chassis Number: Not Provided", pdf_text_before)
        self.assertIn("Engine Number: Not Provided", pdf_text_before)

        # Officer dashboard & detail display "Not Provided by Complainant"
        self.client.login(username="opt_officer", password="Password123!")
        off_detail = self.client.get(reverse("officer_report_detail", args=[r1.id]))
        self.assertEqual(off_detail.status_code, 200)
        self.assertContains(off_detail, "Not Provided by Complainant")

        # Officer updates missing make, model, year, chassis, engine -> logs audit history
        self.client.post(reverse("officer_report_detail", args=[r1.id]), {
            "action": "update_vehicle",
            "vehicle_make": "HONDA",
            "vehicle_model": "ACTIVA",
            "vehicle_type": "Bike",
            "vehicle_color": "SILVER",
            "vehicle_year": "2023",
            "vehicle_chassis_number": "ME4JF502J0054321",
            "vehicle_engine_number": "JF50E80123409876",
            "vehicle_audit_note": "Verified via Parivahan / RTO RC record",
        })
        v1.refresh_from_db()
        self.assertEqual(v1.make, "HONDA")
        self.assertEqual(v1.model, "ACTIVA")
        self.assertEqual(v1.year, 2023)
        self.assertEqual(v1.chassis_number, "ME4JF502J0054321")
        self.assertEqual(v1.engine_number, "JF50E80123409876")
        self.assertTrue(
            VehicleUpdateHistory.objects.filter(
                vehicle=v1, report=r1, updated_by=self.officer, field_name="chassis_number"
            ).exists()
        )
        self.assertTrue(
            VehicleUpdateHistory.objects.filter(
                vehicle=v1, report=r1, updated_by=self.officer, field_name="engine_number"
            ).exists()
        )

        # Confirm official FIR and verify PDF now shows masked verified chassis & engine numbers
        self.client.post(reverse("officer_report_detail", args=[r1.id]), {
            "action": "update_fir",
            "status": "Verified",
            "fir_number": "FIR/2026/00555",
            "confirm_fir": "on",
            "district": "Kannur",
            "police_station": "Thalassery Town Station",
        })
        r1.refresh_from_db()
        pdf_after = generate_fir_pdf(r1, is_official_copy=True)
        pdf_text_after = self._extract_pdf_streams_text(pdf_after)
        self.assertIn("***********54321", pdf_text_after)
        self.assertIn("***********09876", pdf_text_after)
        self.assertNotIn("ME4JF502J0054321", pdf_text_after)
        self.assertNotIn("JF50E80123409876", pdf_text_after)

    def test_complete_vehicle_report_still_works(self):
        self.client.login(username="opt_owner", password="Password123!")
        resp = self.client.post(reverse("report_vehicle"), {
            "vehicle_mode": "manual",
            "registration_number": "KL58CC9999",
            "vehicle_type": "Car",
            "make": "MARUTI",
            "model": "SWIFT",
            "color": "WHITE",
            "year": "2024",
            "chassis_number": "MA3COMPLETE00111",
            "engine_number": "K12COMPLETE00222",
            "complainant_mobile": "9876511111",
            "theft_date": "2026-12-05",
            "theft_location": "THALASSERY BUS STAND",
            "latitude": "11.7480",
            "longitude": "75.4929",
            "description": "Complete vehicle report test.",
        })
        self.assertRedirects(resp, reverse("my_reports"))
        v = Vehicle.objects.get(registration_number="KL58CC9999")
        self.assertEqual(v.chassis_number, "MA3COMPLETE00111")
        self.assertEqual(v.engine_number, "K12COMPLETE00222")
        self.assertEqual(v.masked_chassis_number, "***********00111")
        self.assertEqual(v.masked_engine_number, "***********00222")

    def test_multi_location_kerala_stations_and_fallback_confirmation_workflow(self):
        from .jurisdiction import normalize_district_name

        # 1. Seeded Kerala Police dataset covers all 14 Kerala districts + alias normalization
        self.assertEqual(normalize_district_name("Kannur City"), "Kannur")
        self.assertEqual(normalize_district_name("Ernakulam Rural"), "Ernakulam")
        self.assertEqual(normalize_district_name("Malapuram"), "Malappuram")
        self.assertEqual(normalize_district_name("Kasargod"), "Kasaragod")
        self.assertGreaterEqual(PoliceStation.objects.filter(state="Kerala", is_active=True).count(), 500)
        for dist in ("Thiruvananthapuram", "Kollam", "Ernakulam", "Thrissur", "Kozhikode", "Kannur", "Wayanad", "Kasaragod"):
            self.assertTrue(
                PoliceStation.objects.filter(state="Kerala", district=dist, is_active=True).exists(),
                f"Expected seeded police stations in {dist}",
            )

        # 2. Multi-location Kerala coordinates detect District + restrict fallback dropdown to detected district
        self.client.login(username="opt_owner", password="Password123!")
        samples = [
            ("Kozhikode", 11.2588, 75.7804),
            ("Kottayam", 9.5916, 76.5222),
            ("Palakkad", 10.7867, 76.6548),
        ]
        for expected_dist, lat, lng in samples:
            res = self.client.get(reverse("detect_jurisdiction_api"), {"lat": str(lat), "lng": str(lng)})
            self.assertEqual(res.status_code, 200)
            payload = res.json()
            self.assertEqual(payload["state"], "Kerala")
            self.assertEqual(payload["district"], expected_dist)
            self.assertFalse(payload["police_station_found"])
            self.assertEqual(payload["jurisdiction_status"], "boundary_unavailable")
            self.assertGreater(len(payload["available_stations"]), 0)
            self.assertTrue(
                all(st["district"] == expected_dist for st in payload["available_stations"]),
                f"Fallback stations for {expected_dist} leaked another district",
            )

        # 3. Changing coordinates to covered boundary station auto-populates & clears pending confirmation
        r_boundary = self.client.post(reverse("report_vehicle"), {
            "vehicle_mode": "manual",
            "registration_number": "KL11XX0001",
            "vehicle_type": "Car",
            "make": "TATA",
            "model": "NEXON",
            "color": "BLUE",
            "year": "2024",
            "dont_know_chassis": "on",
            "dont_know_engine": "on",
            "complainant_mobile": "9876511111",
            "theft_date": "2026-12-06",
            "theft_location": "THALASSERY FORT",
            "latitude": "11.7480",
            "longitude": "75.4929",
            "description": "Inside Thalassery boundary polygon.",
        })
        self.assertRedirects(r_boundary, reverse("my_reports"))
        boundary_report = StolenVehicleReport.objects.filter(vehicle__registration_number="KL11XX0001").first()
        self.assertEqual(boundary_report.district, "Kannur")
        self.assertEqual(boundary_report.police_station, "Thalassery Town Station")
        self.assertFalse(boundary_report.police_station_pending_confirmation)

        # 4. Location in Kozhikode with NO jurisdiction polygon -> submission allowed, marked pending officer confirmation
        kozhikode_ps = PoliceStation.objects.filter(district="Kozhikode", is_active=True).first()
        r_fallback = self.client.post(reverse("report_vehicle"), {
            "vehicle_mode": "manual",
            "registration_number": "KL11XX0002",
            "vehicle_type": "Bike",
            "make": "YAMAHA",
            "model": "FZ",
            "color": "BLACK",
            "year": "2023",
            "dont_know_chassis": "on",
            "dont_know_engine": "on",
            "complainant_mobile": "9876511111",
            "theft_date": "2026-12-06",
            "theft_location": "SM STREET KOZHIKODE",
            "latitude": "11.2588",
            "longitude": "75.7804",
            "police_station_id": str(kozhikode_ps.id),
            "description": "Stolen in Kozhikode where polygon boundary is unavailable.",
        })
        self.assertRedirects(r_fallback, reverse("my_reports"))
        fb_report = StolenVehicleReport.objects.filter(vehicle__registration_number="KL11XX0002").first()
        self.assertEqual(fb_report.district, "Kozhikode")
        self.assertEqual(fb_report.assigned_police_station, kozhikode_ps)
        self.assertTrue(fb_report.police_station_pending_confirmation)

        # Kannur station account (opt_officer) cannot access Kozhikode report -> 403 Forbidden
        self.client.login(username="opt_officer", password="Password123!")
        self.assertEqual(self.client.get(reverse("officer_report_detail", args=[fb_report.id])).status_code, 403)

        # Designated Kozhikode Police Station account confirms jurisdiction -> clears pending confirmation flag
        kozhikode_acc = User.objects.create_user(username="ps_kozhikode_test", password="Password123!")
        kozhikode_acc.groups.add(self.officer_group)
        UserProfile.objects.create(user=kozhikode_acc, phone_number="9497904444", police_station=kozhikode_ps)
        self.client.login(username="ps_kozhikode_test", password="Password123!")
        self.client.post(reverse("officer_report_detail", args=[fb_report.id]), {
            "action": "update_fir",
            "status": "Under Verification",
            "district": "Kozhikode",
            "police_station": kozhikode_ps.name,
            "officer_remarks": "Confirmed station jurisdiction.",
        })
        fb_report.refresh_from_db()
        self.assertFalse(fb_report.police_station_pending_confirmation)


class StationOfficerAndComplainantWorkflowTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.officer_group, _ = Group.objects.get_or_create(name="Officer")

        self.admin = User.objects.create_superuser(
            username="station_admin",
            password="Password123!",
            email="admin@police.local",
        )

        self.complainant = User.objects.create_user(
            username="comp_user",
            password="Password123!",
            first_name="Meera",
            last_name="Krishnan",
            email="meera@example.com",
        )
        UserProfile.objects.create(user=self.complainant, phone_number="9876543210")

        # Existing legacy officer preserved with original credentials and no station yet
        self.legacy_officer = User.objects.create_user(
            username="legacy_off1",
            password="OldPassword!99",
            first_name="Legacy",
            last_name="Officer",
        )
        self.legacy_officer.groups.add(self.officer_group)
        UserProfile.objects.create(user=self.legacy_officer, phone_number="9111111111")

        # Pick two seeded stations or create isolated test stations with boundaries
        self.ps_one, _ = PoliceStation.objects.update_or_create(
            state="Kerala",
            district="Palakkad",
            name="Test Boundary Station One",
            defaults={
                "station_code": "TST-PKD-01",
                "jurisdiction_geojson": {
                    "type": "Polygon",
                    "coordinates": [[
                        [76.6400, 10.7700],
                        [76.6700, 10.7700],
                        [76.6700, 10.8000],
                        [76.6400, 10.8000],
                        [76.6400, 10.7700],
                    ]],
                },
            },
        )
        self.ps_two, _ = PoliceStation.objects.update_or_create(
            state="Kerala",
            district="Idukki",
            name="Test Boundary Station Two",
            defaults={
                "station_code": "TST-IDK-02",
                "jurisdiction_geojson": {
                    "type": "Polygon",
                    "coordinates": [[
                        [76.9500, 9.8400],
                        [76.9900, 9.8400],
                        [76.9900, 9.8800],
                        [76.9500, 9.8800],
                        [76.9500, 9.8400],
                    ]],
                },
            },
        )

    def _extract_pdf_text(self, pdf_bytes):
        import base64, re, zlib
        chunks = []
        for match in re.finditer(rb"stream\r?\n(.*?)endstream", pdf_bytes, re.S):
            raw = match.group(1).strip(b"\r\n")
            data = base64.a85decode(raw, adobe=True) if raw.endswith(b"~>") else raw
            try:
                decompressed = zlib.decompress(data).decode("latin-1", "replace")
            except Exception:
                decompressed = data.decode("latin-1", "replace")
            strings = re.findall(r"\((.*?)\)\s*Tj", decompressed)
            chunks.append(" ".join(strings) if strings else decompressed)
        return re.sub(r"\s+", " ", " ".join(chunks))

    def test_1_to_1_station_officer_lifecycle_and_legacy_association(self):
        self.client.login(username="station_admin", password="Password123!")

        # Initial admin station management shows Not Created + Create Officer Account button
        list_resp = self.client.get(reverse("admin_police_stations"), {"district": "Palakkad"})
        self.assertEqual(list_resp.status_code, 200)
        self.assertContains(list_resp, "Not Created")
        self.assertContains(list_resp, "+ Create Police Station Account")

        # Create officer for ps_one with auto-suggested username & hashed password
        create_page = self.client.get(reverse("admin_create_station_officer", args=[self.ps_one.id]))
        self.assertEqual(create_page.status_code, 200)
        suggested_username = create_page.context["suggested_username"]
        self.assertTrue(suggested_username.startswith("ps_"))

        post_create = self.client.post(reverse("admin_create_station_officer", args=[self.ps_one.id]), {
            "account_mode": "create",
            "username": suggested_username,
            "password": "StationPass!2026",
            "first_name": "SHO",
            "last_name": "Palakkad",
            "phone_number": "9497900001",
            "email": "pkd1@keralapolice.gov.in",
        })
        self.assertRedirects(post_create, reverse("admin_police_stations"))

        created_user = User.objects.get(username=suggested_username)
        self.assertTrue(created_user.check_password("StationPass!2026"))
        self.assertNotEqual(created_user.password, "StationPass!2026")
        self.assertEqual(created_user.profile.police_station, self.ps_one)

        # Duplicate officer creation for ps_one MUST be rejected
        dup_resp = self.client.get(reverse("admin_create_station_officer", args=[self.ps_one.id]), follow=True)
        self.assertContains(dup_resp, "already has a designated Police Station account")
        dup_add = self.client.post(reverse("add_officer"), {
            "username": "second_officer_attempt",
            "password": "Password123!",
            "police_station": str(self.ps_one.id),
        })
        self.assertEqual(dup_add.status_code, 200)
        self.assertContains(dup_add, "already has a designated Police Station account")
        self.assertFalse(User.objects.filter(username="second_officer_attempt").exists())

        # Admin stations list now shows Created
        created_list = self.client.get(reverse("admin_police_stations"), {"q": "Test Boundary Station One"})
        self.assertContains(created_list, "Created")
        self.assertContains(created_list, suggested_username)

        # Edit officer & Reset Password -> verify old password rejected, new password works
        self.client.post(reverse("admin_edit_officer", args=[created_user.id]), {
            "first_name": "Inspector",
            "last_name": "Rao",
            "phone_number": "9497900002",
            "email": "pkd1@keralapolice.gov.in",
            "police_station": str(self.ps_one.id),
            "is_active": "on",
            "is_available_for_assignment": "on",
            "new_password": "NewStrongPass!99",
            "confirm_password": "NewStrongPass!99",
        })
        created_user.refresh_from_db()
        self.assertTrue(created_user.check_password("NewStrongPass!99"))
        self.assertFalse(created_user.check_password("StationPass!2026"))

        # Deactivate officer -> status badge shows Inactive
        self.client.post(reverse("toggle_officer", args=[created_user.id]))
        created_user.refresh_from_db()
        self.assertFalse(created_user.is_active)
        inactive_list = self.client.get(reverse("admin_police_stations"), {"q": "Test Boundary Station One"})
        self.assertContains(inactive_list, "Inactive")

        # Reactivate for auto-assignment test
        self.client.post(reverse("toggle_officer", args=[created_user.id]))
        created_user.refresh_from_db()
        self.assertTrue(created_user.is_active)

        # Associate preserved legacy officer with ps_two (credentials untouched!)
        assoc_resp = self.client.post(reverse("admin_create_station_officer", args=[self.ps_two.id]), {
            "account_mode": "existing",
            "existing_officer_id": str(self.legacy_officer.id),
        })
        self.assertRedirects(assoc_resp, reverse("admin_police_stations"))
        self.legacy_officer.refresh_from_db()
        self.assertEqual(self.legacy_officer.profile.police_station, self.ps_two)
        self.assertTrue(self.legacy_officer.check_password("OldPassword!99"))

    def test_complainant_mobile_validation_prefill_auto_allocation_and_fir_pdf(self):
        # Assign ps_one officer; leave a third station without any officer account
        ps1_officer = User.objects.create_user(username="ps_test_one_off", password="Password123!")
        ps1_officer.groups.add(self.officer_group)
        UserProfile.objects.create(
            user=ps1_officer, phone_number="9497912345", police_station=self.ps_one, is_available_for_assignment=True
        )

        self.client.login(username="comp_user", password="Password123!")

        # 1. Reporting page shows Complainant Contact Details section and prefills profile phone
        form_page = self.client.get(reverse("report_vehicle"))
        self.assertEqual(form_page.status_code, 200)
        self.assertContains(form_page, "Complainant Contact Details")
        self.assertContains(form_page, "Mobile Number *")
        self.assertContains(form_page, 'value="9876543210"')

        # 2. Invalid complainant mobile number rejected cleanly
        bad_resp = self.client.post(reverse("report_vehicle"), {
            "vehicle_mode": "manual",
            "registration_number": "KL09AB1111",
            "vehicle_type": "Car",
            "make": "MARUTI",
            "model": "ALTO",
            "color": "RED",
            "year": "2023",
            "dont_know_chassis": "on",
            "dont_know_engine": "on",
            "complainant_mobile": "12345",
            "theft_date": "2026-12-06",
            "theft_location": "PALAKKAD FORT",
            "latitude": "10.7850",
            "longitude": "76.6550",
            "description": "Invalid phone test.",
        })
        self.assertEqual(bad_resp.status_code, 200)
        self.assertContains(bad_resp, "valid 10-digit Indian mobile number")
        self.assertFalse(StolenVehicleReport.objects.filter(vehicle__registration_number="KL09AB1111").exists())

        # 3. Valid edited mobile number (different from profile phone) saves to report, preserves profile phone, auto-assigns to ps1_officer
        ok_resp = self.client.post(reverse("report_vehicle"), {
            "vehicle_mode": "manual",
            "registration_number": "KL09AB2222",
            "vehicle_type": "Car",
            "make": "HYUNDAI",
            "model": "I20",
            "color": "WHITE",
            "year": "2024",
            "dont_know_chassis": "on",
            "dont_know_engine": "on",
            "complainant_mobile": "+91 9847012345",
            "theft_date": "2026-12-06",
            "occurrence_time": "09:15 PM",
            "theft_location": "PALAKKAD CIVIL STATION",
            "latitude": "10.7850",
            "longitude": "76.6550",
            "description": "Vehicle stolen outside civil station.",
        })
        self.assertRedirects(ok_resp, reverse("my_reports"))
        rep = StolenVehicleReport.objects.get(vehicle__registration_number="KL09AB2222")
        self.assertEqual(rep.complainant_mobile, "9847012345")
        self.complainant.profile.refresh_from_db()
        self.assertEqual(self.complainant.profile.phone_number, "9876543210")  # Profile phone untouched
        self.assertTrue(rep.report_reference_number.startswith("REF-"))
        self.assertEqual(rep.assigned_police_station, self.ps_one)
        self.assertEqual(rep.assigned_officer, ps1_officer)
        self.assertIsNone(rep.fir_number)

        # Check Officer Dashboard, Officer Detail & My Reports display REF & distinct Complainant Mobile
        my_rep_page = self.client.get(reverse("my_reports"))
        self.assertContains(my_rep_page, rep.report_reference_number)

        self.client.login(username="ps_test_one_off", password="Password123!")
        off_dash = self.client.get(reverse("officer_dashboard"))
        self.assertContains(off_dash, rep.report_reference_number)
        self.assertContains(off_dash, "9847012345")
        off_det = self.client.get(reverse("officer_report_detail", args=[rep.id]))
        self.assertContains(off_det, "9847012345")
        self.assertContains(off_det, "9876543210")  # Vehicle owner phone shown separately since different

        # Provisional FIR PDF displays provisional banner, Portal Ref, and Complainant Mobile (NOT a fake FIR number)
        provisional_pdf = self._extract_pdf_text(generate_fir_pdf(rep, is_official_copy=False))
        self.assertIn("PROVISIONAL PORTAL RECORD - NOT AN OFFICIAL POLICE FIR UNTIL OFFICIALLY REGISTERED", provisional_pdf)
        self.assertIn(rep.report_reference_number, provisional_pdf)
        self.assertIn("9847012345", provisional_pdf)
        self.assertIn("NOT REGISTERED", provisional_pdf)

        # After officer confirms official FIR registration, PDF shows Official FIR No. & drops provisional banner
        self.client.post(reverse("officer_report_detail", args=[rep.id]), {
            "action": "update_fir",
            "status": "Verified",
            "fir_number": "FIR/2026/PKD01",
            "confirm_fir": "on",
            "district": "Palakkad",
            "police_station": self.ps_one.name,
            "additional_fir_notes": "Checked toll plaza camera logs.",
        })
        rep.refresh_from_db()
        official_pdf = self._extract_pdf_text(generate_fir_pdf(rep, is_official_copy=True))
        self.assertNotIn("PROVISIONAL PORTAL RECORD", official_pdf)
        self.assertIn("FIR/2026/PKD01", official_pdf)
        self.assertIn("Checked toll plaza camera logs.", official_pdf)
        self.assertIn("9847012345", official_pdf)

        # 4. Report at station with NO officer account -> stays unassigned & notifies admin
        ps_no_off, _ = PoliceStation.objects.update_or_create(
            state="Kerala",
            district="Malappuram",
            name="Unstaffed Test Station",
            defaults={
                "station_code": "TST-MLP-99",
                "jurisdiction_geojson": {
                    "type": "Polygon",
                    "coordinates": [[
                        [76.0600, 11.0400],
                        [76.0900, 11.0400],
                        [76.0900, 11.0800],
                        [76.0600, 11.0800],
                        [76.0600, 11.0400],
                    ]],
                },
            },
        )
        self.client.login(username="comp_user", password="Password123!")
        self.client.post(reverse("report_vehicle"), {
            "vehicle_mode": "manual",
            "registration_number": "KL10ZZ9999",
            "color": "SILVER",
            "dont_know_chassis": "on",
            "dont_know_engine": "on",
            "complainant_mobile": "9847099999",
            "theft_date": "2026-12-06",
            "theft_location": "MALAPPURAM TOWN",
            "latitude": "11.0600",
            "longitude": "76.0750",
            "description": "Stolen in unstaffed station boundary.",
        })
        unassigned_rep = StolenVehicleReport.objects.get(vehicle__registration_number="KL10ZZ9999")
        self.assertEqual(unassigned_rep.assigned_police_station, ps_no_off)
        self.assertIsNone(unassigned_rep.assigned_officer)
        self.assertEqual(unassigned_rep.assignment_status, "Awaiting Officer Assignment")
        self.assertTrue(Notification.objects.filter(user=self.admin, report=unassigned_rep).exists())

    def test_police_station_profile_investigation_assignment_audit_and_station_isolation(self):
        from .models import InvestigationAuditHistory

        # Create Police Station accounts for ps_one and ps_two
        st1_user = User.objects.create_user(username="ps_palakkad_test", password="Password123!")
        st1_user.groups.add(self.officer_group)
        UserProfile.objects.create(user=st1_user, phone_number="9497901111", police_station=self.ps_one)

        st2_user = User.objects.create_user(username="ps_idukki_test", password="Password123!")
        st2_user.groups.add(self.officer_group)
        UserProfile.objects.create(user=st2_user, phone_number="9497902222", police_station=self.ps_two)

        # 1. Police Station Login & Police Station Profile
        login_resp = self.client.post(reverse("login"), {"username": "ps_palakkad_test", "password": "Password123!"})
        self.assertRedirects(login_resp, reverse("officer_dashboard"))

        dash_resp = self.client.get(reverse("officer_dashboard"))
        self.assertContains(dash_resp, "Police Station Dashboard")
        self.assertContains(dash_resp, "Police Station Reports")
        self.assertContains(dash_resp, "Police Station Profile")

        prof_page = self.client.get(reverse("officer_profile"))
        self.assertEqual(prof_page.status_code, 200)
        self.assertContains(prof_page, "Police Station Profile")
        self.assertContains(prof_page, self.ps_one.name)
        self.assertContains(prof_page, "Palakkad")
        self.assertContains(prof_page, "Kerala")
        self.assertContains(prof_page, "Police Station Account")

        # Update editable Email & Contact Number without letting user overwrite station name/district
        prof_post = self.client.post(reverse("officer_profile"), {
            "email": "palakkad.ps@keralapolice.gov.in",
            "phone_number": "9497903333",
            "police_station": "Fake Overwrite",
        })
        self.assertRedirects(prof_post, reverse("officer_profile"))
        st1_user.refresh_from_db()
        self.ps_one.refresh_from_db()
        self.assertEqual(st1_user.email, "palakkad.ps@keralapolice.gov.in")
        self.assertEqual(st1_user.profile.phone_number, "9497903333")
        self.assertEqual(self.ps_one.name, "Test Boundary Station One")

        # 2. Submit report allocated to ps_one
        self.client.login(username="comp_user", password="Password123!")
        self.client.post(reverse("report_vehicle"), {
            "vehicle_mode": "manual",
            "registration_number": "KL09INV001",
            "color": "GREY",
            "dont_know_chassis": "on",
            "dont_know_engine": "on",
            "complainant_mobile": "9847055555",
            "theft_date": "2026-12-06",
            "theft_location": "PALAKKAD BUS STAND",
            "latitude": "10.7850",
            "longitude": "76.6550",
            "description": "Stolen near bus stand.",
        })
        rep = StolenVehicleReport.objects.get(vehicle__registration_number="KL09INV001")
        self.assertEqual(rep.assigned_police_station, self.ps_one)

        # 3. Cross-station isolation: ps_idukki_test CANNOT view or download FIR PDF for ps_one's report
        self.client.login(username="ps_idukki_test", password="Password123!")
        self.assertEqual(self.client.get(reverse("officer_report_detail", args=[rep.id])).status_code, 403)
        self.assertEqual(self.client.get(reverse("officer_report_pdf", args=[rep.id])).status_code, 403)

        # 4. ps_palakkad_test CAN access & enter Case Investigation Assignment
        self.client.login(username="ps_palakkad_test", password="Password123!")
        det_page = self.client.get(reverse("officer_report_detail", args=[rep.id]))
        self.assertEqual(det_page.status_code, 200)
        self.assertContains(det_page, "Case Investigation Assignment")

        self.client.post(reverse("officer_report_detail", args=[rep.id]), {
            "action": "update_investigation",
            "investigating_officer_name": "SI Arun Kumar",
            "investigating_officer_designation": "Sub Inspector",
            "investigating_officer_badge": "PEN-45210",
            "action_taken": "Scene inspection completed and ANPR alert issued",
            "additional_fir_notes": "Initial witness statement recorded at bus bay.",
        })
        rep.refresh_from_db()
        self.assertEqual(rep.investigating_officer_name, "SI Arun Kumar")
        self.assertEqual(rep.investigating_officer_designation, "Sub Inspector")
        self.assertEqual(rep.investigating_officer_badge, "PEN-45210")

        # Update investigation details & verify previous notes are preserved in InvestigationAuditHistory
        self.client.post(reverse("officer_report_detail", args=[rep.id]), {
            "action": "update_investigation",
            "investigating_officer_name": "CI Manoj Varma",
            "investigating_officer_designation": "Inspector of Police",
            "investigating_officer_badge": "PEN-33108",
            "action_taken": "Toll gate CCTV seizure notice served",
            "additional_fir_notes": " ".join([f"Updated forensic follow-up entry {i} completed." for i in range(1, 35)]),
        })
        rep.refresh_from_db()
        self.assertEqual(InvestigationAuditHistory.objects.filter(report=rep).count(), 2)
        latest_audit = InvestigationAuditHistory.objects.filter(report=rep).order_by("-updated_at").first()
        self.assertEqual(latest_audit.previous_investigation_notes, "Initial witness statement recorded at bus bay.")
        self.assertEqual(latest_audit.investigating_officer_name, "CI Manoj Varma")

        # 5. Generated FIR PDF populates Investigating Officer (NOT station username), Action Taken, and multi-page Investigation Notes
        pdf_bytes = generate_fir_pdf(rep, is_official_copy=False)
        pdf_text = self._extract_pdf_text(pdf_bytes)
        self.assertIn("CI Manoj Varma", pdf_text)
        self.assertIn("Inspector of Police", pdf_text)
        self.assertIn("Toll gate CCTV seizure notice served", pdf_text)
        self.assertIn("Updated forensic follow-up entry 34 completed.", pdf_text)
        self.assertNotIn("ps_palakkad_test", pdf_text)
        self.assertIn("Page 2", pdf_text)

    def test_user_profile_address_saved_and_fetched_when_reporting(self):
        self.client.login(username="comp_user", password="Password123!")

        # 1. Edit profile saves residential address onto UserProfile and displays it on profile page
        edit_resp = self.client.post(reverse("edit_profile"), {
            "full_name": "Complainant User",
            "username": "comp_user",
            "email": "comp@example.com",
            "phone_number": "9876543210",
            "address": "Rose Villa, Fort Maidan Road\nPalakkad, Kerala - 678001",
        })
        self.assertRedirects(edit_resp, reverse("user_profile"))
        self.complainant.profile.refresh_from_db()
        self.assertEqual(
            self.complainant.profile.address,
            "Rose Villa, Fort Maidan Road\nPalakkad, Kerala - 678001",
        )

        profile_page = self.client.get(reverse("user_profile"))
        self.assertEqual(profile_page.status_code, 200)
        self.assertContains(profile_page, "Residential Address")
        self.assertContains(profile_page, "Rose Villa, Fort Maidan Road")

        edit_page = self.client.get(reverse("edit_profile"))
        self.assertContains(edit_page, "Rose Villa, Fort Maidan Road")

        # 2. Opening report page automatically fetches the saved address into complainant_address
        report_get = self.client.get(reverse("report_vehicle"))
        self.assertEqual(report_get.status_code, 200)
        self.assertContains(report_get, "Rose Villa, Fort Maidan Road")
        self.assertEqual(
            report_get.context["report_form"].initial.get("complainant_address"),
            "Rose Villa, Fort Maidan Road\nPalakkad, Kerala - 678001",
        )

        # 3. Submitting report without specifying address uses fetched profile address
        post_resp = self.client.post(reverse("report_vehicle"), {
            "vehicle_mode": "manual",
            "registration_number": "KL09ZZ4455",
            "vehicle_type": "Bike",
            "make": "YAMAHA",
            "model": "FZ",
            "color": "BLUE",
            "dont_know_chassis": "on",
            "dont_know_engine": "on",
            "complainant_mobile": "9876543210",
            "theft_date": "2026-12-06",
            "theft_location": "PALAKKAD STADIUM",
            "latitude": "10.7850",
            "longitude": "76.6550",
            "description": "Address fetch verification report.",
        })
        self.assertRedirects(post_resp, reverse("my_reports"))
        rep = StolenVehicleReport.objects.get(vehicle__registration_number="KL09ZZ4455")
        self.assertEqual(rep.complainant_address, "Rose Villa, Fort Maidan Road\nPalakkad, Kerala - 678001")

    def test_officer_report_colored_dossier_and_print_report_prints_fir(self):
        ps1_officer = User.objects.create_user(username="ps_print_test", password="Password123!")
        ps1_officer.groups.add(self.officer_group)
        UserProfile.objects.create(
            user=ps1_officer, phone_number="9497912346", police_station=self.ps_one, is_available_for_assignment=True
        )
        rep = StolenVehicleReport.objects.create(
            vehicle=Vehicle.objects.create(
                owner=self.complainant,
                registration_number="KL09PRINT1",
                vehicle_type="Car",
                make="HONDA",
                model="CITY",
                color="RED",
            ),
            reported_by=self.complainant,
            complainant_mobile="9876543210",
            complainant_address="Fort Maidan Road, Palakkad",
            theft_date="2026-12-06",
            theft_location="PALAKKAD TOWN",
            district="Palakkad",
            police_station=self.ps_one.name,
            assigned_police_station=self.ps_one,
            assigned_officer=ps1_officer,
            description="Test report for FIR print and color dossier.",
        )

        self.client.login(username="ps_print_test", password="Password123!")
        resp = self.client.get(reverse("officer_report_detail", args=[rep.id]))
        self.assertEqual(resp.status_code, 200)
        # Print Report triggers FIR print mode, while Print Official Dossier triggers colored dossier print mode
        self.assertContains(resp, 'onclick="printFirReport()"')
        self.assertContains(resp, 'onclick="printReportDocument()"')
        self.assertContains(resp, 'id="firPrintWrapper"')
        self.assertContains(resp, "FIRST INFORMATION REPORT (FIR)")
        self.assertContains(resp, "print-color-adjust: exact !important;")
        self.assertContains(resp, "filter: none !important;")
        self.assertNotContains(resp, " color-adjust: exact")
        self.assertNotContains(resp, "#f59e0b")
        # Full-width 3-column responsive layout checks
        self.assertContains(resp, "max-width: 1700px;")
        self.assertContains(resp, 'class="column-left"')
        self.assertContains(resp, 'class="column-middle"')
        self.assertContains(resp, 'class="column-right"')
        self.assertContains(resp, 'class="form-grid-2"')

    def test_vehicle_image_zoom_modal_on_officer_and_admin_report_pages(self):
        ps1_officer = User.objects.create_user(username="ps_zoom_test", password="Password123!")
        ps1_officer.groups.add(self.officer_group)
        UserProfile.objects.create(
            user=ps1_officer, phone_number="9497912347", police_station=self.ps_one, is_available_for_assignment=True
        )
        tiny_gif = (
            b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!"
            b"\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"
        )
        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                rep = StolenVehicleReport.objects.create(
                    vehicle=Vehicle.objects.create(
                        owner=self.complainant,
                        registration_number="KL09ZOOM1",
                        vehicle_type="Car",
                        make="MARUTI",
                        model="SWIFT",
                        color="RED",
                    ),
                    reported_by=self.complainant,
                    complainant_mobile="9876543210",
                    theft_date="2026-12-06",
                    theft_location="PALAKKAD BUS STAND",
                    district="Palakkad",
                    police_station=self.ps_one.name,
                    assigned_police_station=self.ps_one,
                    assigned_officer=ps1_officer,
                    description="Image zoom test.",
                    vehicle_image=SimpleUploadedFile("zoom_test.gif", tiny_gif, content_type="image/gif"),
                )

                self.client.login(username="ps_zoom_test", password="Password123!")
                off_resp = self.client.get(reverse("officer_report_detail", args=[rep.id]))
                self.assertEqual(off_resp.status_code, 200)
                self.assertContains(off_resp, 'onclick="openModal()"')
                self.assertContains(off_resp, 'id="imageModal"')
                self.assertContains(off_resp, "adjustVehicleZoom")

                self.client.login(username="station_admin", password="Password123!")
                adm_resp = self.client.get(reverse("admin_report_detail", args=[rep.id]))
                self.assertEqual(adm_resp.status_code, 200)
                self.assertContains(adm_resp, 'onclick="openModal()"')
                self.assertContains(adm_resp, 'id="imageModal"')
                self.assertContains(adm_resp, "adjustVehicleZoom")
                self.assertContains(adm_resp, "max-width: 1700px;")
                self.assertContains(adm_resp, 'class="right-extra"')
                self.assertContains(adm_resp, 'class="form-grid-2"')

    def test_light_dark_mode_toggle_in_left_navbar_across_portals(self):
        ps_officer = User.objects.create_user(username="ps_theme_test", password="Password123!")
        ps_officer.groups.add(self.officer_group)
        UserProfile.objects.create(user=ps_officer, phone_number="9497912348", police_station=self.ps_one)

        self.client.login(username="comp_user", password="Password123!")
        for url_name in ("user_dashboard", "user_profile", "my_vehicles", "add_vehicle", "report_vehicle", "my_reports"):
            resp = self.client.get(reverse(url_name))
            self.assertEqual(resp.status_code, 200)
            self.assertContains(resp, "svpToggleTheme()")
            self.assertContains(resp, "svp-theme-toggle")

        self.client.login(username="ps_theme_test", password="Password123!")
        for url_name in ("officer_dashboard", "officer_reports", "officer_profile"):
            resp = self.client.get(reverse(url_name))
            self.assertEqual(resp.status_code, 200)
            self.assertContains(resp, "svpToggleTheme()")
            self.assertContains(resp, "svp-theme-toggle")

        self.client.login(username="station_admin", password="Password123!")
        for url_name in ("admin_dashboard", "admin_reports", "admin_police_stations", "manage_officers", "add_officer"):
            resp = self.client.get(reverse(url_name))
            self.assertEqual(resp.status_code, 200)
            self.assertContains(resp, "svpToggleTheme()")
            self.assertContains(resp, "svp-theme-toggle")


class KannurJurisdictionRealDataTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.officer_group, _ = Group.objects.get_or_create(name="Officer")
        self.admin = User.objects.create_superuser(
            username="kannur_admin",
            password="Password123!",
            email="knr_admin@police.local",
        )
        self.user = User.objects.create_user(
            username="kannur_user",
            password="Password123!",
            first_name="Suresh",
            last_name="K",
            email="suresh@example.com",
        )
        UserProfile.objects.create(user=self.user, phone_number="9847011223")

    def test_kannur_city_and_rural_station_metadata_no_duplicates(self):
        kannur_qs = PoliceStation.objects.filter(district="Kannur", is_active=True)
        self.assertEqual(kannur_qs.count(), 43)
        self.assertEqual(kannur_qs.filter(police_district="Kannur City").count(), 23)
        self.assertEqual(kannur_qs.filter(police_district="Kannur Rural").count(), 19)
        self.assertEqual(kannur_qs.filter(police_district="Railway Police").count(), 1)
        self.assertGreaterEqual(kannur_qs.filter(jurisdiction_geojson__isnull=False).count(), 37)

        thalasseri = PoliceStation.objects.get(station_code="KL-KP-1299")
        self.assertEqual(thalasseri.police_district, "Kannur City")
        self.assertEqual(thalasseri.revenue_district, "Kannur")
        self.assertIn("Thalassery", thalasseri.jurisdiction_villages)

        taliparamba = PoliceStation.objects.get(station_code="KL-KP-1298")
        self.assertEqual(taliparamba.police_district, "Kannur Rural")
        self.assertEqual(taliparamba.revenue_district, "Kannur")
        self.assertIn("Taliparamba", taliparamba.jurisdiction_villages)

    def test_multiple_kannur_city_and_rural_locations_detect_correct_station_and_allocate(self):
        self.client.login(username="kannur_user", password="Password123!")

        samples = [
            ("Kannur Town Police Station", "Kannur City", "Kannur", 11.8745, 75.3704),
            ("Kannur City Police Station", "Kannur City", "Kannur Cantonment", 11.8550, 75.3662),
            ("Thalasseri Police Station", "Kannur City", "Thalassery", 11.7497, 75.4858),
            ("Dharmadam Police Station", "Kannur City", "Dharmadom", 11.7747, 75.4661),
            ("Edakkad Police Station", "Kannur City", "Muzhappilangad", 11.8032, 75.4462),
            ("Mattannur Police Station", "Kannur City", "Mattannur", 11.9312, 75.5703),
            ("Kuthuparamba Police Station", "Kannur City", "Koothuparamba", 11.8320, 75.5662),
            ("Taliparamba Police Station", "Kannur Rural", "Taliparamba", 12.0375, 75.3633),
            ("Payyannur Police Station", "Kannur Rural", "Payyannur", 12.1101, 75.2106),
            ("Iritty Police Station", "Kannur Rural", "Payam", 11.9927, 75.6814),
            ("Peravoor Police Station", "Kannur Rural", "Manathana", 11.8997, 75.7306),
            ("Sreekandapuram Police Station", "Kannur Rural", "Chengalai", 12.0460, 75.5060),
        ]
        for expected_ps, expected_pd, expected_village, lat, lng in samples:
            resp = self.client.get(reverse("detect_jurisdiction_api"), {"lat": str(lat), "lng": str(lng)})
            self.assertEqual(resp.status_code, 200)
            data = resp.json()
            self.assertEqual(data["state"], "Kerala")
            self.assertEqual(data["district"], "Kannur")
            self.assertTrue(data["police_station_found"], f"Expected station for {expected_ps}, got {data}")
            self.assertEqual(data["police_station"], expected_ps)
            self.assertEqual(data["police_district"], expected_pd)
            self.assertEqual(data["detected_village"], expected_village)

        # Verify village-level fallback works even if a station's polygon GeoJSON is absent
        thalasseri = PoliceStation.objects.get(station_code="KL-KP-1299")
        thalasseri.jurisdiction_geojson = None
        thalasseri.save(update_fields=["jurisdiction_geojson"])
        v_resp = self.client.get(reverse("detect_jurisdiction_api"), {"lat": "11.7497", "lng": "75.4858"})
        v_data = v_resp.json()
        self.assertTrue(v_data["police_station_found"])
        self.assertEqual(v_data["police_station"], "Thalasseri Police Station")
        self.assertEqual(v_data["jurisdiction_source"], "verified_village")

        # Create Police Station account for Taliparamba (Kannur Rural) and verify automatic allocation + isolation
        taliparamba_ps = PoliceStation.objects.get(station_code="KL-KP-1298")
        tp_account = User.objects.create_user(username="ps_taliparamba_knr", password="Password123!")
        tp_account.groups.add(self.officer_group)
        UserProfile.objects.create(user=tp_account, phone_number="9497909999", police_station=taliparamba_ps)

        kannur_town_ps = PoliceStation.objects.get(station_code="KL-KP-1276")
        kt_account = User.objects.create_user(username="ps_kannurtown_knr", password="Password123!")
        kt_account.groups.add(self.officer_group)
        UserProfile.objects.create(user=kt_account, phone_number="9497908888", police_station=kannur_town_ps)

        # Report in Taliparamba -> allocates strictly to Taliparamba station account
        post_tp = self.client.post(reverse("report_vehicle"), {
            "vehicle_mode": "manual",
            "registration_number": "KL59AA1001",
            "color": "WHITE",
            "dont_know_chassis": "on",
            "dont_know_engine": "on",
            "complainant_mobile": "9847011223",
            "theft_date": "2026-12-06",
            "theft_location": "TALIPARAMBA MARKET ROAD",
            "latitude": "12.0375",
            "longitude": "75.3633",
            "description": "Stolen at Taliparamba.",
        })
        self.assertRedirects(post_tp, reverse("my_reports"))
        rep_tp = StolenVehicleReport.objects.get(vehicle__registration_number="KL59AA1001")
        self.assertEqual(rep_tp.district, "Kannur")
        self.assertEqual(rep_tp.assigned_police_station, taliparamba_ps)
        self.assertEqual(rep_tp.assigned_officer, tp_account)
        self.assertFalse(rep_tp.police_station_pending_confirmation)

        # Kannur Town account CANNOT access Taliparamba report (403 Forbidden)
        self.client.login(username="ps_kannurtown_knr", password="Password123!")
        self.assertEqual(self.client.get(reverse("officer_report_detail", args=[rep_tp.id])).status_code, 403)

        # Report at Payyannur (no station login account created yet) -> stays unassigned and notifies admin
        self.client.login(username="kannur_user", password="Password123!")
        payyannur_ps = PoliceStation.objects.get(station_code="KL-KP-1293")
        self.client.post(reverse("report_vehicle"), {
            "vehicle_mode": "manual",
            "registration_number": "KL59AA2002",
            "color": "BLACK",
            "dont_know_chassis": "on",
            "dont_know_engine": "on",
            "complainant_mobile": "9847011223",
            "theft_date": "2026-12-06",
            "theft_location": "PAYYANNUR BUS STAND",
            "latitude": "12.1101",
            "longitude": "75.2106",
            "description": "Stolen at Payyannur.",
        })
        rep_pnr = StolenVehicleReport.objects.get(vehicle__registration_number="KL59AA2002")
        self.assertEqual(rep_pnr.assigned_police_station, payyannur_ps)
        self.assertIsNone(rep_pnr.assigned_officer)
        self.assertEqual(rep_pnr.assignment_status, "Awaiting Officer Assignment")
        self.assertTrue(Notification.objects.filter(user=self.admin, report=rep_pnr).exists())

        # Unmatched fallback case when station boundary + village both removed -> returns Kannur stations & marks pending confirmation
        payyannur_ps.jurisdiction_geojson = None
        payyannur_ps.jurisdiction_villages = []
        payyannur_ps.save(update_fields=["jurisdiction_geojson", "jurisdiction_villages"])
        fb_resp = self.client.get(reverse("detect_jurisdiction_api"), {"lat": "12.1101", "lng": "75.2106"}).json()
        self.assertEqual(fb_resp["district"], "Kannur")
        self.assertFalse(fb_resp["police_station_found"])
        self.assertEqual(fb_resp["jurisdiction_status"], "boundary_unavailable")
        self.assertEqual(len(fb_resp["available_stations"]), 43)
        self.assertTrue(all(st["district"] == "Kannur" for st in fb_resp["available_stations"]))

        # Admin police stations page loads cleanly, preserves existing GeoJSON when updating without GeoJSON, and rejects duplicate station_code cleanly
        self.client.login(username="kannur_admin", password="Password123!")
        ps_list_resp = self.client.get(reverse("admin_police_stations"), {"district": "Kannur", "q": "Taliparamba"})
        self.assertEqual(ps_list_resp.status_code, 200)
        self.assertContains(ps_list_resp, "Taliparamba Police Station")

        orig_geojson = taliparamba_ps.jurisdiction_geojson
        self.client.post(reverse("admin_police_stations"), {
            "state": "Kerala",
            "district": "Kannur",
            "police_district": "Kannur Rural",
            "name": taliparamba_ps.name,
            "address": "Updated Taliparamba Address",
        })
        taliparamba_ps.refresh_from_db()
        self.assertEqual(taliparamba_ps.jurisdiction_geojson, orig_geojson)
        self.assertEqual(taliparamba_ps.address, "Updated Taliparamba Address")

        dup_resp = self.client.post(reverse("admin_police_stations"), {
            "state": "Kerala",
            "district": "Kannur",
            "name": "Duplicate Code Test Station",
            "station_code": taliparamba_ps.station_code,
        }, follow=True)
        self.assertContains(dup_resp, "already assigned to another police station")
        self.assertFalse(PoliceStation.objects.filter(name="Duplicate Code Test Station").exists())
=======
from django.test import TestCase

# Create your tests here.
>>>>>>> d0afe44a9b289cdeadb6bbb7fb45e9ba7022b1dc
