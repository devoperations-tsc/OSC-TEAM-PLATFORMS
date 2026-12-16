"""Fixtures compartidas."""
from __future__ import annotations

import io
from collections.abc import Callable

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import Client

from accounts.auth.simulated import SESSION_KEY

User = get_user_model()


@pytest.fixture
def seeded(db, settings) -> None:  # noqa: ANN001
    """Base con teams, catálogo real y usuarios de demo."""
    settings.SEED_DEMO_PASSWORD = ""
    call_command("seed_portal", "--demo-users", stdout=io.StringIO())


@pytest.fixture
def act_as(client: Client, settings) -> Callable[[str], Client]:  # noqa: ANN001
    """Simula a un usuario por username (activa DEBUG, como en desarrollo)."""

    def _act_as(username: str) -> Client:
        settings.DEBUG = True
        user = User.objects.get(username=username)
        session = client.session
        session[SESSION_KEY] = user.pk
        session.save()
        return client

    return _act_as
