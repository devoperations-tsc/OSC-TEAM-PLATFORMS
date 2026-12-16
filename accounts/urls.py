from django.urls import path

from . import views

app_name = "accounts"

# Rutas de desarrollo: responden 404 cuando DEBUG=False.
urlpatterns = [
    path("simular/", views.simulate_user, name="simulate"),
    path("simular/salir/", views.stop_simulation, name="simulate_stop"),
]
