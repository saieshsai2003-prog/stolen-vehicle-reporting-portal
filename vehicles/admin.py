from django.contrib import admin
from .models import Vehicle, StolenVehicleReport
from .models import ContactMessage


@admin.register(ContactMessage)
class ContactMessageAdmin(admin.ModelAdmin):

    list_display = (
        "name",
        "email",
        "subject",
        "is_read",
        "created_at",
    )

    list_filter = (
        "is_read",
        "created_at",
    )

    search_fields = (
        "name",
        "email",
        "subject",
        "message",
    )

    ordering = (
        "-created_at",
    )
@admin.register(Vehicle)
class VehicleAdmin(admin.ModelAdmin):
    list_display = (
        "registration_number",
        "vehicle_type",
        "make",
        "model",
        "color",
        "year",
    )
    search_fields = ("registration_number", "chassis_number", "engine_number")


@admin.register(StolenVehicleReport)
class StolenVehicleReportAdmin(admin.ModelAdmin):
    list_display = (
        "vehicle",
        "reported_by",
        "assigned_officer",
        "status",
        "theft_date",
        "created_at",
    )
    list_filter = ("status", "theft_date")
    search_fields = (
        "vehicle__registration_number",
        "reported_by__username",
    )