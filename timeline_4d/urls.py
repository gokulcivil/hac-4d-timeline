from django.urls import path
from . import views

urlpatterns = [
    path("", views.timeline_4d_page, name="timeline_4d_page"),
]
