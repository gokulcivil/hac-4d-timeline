from django.urls import path
from . import views

urlpatterns = [
    path("", views.scurve_page, name="scurve_page"),
]
