from django.urls import path

from . import views

app_name = "gestion"

urlpatterns = [
    path("", views.overview_view, name="overview"),
    path("usuarios/", views.users, name="users"),
    path("usuarios/nuevo/", views.user_edit, name="user_new"),
    path("usuarios/<int:user_id>/", views.user_edit, name="user_edit"),
    path("usuarios/<int:user_id>/estado/", views.user_status, name="user_status"),
    path("usuarios/<int:user_id>/accesos/", views.grant_add, name="grant_add"),
    path("usuarios/<int:user_id>/accesos/<int:grant_id>/quitar/", views.grant_remove, name="grant_remove"),
    path("actividad/", views.activity, name="activity"),
]
