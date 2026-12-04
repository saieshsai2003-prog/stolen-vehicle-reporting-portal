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
        return f"Message for {self.report.vehicle.registration_number} by {self.sender.username}"