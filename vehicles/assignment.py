from datetime import datetime, timezone as dt_timezone

from django.contrib.auth.models import User
from django.db import transaction
from django.utils import timezone

from .models import Notification, PoliceStation, ReportAssignmentHistory, StolenVehicleReport, UserProfile


ACTIVE_WORKLOAD_STATUSES = (
    "Pending",
    "Under Verification",
    "Verified",
    "Recovery Requested",
)


def is_officer_authorized_for_report(user, report):
    """
    Enforce Police Station-based report access control:
    - Admins / staff are authorized.
    - A Police Station login account can access only reports allocated to its assigned Police Station.
    - An unassigned legacy account (no station linked yet) can access only reports directly assigned to it.
    """
    if not user or not user.is_authenticated:
        return False
    if user.is_superuser or user.is_staff:
        return True
    if not user.groups.filter(name="Officer").exists():
        return False

    profile = getattr(user, "profile", None)
    if profile and profile.police_station_id:
        if report.assigned_police_station_id is not None:
            return report.assigned_police_station_id == profile.police_station_id
        if report.police_station and profile.police_station.name.lower() == report.police_station.strip().lower():
            return True
        return report.assigned_officer_id == user.id

    return report.assigned_officer_id == user.id


def _notify_unassigned_supervisors_and_admins(report, station):
    """Notify station supervisors and active administrators when automatic allocation finds no station account."""
    msg = (
        f"Action Required: Report {report.report_reference_number or report.id} "
        f"({report.vehicle.registration_number}) is awaiting Police Station account allocation. "
        f"District: {report.district or 'Unidentified'}, "
        f"Police Station: {report.police_station or 'Unidentified'}."
    )
    notified_ids = set()

    if station:
        supervisors = User.objects.filter(
            is_active=True,
            groups__name="Officer",
            profile__police_station=station,
            profile__is_supervisor=True,
        )
        for sup in supervisors:
            Notification.objects.create(user=sup, report=report, message=msg)
            notified_ids.add(sup.id)

    admins = User.objects.filter(is_active=True, is_superuser=True)
    for admin_user in admins:
        if admin_user.id not in notified_ids:
            Notification.objects.create(user=admin_user, report=report, message=msg)
            notified_ids.add(admin_user.id)


def auto_assign_report(report_id):
    """
    Automatically assign a newly submitted report to the fairest eligible active officer
    belonging to the responsible police station using lowest active workload + round-robin.
    Uses transaction.atomic() and select_for_update() to prevent race conditions.
    """
    with transaction.atomic():
        report = (
            StolenVehicleReport.objects.select_for_update()
            .select_related("vehicle", "reported_by", "assigned_police_station")
            .get(pk=report_id)
        )

        station = report.assigned_police_station
        if station is None and report.police_station:
            qs = PoliceStation.objects.filter(is_active=True, name__iexact=report.police_station.strip())
            if report.district:
                d_qs = qs.filter(district__iexact=report.district.strip())
                if d_qs.exists():
                    qs = d_qs
            station = qs.first()

        if station is not None:
            eligible_officers = list(
                User.objects.select_for_update()
                .filter(
                    is_active=True,
                    groups__name="Officer",
                    profile__police_station=station,
                    profile__is_available_for_assignment=True,
                )
                .select_related("profile")
                .order_by("id")
            )
        else:
            eligible_officers = []

        if station is not None and eligible_officers:
            # Compute active workload for each eligible officer inside the transaction
            min_dt = datetime(1970, 1, 1, tzinfo=dt_timezone.utc)
            scored = []
            for officer in eligible_officers:
                workload = (
                    StolenVehicleReport.objects.filter(
                        assigned_officer=officer,
                        status__in=ACTIVE_WORKLOAD_STATUSES,
                    )
                    .exclude(pk=report.pk)
                    .count()
                )
                last_assigned = officer.profile.last_assigned_at or min_dt
                scored.append((workload, last_assigned, officer.id, officer))

            scored.sort(key=lambda item: (item[0], item[1], item[2]))
            best_workload, _, _, selected_officer = scored[0]

            now = timezone.now()
            report.assigned_officer = selected_officer
            report.assigned_police_station = station
            report.police_station = station.name
            if not report.district:
                report.district = station.district
            report.assignment_status = "Assigned"
            report.assigned_at = now
            report.save(
                update_fields=[
                    "assigned_officer",
                    "assigned_police_station",
                    "police_station",
                    "district",
                    "assignment_status",
                    "assigned_at",
                ]
            )

            UserProfile.objects.filter(pk=selected_officer.profile.pk).update(last_assigned_at=now)

            ReportAssignmentHistory.objects.create(
                report=report,
                assigned_officer=selected_officer,
                previous_officer=None,
                police_station=station,
                police_station_name=station.name,
                assigned_by=None,
                assignment_type="Automatic",
                reason=(
                    f"Automatically allocated to Police Station account {selected_officer.username} "
                    f"({station.name})."
                ),
            )

            Notification.objects.create(
                user=selected_officer,
                report=report,
                message=(
                    f"New stolen vehicle report {report.vehicle.registration_number} "
                    f"(Ref: {report.report_reference_number}) under {station.name} jurisdiction "
                    f"has been allocated to your Police Station."
                ),
            )
            Notification.objects.create(
                user=report.reported_by,
                report=report,
                message=(
                    f"Your stolen vehicle report {report.vehicle.registration_number} "
                    f"(Ref: {report.report_reference_number}) has been forwarded to "
                    f"{station.name} ({report.district or station.district}) for review."
                ),
            )
            return True, selected_officer, station

        # No eligible Police Station login account or unidentified jurisdiction: queue for admin allocation
        report.assigned_officer = None
        report.assigned_police_station = station
        report.assignment_status = "Awaiting Officer Assignment"
        report.assigned_at = None
        report.save(
            update_fields=[
                "assigned_officer",
                "assigned_police_station",
                "assignment_status",
                "assigned_at",
            ]
        )

        reason = (
            f"No active Police Station login account registered for {station.name}."
            if station
            else "Police station jurisdiction could not be identified automatically."
        )
        ReportAssignmentHistory.objects.create(
            report=report,
            assigned_officer=None,
            previous_officer=None,
            police_station=station,
            police_station_name=station.name if station else (report.police_station or ""),
            assigned_by=None,
            assignment_type="Unassigned",
            reason=reason,
        )

        Notification.objects.create(
            user=report.reported_by,
            report=report,
            message=(
                f"Your stolen vehicle report {report.vehicle.registration_number} "
                f"(Ref: {report.report_reference_number}) has been received and queued for "
                f"Police Station allocation."
            ),
        )
        _notify_unassigned_supervisors_and_admins(report, station)
        return False, None, station


def manual_assign_or_reassign_report(report_id, new_officer, actor_user, reason="", police_station=None):
    """
    Manually allocate or reallocate a report to a Police Station account with atomic locking and audit history.
    """
    if not new_officer or not new_officer.is_active or not new_officer.groups.filter(name="Officer").exists():
        return False, "Selected account must be an active Police Station login account."

    profile, _ = UserProfile.objects.get_or_create(user=new_officer, defaults={"phone_number": ""})
    if not profile.is_available_for_assignment:
        return False, f"Police Station account {new_officer.username} is currently marked unavailable for allocations."

    with transaction.atomic():
        report = (
            StolenVehicleReport.objects.select_for_update()
            .select_related("vehicle", "reported_by", "assigned_officer", "assigned_police_station")
            .get(pk=report_id)
        )
        previous_officer = report.assigned_officer
        now = timezone.now()

        resolved_station = police_station or profile.police_station or report.assigned_police_station
        assignment_type = "Reassignment" if previous_officer else "Manual"

        report.assigned_officer = new_officer
        if resolved_station:
            report.assigned_police_station = resolved_station
            report.police_station = resolved_station.name
            report.police_station_pending_confirmation = False
            if not report.district:
                report.district = resolved_station.district
        report.assignment_status = "Reassigned" if previous_officer else "Assigned"
        report.assigned_at = now
        report.save(
            update_fields=[
                "assigned_officer",
                "assigned_police_station",
                "police_station",
                "police_station_pending_confirmation",
                "district",
                "assignment_status",
                "assigned_at",
            ]
        )

        UserProfile.objects.filter(pk=profile.pk).update(last_assigned_at=now)

        station_name = resolved_station.name if resolved_station else (report.police_station or "")
        ReportAssignmentHistory.objects.create(
            report=report,
            assigned_officer=new_officer,
            previous_officer=previous_officer,
            police_station=resolved_station,
            police_station_name=station_name,
            assigned_by=actor_user,
            assignment_type=assignment_type,
            reason=reason.strip() or (
                f"{assignment_type} by {actor_user.username} to {new_officer.username}."
            ),
        )

        Notification.objects.create(
            user=new_officer,
            report=report,
            message=(
                f"Report {report.vehicle.registration_number} "
                f"(Ref: {report.report_reference_number}) has been assigned to you"
                + (f" ({station_name})." if station_name else ".")
            ),
        )
        if previous_officer and previous_officer.id != new_officer.id:
            Notification.objects.create(
                user=previous_officer,
                report=report,
                message=(
                    f"Report {report.vehicle.registration_number} "
                    f"(Ref: {report.report_reference_number}) has been reassigned to {new_officer.username}."
                ),
            )
        Notification.objects.create(
            user=report.reported_by,
            report=report,
            message=(
                f"Your stolen vehicle report {report.vehicle.registration_number} "
                f"(Ref: {report.report_reference_number}) has been forwarded to "
                f"{station_name or 'the responsible police station'} for investigation."
            ),
        )

    return True, f"Report assigned to {new_officer.username} successfully."
