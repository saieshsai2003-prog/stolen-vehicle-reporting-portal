<<<<<<< HEAD
from django.urls import path
from . import views

urlpatterns = [
    path("", views.home_view, name="home"),
    path("login/", views.login_view, name="login"),
    path("register/", views.register_view, name="register"),
    path("forgot-password/",views.forgot_password_view,name="forgot_password"),
    path("logout/", views.logout_view, name="logout"),
    path("admin-dashboard/", views.admin_dashboard, name="admin_dashboard"),
    path("officer-dashboard/", views.officer_dashboard, name="officer_dashboard"),
    path("user-dashboard/", views.user_dashboard, name="user_dashboard"),
    path("add-vehicle/", views.add_vehicle, name="add_vehicle"),
    path("my-vehicles/", views.my_vehicles, name="my_vehicles"),
    path("vehicle/<int:vehicle_id>/",views.vehicle_detail,name="vehicle_detail"),
    path("report-vehicle/", views.report_vehicle, name="report_vehicle"),
    path("api/detect-jurisdiction/", views.detect_jurisdiction_api, name="detect_jurisdiction_api"),
    path("api/lookup-vehicle/", views.lookup_vehicle_api, name="lookup_vehicle_api"),
    path("my-reports/", views.my_reports, name="my_reports"),
    path("report/<int:report_id>/", views.user_report_detail, name="user_report_detail"),
    path("report/<int:report_id>/fir-pdf/", views.download_fir_pdf, name="download_fir_pdf"),
    path("officer-reports/",views.officer_reports, name="officer_reports"),
    path("officer-report/<int:report_id>/",views.officer_report_detail,name="officer_report_detail"),
    path("officer-report/<int:report_id>/pdf/",views.officer_report_pdf,name="officer_report_pdf"),
    path("request-recovery/<int:report_id>/",views.request_recovery,name="request_recovery"),
    path("confirm-recovery/<int:report_id>/",views.confirm_recovery,name="confirm_recovery"),
    path("search-vehicle/",views.search_vehicle,name="search_vehicle"),
    path("admin-reports/",views.admin_reports,name="admin_reports"),
    path("admin-report/<int:report_id>/",views.admin_report_detail,name="admin_report_detail"),
    path("admin-police-stations/",views.admin_police_stations,name="admin_police_stations"),
    path("admin-police-stations/<int:station_id>/create-officer/",views.admin_create_station_officer,name="admin_create_station_officer"),
    path("admin-officer/<int:officer_id>/edit/",views.admin_edit_officer,name="admin_edit_officer"),
    path("add-officer/",views.add_officer,name="add_officer"),
    path("manage-officers/",views.manage_officers,name="manage_officers"),
    path("toggle-officer/<int:officer_id>/",views.toggle_officer,name="toggle_officer"),
    path("mark-read/", views.mark_notifications_read, name="mark_read"),
    path("mark-notifications-read/",views.mark_notifications_read,name="mark_notifications_read"),
    path("profile/", views.user_profile, name="user_profile"),
    path("edit-profile/",views.edit_profile,name="edit_profile"),
    path("remove-vehicle/<int:vehicle_id>/",views.remove_vehicle,name="remove_vehicle"),
    path("about/", views.about_view, name="about"),
    path("contact/", views.contact_view, name="contact"),
    path("reply-contact/<int:message_id>/",views.reply_contact_message,name="reply_contact_message"),
    path(
    "officer-profile/",
    views.officer_profile,
    name="officer_profile"
),

path(
    "officer-change-password/",
    views.officer_change_password,
    name="officer_change_password"
),
path("send-report-message/<int:report_id>/", views.send_report_message, name="send_report_message"),
=======
from django.urls import path
from . import views

urlpatterns = [
    path("", views.home_view, name="home"),
    path("login/", views.login_view, name="login"),
    path("register/", views.register_view, name="register"),
    path("forgot-password/",views.forgot_password_view,name="forgot_password"),
    path("logout/", views.logout_view, name="logout"),
    path("admin-dashboard/", views.admin_dashboard, name="admin_dashboard"),
    path("officer-dashboard/", views.officer_dashboard, name="officer_dashboard"),
    path("user-dashboard/", views.user_dashboard, name="user_dashboard"),
    path("add-vehicle/", views.add_vehicle, name="add_vehicle"),
    path("my-vehicles/", views.my_vehicles, name="my_vehicles"),
    path("vehicle/<int:vehicle_id>/",views.vehicle_detail,name="vehicle_detail"),
    path("report-vehicle/", views.report_vehicle, name="report_vehicle"),
    path("my-reports/", views.my_reports, name="my_reports"),
    path("officer-reports/",views.officer_reports, name="officer_reports"),
    path("officer-report/<int:report_id>/",views.officer_report_detail,name="officer_report_detail"),
    path("officer-report/<int:report_id>/pdf/",views.officer_report_pdf,name="officer_report_pdf"),
    path("request-recovery/<int:report_id>/",views.request_recovery,name="request_recovery"),
    path("confirm-recovery/<int:report_id>/",views.confirm_recovery,name="confirm_recovery"),
    path("search-vehicle/",views.search_vehicle,name="search_vehicle"),
    path("admin-reports/",views.admin_reports,name="admin_reports"),
    path("admin-report/<int:report_id>/",views.admin_report_detail,name="admin_report_detail"),
    path("add-officer/",views.add_officer,name="add_officer"),
    path("manage-officers/",views.manage_officers,name="manage_officers"),
    path("toggle-officer/<int:officer_id>/",views.toggle_officer,name="toggle_officer"),
    path("mark-read/", views.mark_notifications_read, name="mark_read"),
    path("mark-notifications-read/",views.mark_notifications_read,name="mark_notifications_read"),
    path("profile/", views.user_profile, name="user_profile"),
    path("edit-profile/",views.edit_profile,name="edit_profile"),
    path("remove-vehicle/<int:vehicle_id>/",views.remove_vehicle,name="remove_vehicle"),
    path("about/", views.about_view, name="about"),
    path("contact/", views.contact_view, name="contact"),
    path("reply-contact/<int:message_id>/",views.reply_contact_message,name="reply_contact_message"),
    path(
    "officer-profile/",
    views.officer_profile,
    name="officer_profile"
),

path(
    "officer-change-password/",
    views.officer_change_password,
    name="officer_change_password"
),
path("send-report-message/<int:report_id>/", views.send_report_message, name="send_report_message"),
>>>>>>> d0afe44a9b289cdeadb6bbb7fb45e9ba7022b1dc
]