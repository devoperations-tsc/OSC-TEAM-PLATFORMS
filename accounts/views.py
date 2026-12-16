"""Vistas de desarrollo: selector "simular usuario" (solo DEBUG=True)."""
from __future__ import annotations

from django.contrib.auth import get_user_model
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST

from .auth import get_current_user
from .auth.simulated import clear_simulated_user, set_simulated_user, simulation_enabled
from .models import Team
from .roles import Role, Status


def _require_simulation() -> None:
    if not simulation_enabled():
        raise Http404("No encontrado")


@require_http_methods(["GET", "POST"])
def simulate_user(request: HttpRequest) -> HttpResponse:
    """Lista usuarios (filtrables por team, rol y estado) y permite actuar como uno."""
    _require_simulation()
    User = get_user_model()

    if request.method == "POST":
        user = get_object_or_404(User, pk=request.POST.get("user_id"))
        set_simulated_user(request, user)
        request.session.pop("browsing_team_id", None)  # cada usuario empieza en su área
        return redirect("portal:dashboard")

    users = User.objects.select_related("team").order_by("team__name", "username")
    team_id = request.GET.get("team", "")
    role = request.GET.get("role", "")
    status = request.GET.get("status", "")
    if team_id == "none":
        users = users.filter(team__isnull=True)
    elif team_id.isdigit():
        users = users.filter(team_id=int(team_id))
    if role in Role.values:
        users = users.filter(role=role)
    if status in Status.values:
        users = users.filter(status=status)

    return render(
        request,
        "accounts/simulate.html",
        {
            "users": users,
            "teams": Team.objects.all(),
            "roles": Role.choices,
            "statuses": Status.choices,
            "selected": {"team": team_id, "role": role, "status": status},
            "current": get_current_user(request),
        },
    )


@require_POST
def stop_simulation(request: HttpRequest) -> HttpResponse:
    _require_simulation()
    clear_simulated_user(request)
    request.session.pop("browsing_team_id", None)
    return redirect("accounts:simulate")
