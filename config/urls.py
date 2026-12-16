"""Rutas raíz del proyecto."""
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("gestion/", include("portal.gestion.urls")),
    path("dev/", include("accounts.urls")),  # simulador: 404 si DEBUG=False
    path("", include("portal.urls")),
]
