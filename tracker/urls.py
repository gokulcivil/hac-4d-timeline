from django.urls import path
from . import views

urlpatterns = [
    path("", views.p6_tracker_page, name="p6_tracker_page"),
    path("api/p6/bootstrap", views.api_p6_bootstrap, name="api_p6_bootstrap"),
    path("api/p6/full-xer", views.api_p6_full_xer, name="api_p6_full_xer"),
    path("api/p6/activity-details", views.api_p6_activity_details, name="api_p6_activity_details"),
    path("api/p6/activity", views.api_p6_activity_update, name="api_p6_activity_update"),
    path("api/p6/relationship", views.api_p6_relationship, name="api_p6_relationship"),
    path("api/p6/resource", views.api_p6_resource, name="api_p6_resource"),
    path("api/p6/import-xer", views.api_p6_import_xer, name="api_p6_import_xer"),
    path("api/schedules", views.api_schedules, name="api_schedules"),
    path("api/schedules/activate", views.api_schedules_activate, name="api_schedules_activate"),
    path("api/4d/actuals", views.api_4d_actuals, name="api_4d_actuals"),
    path("api/progress/export-excel", views.api_progress_export_excel, name="api_progress_export_excel"),
    path("api/progress/import-excel", views.api_progress_import_excel, name="api_progress_import_excel"),
    path("api/schedule/hierarchy", views.api_schedule_hierarchy, name="api_schedule_hierarchy"),
    path("api/elements", views.api_elements, name="api_elements"),
    path("api/elements/by-globalid", views.api_elements_by_globalid, name="api_elements_by_globalid"),
    path("api/wbs/guids", views.api_wbs_guids, name="api_wbs_guids"),
    path("api/wbs/info", views.api_wbs_info, name="api_wbs_info"),
    path("api/4d/frame", views.api_4d_frame, name="api_4d_frame"),
    path("api/progress/bulk", views.api_progress_bulk, name="api_progress_bulk"),
]
