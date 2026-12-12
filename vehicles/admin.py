<<<<<<< HEAD
from django.contrib import admin
from .models import (
    ContactMessage,
    InvestigationAuditHistory,
    LocationCache,
    PoliceStation,
    ReportAssignmentHistory,
    StolenVehicleReport,
    UserProfile,
    Vehicle,
    VehicleUpdateHistory,
)


@admin.register(PoliceStation)
class PoliceStationAdmin(admin.ModelAdmin):
    list_display = ("name", "district", "police_district", "revenue_district", "state", "station_code", "villages_count", "latitude", "longitude", "is_active", "has_boundary")
    list_filter = ("state", "district", "police_district", "is_active")
    search_fields = ("name", "district", "police_district", "revenue_district", "state", "station_code")

    @admin.display(description="Villages")
    def villages_count(self, obj):
        return len(obj.jurisdiction_villages or [])

    @admin.display(boolean=True, description="Has Boundary GeoJSON")
    def has_boundary(self, obj):
        return bool(obj.jurisdiction_geojson)


@admin.register(LocationCache)
class LocationCacheAdmin(admin.ModelAdmin):
    list_display = ("cache_key", "district", "state", "latitude", "longitude", "created_at")
    search_fields = ("cache_key", "formatted_address", "district", "state")


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "phone_number", "address", "police_station", "is_available_for_assignment", "is_supervisor", "last_assigned_at")
    list_filter = ("is_available_for_assignment", "is_supervisor", "police_station")
    search_fields = ("user__username", "phone_number", "address", "police_station__name")


@admin.register(VehicleUpdateHistory)
class VehicleUpdateHistoryAdmin(admin.ModelAdmin):
    list_display = ("vehicle", "field_name", "display_old_value", "display_new_value", "updated_by", "updated_at")
    search_fields = ("vehicle__registration_number", "field_name", "updated_by__username")


@admin.register(InvestigationAuditHistory)
class InvestigationAuditHistoryAdmin(admin.ModelAdmin):
    list_display = ("report", "investigating_officer_name", "investigating_officer_designation", "updated_by", "updated_at")
    search_fields = ("report__report_reference_number", "investigating_officer_name", "investigating_officer_designation")


@admin.register(ReportAssignmentHistory)
class ReportAssignmentHistoryAdmin(admin.ModelAdmin):
    list_display = ("report", "assignment_type", "assigned_officer", "previous_officer", "police_station_name", "assigned_by", "assigned_at")
    list_filter = ("assignment_type", "assigned_at")
    search_fields = ("report__report_reference_number", "assigned_officer__username", "police_station_name")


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
        "masked_chassis_display",
        "masked_engine_display",
    )
    readonly_fields = ("masked_chassis_display", "masked_engine_display")
    search_fields = ("registration_number", "chassis_number", "engine_number")

    @admin.display(description="Chassis Number (Masked)")
    def masked_chassis_display(self, obj):
        return obj.masked_chassis_number

    @admin.display(description="Engine Number (Masked)")
    def masked_engine_display(self, obj):
        return obj.masked_engine_number


@admin.register(StolenVehicleReport)
class StolenVehicleReportAdmin(admin.ModelAdmin):
    list_display = (
        "report_reference_number",
        "vehicle",
        "reported_by",
        "district",
        "police_station",
        "assigned_officer",
        "assignment_status",
        "status",
        "fir_number",
        "is_fir_confirmed",
        "theft_date",
        "created_at",
    )
    list_filter = ("status", "assignment_status", "is_fir_confirmed", "district", "theft_date")
    readonly_fields = (
        "report_reference_number",
        "verification_reference_number",
        "fir_registered_at",
        "assigned_at",
    )
    search_fields = (
        "report_reference_number",
        "verification_reference_number",
        "fir_number",
        "district",
        "police_station",
        "vehicle__registration_number",
        "reported_by__username",
=======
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
>>>>>>> d0afe44a9b289cdeadb6bbb7fb45e9ba7022b1dc
    )