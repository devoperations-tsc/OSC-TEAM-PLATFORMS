"""Modelos del portal: módulos y sus webs (endpoints)."""
from __future__ import annotations

from django.conf import settings
from django.db import models
from django.utils import timezone

from accounts.models import Team
from accounts.roles import Role

from .validators import validate_http_url


class Environment(models.TextChoices):
    PROD = "prod", "Producción"
    TEST = "test", "Pruebas"


class Module(models.Model):
    """Agrupa una o varias webs (p. ej. Monitoreo, Reportes)."""

    slug = models.SlugField("identificador", max_length=50, unique=True)
    name = models.CharField("nombre", max_length=100)
    description = models.TextField("descripción", blank=True)
    icon = models.CharField(
        "ícono", max_length=50, blank=True, help_text="Nombre de ícono Lucide, p. ej. «radar»."
    )
    category = models.CharField("categoría", max_length=50, blank=True)
    order = models.PositiveIntegerField("orden", default=0)
    is_active = models.BooleanField("activo", default=True)

    class Meta:
        ordering = ["order", "name"]
        verbose_name = "módulo"
        verbose_name_plural = "módulos"

    def __str__(self) -> str:
        return self.name


class Notice(models.TextChoices):
    """Aviso que un administrador publica sobre una web (se muestra en el Inicio)."""

    NONE = "", "Sin aviso"
    DOWN = "down", "Caída"
    MAINTENANCE = "maintenance", "En mantenimiento"
    INFO = "info", "Aviso"


class Endpoint(models.Model):
    """Una web de destino alojada en otra VM. El portal solo redirige a ella."""

    module = models.ForeignKey(
        Module, verbose_name="módulo", on_delete=models.CASCADE, related_name="endpoints"
    )
    name = models.CharField("nombre", max_length=150)
    description = models.TextField("descripción", blank=True)
    url = models.CharField("URL", max_length=500, validators=[validate_http_url])
    vm_host = models.CharField("VM / host", max_length=255, blank=True)
    env = models.CharField(
        "ambiente", max_length=10, choices=Environment.choices, default=Environment.PROD
    )
    teams = models.ManyToManyField(
        Team,
        verbose_name="teams",
        blank=True,
        related_name="endpoints",
        help_text="Vacío = visible para todos los teams.",
    )
    min_role = models.CharField(
        "rol mínimo", max_length=20, choices=Role.choices, default=Role.VIEWER
    )
    open_in_new_tab = models.BooleanField("abrir en pestaña nueva", default=True)
    is_active = models.BooleanField("activo", default=True)
    order = models.PositiveIntegerField("orden", default=0)
    notice = models.CharField(
        "aviso",
        max_length=20,
        choices=Notice.choices,
        default=Notice.NONE,
        blank=True,
        help_text="Con un aviso, la web aparece en las notificaciones del Inicio.",
    )
    notice_text = models.CharField(
        "mensaje del aviso",
        max_length=200,
        blank=True,
        help_text="Ej.: «Sin servicio desde las 10:00, en revisión».",
    )
    notice_updated_at = models.DateTimeField("aviso actualizado", null=True, blank=True)
    # Para las notificaciones del Inicio («web nueva», «web retirada»). Las webs de la
    # carga inicial no tienen fecha de alta: no se anuncian como nuevas.
    created_at = models.DateTimeField("agregada", null=True, blank=True, editable=False)
    deactivated_at = models.DateTimeField("retirada", null=True, blank=True, editable=False)

    class Meta:
        ordering = ["module__order", "order", "name"]
        verbose_name = "endpoint"
        verbose_name_plural = "endpoints"
        constraints = [
            models.UniqueConstraint(fields=["module", "name"], name="uniq_endpoint_name_per_module"),
        ]

    def __str__(self) -> str:
        return f"{self.module.name} · {self.name}"

    # False solo en cargas masivas (seed inicial): no marca fechas de alta ni de baja.
    track_changes = True

    @classmethod
    def from_db(cls, db, field_names, values):  # noqa: ANN001, ANN206
        instance = super().from_db(db, field_names, values)
        data = instance.__dict__
        instance._saved_notice = (data.get("notice"), data.get("notice_text"))
        instance._saved_active = data.get("is_active")
        return instance

    def save(self, *args, **kwargs) -> None:  # noqa: ANN002, ANN003
        now = timezone.now()
        stamped: set[str] = set()
        # Fecha del aviso: cambia solo cuando cambia el aviso o su mensaje.
        current = (self.notice, self.notice_text)
        if current != getattr(self, "_saved_notice", (Notice.NONE, "")):
            self.notice_updated_at = now if self.notice else None
            stamped.add("notice_updated_at")
        if self.track_changes:
            if self._state.adding and self.created_at is None:
                self.created_at = now
            # Alta / baja: se registra cuándo se desactiva una web (y se borra al reactivarla).
            was_active = getattr(self, "_saved_active", None)
            if was_active is not None and was_active != self.is_active:
                self.deactivated_at = None if self.is_active else now
                stamped.add("deactivated_at")
        if kwargs.get("update_fields") is not None:
            kwargs["update_fields"] = {*kwargs["update_fields"], *stamped}
        was_adding = self._state.adding
        previous_notice = getattr(self, "_saved_notice", (Notice.NONE, ""))
        was_active = getattr(self, "_saved_active", None)
        super().save(*args, **kwargs)
        self._saved_notice = current
        self._saved_active = self.is_active
        if self.track_changes:
            self._record_history(was_adding, previous_notice, was_active)

    def _record_history(self, was_adding: bool, previous_notice: tuple[str, str], was_active: bool | None) -> None:
        """Deja constancia en el historial de notificaciones de lo que acaba de cambiar."""
        events: list[tuple[str, str]] = []
        if was_adding:
            events.append((NotificationKind.ADDED, ""))
        elif was_active is not None and was_active != self.is_active:
            events.append((NotificationKind.ADDED if self.is_active else NotificationKind.REMOVED, ""))
        if (self.notice, self.notice_text) != previous_notice:
            if self.notice:
                events.append((self.notice, self.notice_text))
            elif previous_notice[0]:
                events.append((NotificationKind.RESOLVED, ""))
        for kind, message in events:
            NotificationEvent.record(self, kind, message)

    @property
    def address(self) -> str:
        """Host y puerto tal como están en la URL (p. ej. «10.171.5.23:5001»).

        Es lo que se muestra en las tarjetas: sale de la URL real, así nunca queda
        desactualizado ni sin puerto como podía pasar con «VM / host».
        """
        from urllib.parse import urlsplit

        parts = urlsplit(self.url)
        if not parts.hostname:
            return self.vm_host
        # Sin puerto en la URL se usa el de su esquema (80 http, 443 https), y se muestra igual.
        port = parts.port or {"http": 80, "https": 443}.get(parts.scheme)
        return f"{parts.hostname}:{port}" if port else parts.hostname

    @property
    def has_notice(self) -> bool:
        return bool(self.notice)


class Favorite(models.Model):
    """Web marcada como favorita por un usuario."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="usuario",
        on_delete=models.CASCADE,
        related_name="favorites",
    )
    endpoint = models.ForeignKey(
        Endpoint, verbose_name="endpoint", on_delete=models.CASCADE, related_name="favorited_by"
    )
    created_at = models.DateTimeField("creado", auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "favorito"
        verbose_name_plural = "favoritos"
        constraints = [
            models.UniqueConstraint(fields=["user", "endpoint"], name="uniq_favorite_user_endpoint"),
        ]

    def __str__(self) -> str:
        return f"{self.user} ★ {self.endpoint}"


class EndpointGrant(models.Model):
    """Acceso extra: un usuario ve una web aunque no sea de su team.

    No vence y NO salta el rol mínimo de la web (si el rol no alcanza, sigue bloqueada).
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="usuario",
        on_delete=models.CASCADE,
        related_name="endpoint_grants",
    )
    endpoint = models.ForeignKey(
        Endpoint, verbose_name="web", on_delete=models.CASCADE, related_name="grants"
    )
    granted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="concedido por",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    reason = models.CharField("motivo", max_length=255, blank=True)
    created_at = models.DateTimeField("concedido", auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "acceso extra"
        verbose_name_plural = "accesos extra"
        constraints = [
            models.UniqueConstraint(fields=["user", "endpoint"], name="uniq_grant_user_endpoint"),
        ]

    def __str__(self) -> str:
        return f"{self.user} → {self.endpoint}"


class AccessLog(models.Model):
    """Auditoría de /go/: quién intentó abrir qué web, cuándo y desde qué IP.

    Guarda copias del nombre de usuario, del endpoint y de la URL para que el
    registro siga siendo legible aunque luego se borren o cambien.
    """

    created_at = models.DateTimeField("fecha", auto_now_add=True, db_index=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="usuario",
        null=True,
        on_delete=models.SET_NULL,
        related_name="access_logs",
    )
    username = models.CharField("usuario (copia)", max_length=150)
    endpoint = models.ForeignKey(
        Endpoint,
        verbose_name="endpoint",
        null=True,
        on_delete=models.SET_NULL,
        related_name="access_logs",
    )
    endpoint_name = models.CharField("endpoint (copia)", max_length=255)
    url = models.CharField("URL", max_length=500)
    ip_address = models.GenericIPAddressField("IP", null=True, blank=True)
    allowed = models.BooleanField("permitido", db_index=True)
    reason = models.CharField("motivo", max_length=255, blank=True)
    browsing_team = models.ForeignKey(
        Team,
        verbose_name="área explorada",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )

    class Meta:
        ordering = ["-created_at", "-pk"]
        verbose_name = "registro de acceso"
        verbose_name_plural = "registros de acceso"

    def __str__(self) -> str:
        result = "permitido" if self.allowed else "denegado"
        return f"{self.created_at:%Y-%m-%d %H:%M} {self.username} -> {self.endpoint_name} ({result})"


class NotificationKind(models.TextChoices):
    DOWN = "down", "Caída"
    MAINTENANCE = "maintenance", "Mantenimiento"
    INFO = "info", "Aviso"
    RESOLVED = "resolved", "Restablecida"
    ADDED = "added", "Nueva"
    REMOVED = "removed", "Retirada"


class NotificationEvent(models.Model):
    """Historial de notificaciones del Inicio: cada caída, restablecimiento, alta o baja.

    Guarda el nombre de la web y del módulo para que el historial se lea igual aunque
    la web se renombre o se borre después.
    """

    endpoint = models.ForeignKey(
        Endpoint, on_delete=models.SET_NULL, null=True, blank=True, related_name="notification_events"
    )
    endpoint_name = models.CharField("web", max_length=150)
    module_name = models.CharField("módulo", max_length=100, blank=True)
    kind = models.CharField("tipo", max_length=20, choices=NotificationKind.choices)
    message = models.CharField("mensaje", max_length=200, blank=True)
    created_at = models.DateTimeField("fecha", default=timezone.now, db_index=True)

    class Meta:
        ordering = ("-created_at", "-pk")
        verbose_name = "notificación"
        verbose_name_plural = "historial de notificaciones"

    def __str__(self) -> str:
        return f"{self.get_kind_display()}: {self.endpoint_name}"

    @property
    def local_date(self):  # noqa: ANN201
        """Día en la hora local (para agrupar el historial por día)."""
        return timezone.localdate(self.created_at)

    @classmethod
    def record(cls, endpoint: Endpoint, kind: str, message: str = "") -> NotificationEvent:
        return cls.objects.create(
            endpoint=endpoint,
            endpoint_name=endpoint.name,
            module_name=endpoint.module.name if endpoint.module_id else "",
            kind=kind,
            message=message,
        )
