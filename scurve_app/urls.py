from django.urls import path
from . import views

urlpatterns = [
    path("", views.scurve_page, name="scurve_page"),
    path("api/data", views.api_scurve_data, name="api_scurve_data"),
    path("api/upload-excel", views.api_scurve_upload_excel, name="api_scurve_upload_excel"),
]
