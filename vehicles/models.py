<<<<<<< HEAD
from django.contrib.auth.models import User
from django.db import models, transaction
from django.utils import timezone


def mask_vehicle_number(value):
    """Mask all preceding characters with asterisks, displaying only the last 5 characters."""
    if not value:
        return ""
    cleaned = str(value).strip()
    if len(cleaned) <= 5:
        return "*" * len(cleaned)
    prefix_len = max(11, len(cleaned) - 5)
    return ("*" * prefix_len) + cleaned[-5:]


class Vehicle(models.Model):
    owner = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="vehicles",
        null=True,
        blank=True
    )
    VEHICLE_TYPES = [
        ("Car", "Car"),
        ("Bike", "Bike"),
        ("Truck", "Truck"),
        ("Bus", "Bus"),
        ("Other", "Other"),
    ]

    registration_number = models.CharField(max_length=20, unique=True)
    vehicle_type = models.CharField(max_length=20, choices=VEHICLE_TYPES, blank=True, default="Other")
    make = models.CharField(max_length=50, blank=True, default="")
    model = models.CharField(max_length=50, blank=True, default="")
    color = models.CharField(max_length=30)
    year = models.PositiveIntegerField(null=True, blank=True)
    chassis_number = models.CharField(max_length=50, unique=True, null=True, blank=True)
    engine_number = models.CharField(max_length=50, unique=True, null=True, blank=True)

    def save(self, *args, **kwargs):
        if self.chassis_number is not None:
            cleaned_c = self.chassis_number.strip().upper()
            self.chassis_number = cleaned_c if cleaned_c else None
        if self.engine_number is not None:
            cleaned_e = self.engine_number.strip().upper()
            self.engine_number = cleaned_e if cleaned_e else None
        if not self.vehicle_type:
            self.vehicle_type = "Other"
        super().save(*args, **kwargs)

    @property
    def masked_chassis_number(self):
        return mask_vehicle_number(self.chassis_number)

    @property
    def masked_engine_number(self):
        return mask_vehicle_number(self.engine_number)

    @property
    def display_chassis_number(self):
        return self.masked_chassis_number if self.chassis_number else "Not Provided by Complainant"

    @property
    def display_engine_number(self):
        return self.masked_engine_number if self.engine_number else "Not Provided by Complainant"

    @property
    def display_make_model(self):
        combined = " ".join(p for p in [self.make, self.model] if p).strip()
        return combined if combined else "Not Provided"

    @property
    def display_year(self):
        return str(self.year) if self.year else "Not Provided"

    def __str__(self):
        return self.registration_number


class PoliceStation(models.Model):
    state = models.CharField(max_length=100, default="Kerala", db_index=True)
    district = models.CharField(max_length=100, db_index=True)
    police_district = models.CharField(max_length=100, blank=True, default="", db_index=True)
    revenue_district = models.CharField(max_length=100, blank=True, default="", db_index=True)
    name = models.CharField(max_length=150)
    station_code = models.CharField(max_length=50, unique=True, null=True, blank=True)
    address = models.TextField(blank=True, default="")
    phone = models.CharField(max_length=30, blank=True, default="")
    email = models.EmailField(blank=True, default="")
    latitude = models.DecimalField(max_digits=10, decimal_places=7, null=True, blank=True)
    longitude = models.DecimalField(max_digits=10, decimal_places=7, null=True, blank=True)
    jurisdiction_villages = models.JSONField(
        default=list,
        blank=True,
        help_text="Verified official jurisdiction villages or local bodies covered by this police station.",
    )
    jurisdiction_geojson = models.JSONField(
        null=True,
        blank=True,
        help_text="GeoJSON Polygon, MultiPolygon, Feature, or FeatureCollection defining police station jurisdiction boundaries.",
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("state", "district", "name")
        ordering = ["state", "district", "name"]

    def __str__(self):
        return f"{self.name} ({self.district}, {self.state})"


class LocationCache(models.Model):
    cache_key = models.CharField(max_length=255, unique=True, db_index=True)
    latitude = models.DecimalField(max_digits=10, decimal_places=7, null=True, blank=True)
    longitude = models.DecimalField(max_digits=10, decimal_places=7, null=True, blank=True)
    formatted_address = models.CharField(max_length=500, blank=True, default="")
    state = models.CharField(max_length=100, blank=True, default="")
    district = models.CharField(max_length=100, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.cache_key} -> {self.district}, {self.state}"


class StolenVehicleReport(models.Model):
    STATUS_CHOICES = [
        ("Pending", "Pending"),
        ("Under Verification", "Under Verification"),
        ("Verified", "Verified"),
        ("Rejected", "Rejected"),
        ("Recovery Requested", "Recovery Requested"),
        ("Recovered", "Recovered"),
    ]
    ASSIGNMENT_STATUS_CHOICES = [
        ("Assigned", "Assigned"),
        ("Unassigned", "Unassigned"),
        ("Awaiting Officer Assignment", "Awaiting Officer Assignment"),
        ("Reassigned", "Reassigned"),
    ]
    vehicle = models.ForeignKey(
        Vehicle,
        on_delete=models.CASCADE,
        related_name="reports"
    )

    reported_by = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="vehicle_reports"
    )

    assigned_officer = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_reports"
    )
    
    vehicle_image = models.ImageField(
        upload_to="vehicle_images/",
        blank=True,
        null=True
    )
    document = models.FileField(
        upload_to="vehicle_documents/",
        blank=True,
        null=True
    )
    theft_date = models.DateField()
    theft_location = models.CharField(
        max_length=255
    )
    latitude = models.DecimalField(
        max_digits=10,
        decimal_places=7,
        null=True,
        blank=True
    )

    longitude = models.DecimalField(
        max_digits=10,
        decimal_places=7,
        null=True,
        blank=True
    )

    description = models.TextField()
    status = models.CharField(
        max_length=30,
        choices=STATUS_CHOICES,
        default="Pending"
    )
    officer_remarks = models.TextField(blank=True)

    # Report Reference, Verification Reference & Official Police FIR fields
    report_reference_number = models.CharField(
        max_length=40,
        unique=True,
        null=True,
        blank=True,
    )
    verification_reference_number = models.CharField(
        max_length=40,
        unique=True,
        null=True,
        blank=True,
    )
    fir_number = models.CharField(
        max_length=50,
        unique=True,
        null=True,
        blank=True,
    )
    is_fir_confirmed = models.BooleanField(default=False)
    fir_registered_at = models.DateTimeField(null=True, blank=True)
    additional_fir_notes = models.TextField(blank=True, default="")

    # Case Investigation Assignment (per-report human Investigating Officer & actions)
    investigating_officer_name = models.CharField(max_length=150, blank=True, default="")
    investigating_officer_designation = models.CharField(max_length=120, blank=True, default="")
    investigating_officer_badge = models.CharField(max_length=60, blank=True, default="")
    action_taken = models.TextField(blank=True, default="")

    # Official FIR Document Details
    district = models.CharField(max_length=100, blank=True, default="")
    police_station = models.CharField(max_length=150, blank=True, default="")
    detected_state = models.CharField(max_length=100, blank=True, default="")
    detected_district = models.CharField(max_length=100, blank=True, default="")
    detected_police_station = models.CharField(max_length=150, blank=True, default="")
    assigned_police_station = models.ForeignKey(
        PoliceStation,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reports",
    )
    police_station_pending_confirmation = models.BooleanField(default=False)
    assignment_status = models.CharField(
        max_length=40,
        choices=ASSIGNMENT_STATUS_CHOICES,
        default="Awaiting Officer Assignment",
    )
    assigned_at = models.DateTimeField(null=True, blank=True)
    acts_and_sections = models.CharField(
        max_length=255,
        blank=True,
        default="BNS Section 303(2) / IPC Section 379 (Theft)",
    )
    occurrence_time = models.CharField(max_length=60, blank=True, default="")
    complainant_mobile = models.CharField(max_length=15, blank=True, default="")
    complainant_guardian_name = models.CharField(max_length=150, blank=True, default="")
    complainant_address = models.TextField(blank=True, default="")
    accused_details = models.CharField(max_length=255, blank=True, default="Unknown")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def is_official_fir_available(self):
        return bool(
            self.is_fir_confirmed
            and self.fir_number
            and self.status in ("Verified", "Recovery Requested", "Recovered")
        )

    def save(self, *args, **kwargs):
        with transaction.atomic():
            super().save(*args, **kwargs)
            if not self.report_reference_number:
                locked = StolenVehicleReport.objects.select_for_update().get(pk=self.pk)
                if not locked.report_reference_number:
                    year = timezone.localtime(locked.created_at or timezone.now()).year
                    ref_no = f"REF-{year}-{locked.pk:05d}"
                    locked.report_reference_number = ref_no
                    StolenVehicleReport.objects.filter(
                        pk=locked.pk,
                        report_reference_number__isnull=True,
                    ).update(report_reference_number=ref_no)
                self.report_reference_number = locked.report_reference_number

    def allocate_verification_reference(self):
        """Atomically allocate a unique Verification Reference Number once verified."""
        if self.verification_reference_number:
            return self.verification_reference_number
        with transaction.atomic():
            locked = StolenVehicleReport.objects.select_for_update().get(pk=self.pk)
            if not locked.verification_reference_number:
                year = timezone.localtime(timezone.now()).year
                ver_ref = f"VER-{year}-{locked.pk:05d}"
                locked.verification_reference_number = ver_ref
                locked.save(update_fields=["verification_reference_number"])
            self.verification_reference_number = locked.verification_reference_number
            return self.verification_reference_number

    def __str__(self):
        return f"{self.vehicle.registration_number} - {self.status}"

class Notification(models.Model):
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="notifications"
    )

    report = models.ForeignKey(
        StolenVehicleReport,
        on_delete=models.CASCADE,
        related_name="notifications"
    )

    message = models.TextField()

    is_read = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.user.username} - {self.message[:30]}"

class UserProfile(models.Model):
    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="profile"
    )

    phone_number = models.CharField(
        max_length=15
    )
    address = models.TextField(blank=True, default="")
    police_station = models.ForeignKey(
        PoliceStation,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="officers",
    )
    is_available_for_assignment = models.BooleanField(default=True)
    is_supervisor = models.BooleanField(default=False)
    last_assigned_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return self.user.username


class ReportAssignmentHistory(models.Model):
    ASSIGNMENT_TYPES = [
        ("Automatic", "Automatic"),
        ("Manual", "Manual"),
        ("Reassignment", "Reassignment"),
        ("Unassigned", "Unassigned"),
    ]

    report = models.ForeignKey(
        StolenVehicleReport,
        on_delete=models.CASCADE,
        related_name="assignment_history",
    )
    assigned_officer = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assignment_history_entries",
    )
    previous_officer = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="previous_assignment_entries",
    )
    police_station = models.ForeignKey(
        PoliceStation,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assignment_history_entries",
    )
    police_station_name = models.CharField(max_length=150, blank=True, default="")
    assigned_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="performed_assignments",
    )
    assignment_type = models.CharField(max_length=20, choices=ASSIGNMENT_TYPES)
    reason = models.TextField(blank=True, default="")
    assigned_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-assigned_at"]

    def __str__(self):
        officer_name = self.assigned_officer.username if self.assigned_officer else "Unassigned"
        return f"{self.report.report_reference_number or self.report.id} -> {officer_name} ({self.assignment_type})"


class VehicleUpdateHistory(models.Model):
    vehicle = models.ForeignKey(
        Vehicle,
        on_delete=models.CASCADE,
        related_name="update_history",
    )
    report = models.ForeignKey(
        StolenVehicleReport,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="vehicle_update_history",
    )
    updated_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="vehicle_updates",
    )
    field_name = models.CharField(max_length=50)
    old_value = models.TextField(blank=True, default="")
    new_value = models.TextField(blank=True, default="")
    notes = models.CharField(max_length=255, blank=True, default="")
    updated_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-assigned_at"] if False else ["-updated_at"]

    @property
    def display_old_value(self):
        if not self.old_value:
            return "Not Provided by Complainant"
        if self.field_name in ("chassis_number", "engine_number"):
            return mask_vehicle_number(self.old_value)
        return self.old_value

    @property
    def display_new_value(self):
        if not self.new_value:
            return "Not Provided by Complainant"
        if self.field_name in ("chassis_number", "engine_number"):
            return mask_vehicle_number(self.new_value)
        return self.new_value

    def __str__(self):
        return f"{self.vehicle.registration_number}: {self.field_name} updated"


class InvestigationAuditHistory(models.Model):
    report = models.ForeignKey(
        StolenVehicleReport,
        on_delete=models.CASCADE,
        related_name="investigation_history",
    )
    updated_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="investigation_updates",
    )
    investigating_officer_name = models.CharField(max_length=150, blank=True, default="")
    investigating_officer_designation = models.CharField(max_length=120, blank=True, default="")
    investigating_officer_badge = models.CharField(max_length=60, blank=True, default="")
    action_taken = models.TextField(blank=True, default="")
    investigation_notes = models.TextField(blank=True, default="")
    previous_investigation_notes = models.TextField(blank=True, default="")
    updated_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self):
        return f"{self.report.report_reference_number or self.report_id}: {self.investigating_officer_name or 'Investigation Update'}"

class ContactMessage(models.Model):

    name = models.CharField(
        max_length=100
    )

    email = models.EmailField()

    subject = models.CharField(
        max_length=200
    )

    message = models.TextField()

    is_read = models.BooleanField(
        default=False
    )

    admin_reply = models.TextField(
        blank=True,
        null=True
    )

    replied_at = models.DateTimeField(
        blank=True,
        null=True
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    def __str__(self):
        return f"{self.name} - {self.subject}"

class ReportMessage(models.Model):
    report = models.ForeignKey(
        StolenVehicleReport,
        on_delete=models.CASCADE,
        related_name="messages"
    )
    sender = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="sent_report_messages"
    )
    message = models.TextField()
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
=======
from django.contrib.auth.models import User
from django.db import models


class Vehicle(models.Model):
    owner = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="vehicles",
        null=True,
        blank=True
    )
    VEHICLE_TYPES = [
        ("Car", "Car"),
        ("Bike", "Bike"),
        ("Truck", "Truck"),
        ("Bus", "Bus"),
        ("Other", "Other"),
    ]

    registration_number = models.CharField(max_length=20, unique=True)
    vehicle_type = models.CharField(max_length=20, choices=VEHICLE_TYPES)
    make = models.CharField(max_length=50)
    model = models.CharField(max_length=50)
    color = models.CharField(max_length=30)
    year = models.PositiveIntegerField()
    chassis_number = models.CharField(max_length=50, unique=True)
    engine_number = models.CharField(max_length=50, unique=True)

    def __str__(self):
        return self.registration_number


class StolenVehicleReport(models.Model):
    STATUS_CHOICES = [
        ("Pending", "Pending"),
        ("Under Verification", "Under Verification"),
        ("Verified", "Verified"),
        ("Rejected", "Rejected"),
        ("Recovery Requested", "Recovery Requested"),
        ("Recovered", "Recovered"),
    ]
    vehicle = models.ForeignKey(
        Vehicle,
        on_delete=models.CASCADE,
        related_name="reports"
    )

    reported_by = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="vehicle_reports"
    )

    assigned_officer = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_reports"
    )
    
    vehicle_image = models.ImageField(
        upload_to="vehicle_images/",
        blank=True,
        null=True
    )
    document = models.FileField(
        upload_to="vehicle_documents/",
        blank=True,
        null=True
    )
    theft_date = models.DateField()
    theft_location = models.CharField(
        max_length=255
    )
    latitude = models.DecimalField(
        max_digits=10,
        decimal_places=7,
        null=True,
        blank=True
    )

    longitude = models.DecimalField(
        max_digits=10,
        decimal_places=7,
        null=True,
        blank=True
    )

    description = models.TextField()
    status = models.CharField(
        max_length=30,
        choices=STATUS_CHOICES,
        default="Pending"
    )
    officer_remarks = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.vehicle.registration_number} - {self.status}"

class Notification(models.Model):
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="notifications"
    )

    report = models.ForeignKey(
        StolenVehicleReport,
        on_delete=models.CASCADE,
        related_name="notifications"
    )

    message = models.TextField()

    is_read = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.user.username} - {self.message[:30]}"

class UserProfile(models.Model):
    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="profile"
    )

    phone_number = models.CharField(
        max_length=15
    )

    def __str__(self):
        return self.user.username

class ContactMessage(models.Model):

    name = models.CharField(
        max_length=100
    )

    email = models.EmailField()

    subject = models.CharField(
        max_length=200
    )

    message = models.TextField()

    is_read = models.BooleanField(
        default=False
    )

    admin_reply = models.TextField(
        blank=True,
        null=True
    )

    replied_at = models.DateTimeField(
        blank=True,
        null=True
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    def __str__(self):
        return f"{self.name} - {self.subject}"

class ReportMessage(models.Model):
    report = models.ForeignKey(
        StolenVehicleReport,
        on_delete=models.CASCADE,
        related_name="messages"
    )
    sender = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="sent_report_messages"
    )
    message = models.TextField()
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
>>>>>>> d0afe44a9b289cdeadb6bbb7fb45e9ba7022b1dc
        return f"Message for {self.report.vehicle.registration_number} by {self.sender.username}"