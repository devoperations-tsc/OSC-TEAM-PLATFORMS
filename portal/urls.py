from django.urls import path

from . import views

app_name = "portal"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("m/<slug:slug>/", views.module_detail, name="module_detail"),
    path("area/", views.set_area, name="set_area"),
    path("favoritos/", views.favorites_section, name="favorites_section"),
    path("notificaciones/", views.notification_history, name="notification_history"),
    path("favoritos/<int:endpoint_id>/", views.toggle_favorite, name="toggle_favorite"),
    path("go/<int:endpoint_id>/", views.go, name="go"),
    path("health/<int:endpoint_id>/", views.endpoint_health, name="endpoint_health"),
]
