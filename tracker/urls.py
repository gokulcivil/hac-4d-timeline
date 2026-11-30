from django.urls import path
from . import views

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("api/schedule_hierarchy", views.api_schedule_hierarchy, name="api_schedule_hierarchy"),
    path("api/elements", views.api_elements, name="api_elements"),
    path("api/elements/by_globalid", views.api_elements_by_globalid, name="api_elements_by_globalid"),
    path("api/wbs_guids", views.api_wbs_guids, name="api_wbs_guids"),
    path("api/4d_frame", views.api_4d_frame, name="api_4d_frame"),
    path("api/progress/bulk", views.api_progress_bulk, name="api_progress_bulk"),
]
