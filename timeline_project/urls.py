from django.contrib import admin
from django.urls import path, include

urlpatterns = [
    path("admin/", admin.site.urls),
    path("viewer/", include("viewer_app.urls")),
    path("4d-timeline/", include("timeline_4d.urls")),
    path("s-curve/", include("scurve_app.urls")),
    path("", include("tracker.urls")),
]
