# OSC_Team_platforms — Portal de plataformas del equipo

Portal web (hub / launcher) que reúne en un solo lugar las plataformas internas del
equipo (NOC, Monitoreo, Reportes, IBB, BMS, CAD…). Las plataformas viven en **otras
máquinas virtuales**: el portal no las reimplementa, solo muestra los enlaces que
corresponden al team y rol de cada usuario y redirige a su URL.

Estado: **Etapa 1** completa (sin login real; ver [Alcance](#alcance-de-la-etapa-1)).

---

## ⚠️ Aviso de seguridad: el portal NO protege las webs de destino

Ocultar o bloquear un enlace en el portal **no impide** que alguien abra esa web
escribiendo su dirección directamente en el navegador. El portal organiza y audita
los accesos que pasan por él; no es un control de acceso.

El control real de quién puede entrar a cada plataforma requiere, fuera de este
proyecto:

- **firewall / reglas de red** que limiten quién llega a cada VM, o
- **Nginx con `auth_request`** como punto único de entrada (previsto para la Etapa 2), y
- la autenticación propia de cada plataforma.

---

## Requisitos

- Python 3.12 o superior (desarrollado con 3.13).
- No requiere Node.js ni acceso a Internet en ejecución: Tailwind, HTMX, Alpine.js y
  los íconos se sirven desde el propio portal.

## Instalación (Windows / PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt

Copy-Item .env.example .env
# Generar una clave y pegarla en DJANGO_SECRET_KEY dentro de .env:
.venv\Scripts\python -c "from django.core.management.utils import get_random_secret_key as g; print(g())"

.venv\Scripts\python manage.py migrate
.venv\Scripts\python manage.py seed_portal
.venv\Scripts\python manage.py runserver
```

En Linux/macOS es igual cambiando `.venv\Scripts\python` por `.venv/bin/python` y
`Copy-Item` por `cp`.

Luego abre <http://127.0.0.1:8000/>.

- Con `DJANGO_DEBUG=True` aparece el selector **"Simular usuario"**: elige un usuario
  de demo (por ejemplo `noc_viewer`) y entras al portal con su team y rol.
- El panel de administración está en <http://127.0.0.1:8000/admin/>. El seed crea el
  superusuario `admin` **sin contraseña utilizable**; asígnale una con
  `python manage.py changepassword admin`.

## Configuración (`.env`)

Toda la configuración sale de variables de entorno. `.env` no se versiona;
`.env.example` documenta cada variable.

| Variable | Por defecto | Para qué sirve |
|---|---|---|
| `DJANGO_SECRET_KEY` | — (obligatoria) | Clave secreta de Django. |
| `DJANGO_DEBUG` | `False` | `True` solo en desarrollo. Habilita el simulador de usuario. |
| `PORTAL_SIMULATED_DEFAULT_USER` | `om_admin` | Solo con `DEBUG=True`: usuario de demo con el que se entra si aún no se eligió uno. Vacío = mostrar el selector. |
| `DJANGO_ALLOWED_HOSTS` | `localhost,127.0.0.1` | Nombres/IPs con los que se accede al portal. |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | vacío | Orígenes confiables si hay proxy/HTTPS. |
| `DJANGO_TIME_ZONE` | `America/Lima` | Zona horaria. |
| `DJANGO_LOG_LEVEL` | `INFO` | Nivel de log de `accounts` y `portal`. |
| `DATABASE_URL` | SQLite local | Ej.: `postgres://usuario:clave@host:5432/base`. |
| `DJANGO_SECURE_COOKIES`, `DJANGO_SSL_REDIRECT`, `DJANGO_HSTS_SECONDS` | desactivados | Activar al servir por HTTPS. |
| `PORTAL_ALLOW_CROSS_TEAM_BROWSING` | `True` | Habilita el selector "Ver otra área". |
| `PORTAL_TRUST_X_FORWARDED_FOR` | `False` | `True` solo detrás de un proxy propio (para auditar la IP real). |
| `PORTAL_HEALTHCHECK_ENABLED` | `False` | Indicador verde/rojo por web. |
| `PORTAL_HEALTHCHECK_TIMEOUT` | `2.0` | Segundos de espera por web. |
| `PORTAL_HEALTHCHECK_CACHE_SECONDS` | `60` | Tiempo que se reutiliza el resultado. |
| `PORTAL_HEALTHCHECK_VERIFY_TLS` | `True` | `False` si las webs usan certificados autofirmados. |
| `PORTAL_CSP_ENABLED` | `True` | Cabecera Content-Security-Policy. |
| `PORTAL_AUTH_PROVIDER` | simulador | Proveedor de autenticación (ver Etapa 2). |
| `SEED_DEMO_PASSWORD` | vacío | Contraseña de los usuarios de demo. Solo desarrollo. |

## Datos iniciales: `seed_portal`

```powershell
.venv\Scripts\python manage.py seed_portal
```

- Crea los teams iniciales: NOC, O&M, OSC, PMO, SOC, TI, TSC.
- Carga el catálogo de `config/seed_catalog.yaml` (módulos y webs).
- Con `DEBUG=True` crea usuarios de demostración: uno por rol y team
  (`noc_viewer`, `om_operator`, `osc_manager`, `ti_admin`…) más el superusuario `admin`.

Comportamiento:

- **Es idempotente**: se puede ejecutar varias veces.
- **No pisa lo existente**: si ajustaste teams o rol mínimo de una web en el admin,
  volver a ejecutarlo conserva tus cambios. `--reset` restaura los valores del YAML.
- `--demo-users` / `--no-demo-users` fuerzan o evitan la creación de usuarios de demo.
- `--catalog RUTA` usa otro archivo YAML.
- Un catálogo inválido (team inexistente, rol desconocido, URL que no sea http/https)
  detiene el seed sin dejar datos a medias.

## Cómo funciona

### Usuarios, teams y roles

Modelo de usuario propio (`accounts.User`) con `team`, `role`, `status` y `full_name`.
Se gestionan en **Admin → Usuarios**, con filtros por rol, team y estado, y acciones
masivas para activar y suspender.

Rangos de rol: `Viewer (1) < Operator (2) < Manager (3) < Admin (4)`.

### Regla de visibilidad

Una web es accesible para un usuario si:

1. su estado es **Active** (y la cuenta está habilitada), **y**
2. la web no tiene teams asignados (visible para todos), **o** el team del usuario
   está entre ellos, **o** el usuario está explorando otra área que sí la incluye, **y**
3. su rol es igual o superior al rol mínimo de la web.

Además:

- Las webs cuyo rol mínimo supera al del usuario se muestran **bloqueadas** (candado
  con el motivo), no ocultas.
- Los usuarios con rol **Admin** ven todo.
- **"Ver otra área"** permite ver y abrir las webs de otro team; muestra el banner
  "Estás viendo: <área>" y el botón "Mi área". El rol mínimo se sigue exigiendo.
  Se desactiva con `PORTAL_ALLOW_CROSS_TEAM_BROWSING=False`.

La regla vive en un único lugar: `portal/services/visibility.py`. El dashboard, la
vista de módulo y la redirección la consultan; ninguna plantilla decide por su cuenta.

### Redirección y auditoría

Los botones "Abrir" no enlazan directo a la web: pasan por `/go/<id>/`, que vuelve a
validar la regla, registra el intento y redirige (pestaña nueva por defecto, sin iframes).

Cada intento, permitido o denegado, queda en **Admin → Registros de acceso** con
usuario, web, fecha, IP, resultado y motivo. Los registros son de solo lectura.

### Health check (opcional)

Con `PORTAL_HEALTHCHECK_ENABLED=True`, la vista de módulo muestra un indicador
"En línea" / "Sin respuesta" por web. La comprobación la hace **el servidor del
portal**, con timeout corto y caché: que el servidor llegue a una web no garantiza que
el equipo del usuario también llegue.

### Gestión del catálogo

Módulos y webs se administran en **Admin → Módulos / Endpoints**: nombre, descripción,
ícono ([Lucide](https://lucide.dev/icons/), por nombre), categoría, orden, URL, VM/host,
ambiente (prod/test), teams, rol mínimo y pestaña nueva. Un módulo sin webs activas se
muestra como "Próximamente".

## Alcance de la Etapa 1

Incluye: usuario propio, teams, catálogo, regla de visibilidad, dashboard con buscador,
filtro por categoría, favoritos, «Abiertas recientemente» (sale del registro de accesos),
atajo `/` al buscador, vista de módulo, "Ver otra área", redirección auditada,
tema claro/oscuro, páginas 403/404/500 y health check opcional.

**No incluye login real.** Para probar existe el selector "Simular usuario"
(`/dev/simular/`), que solo funciona con `DJANGO_DEBUG=True`. Con `DEBUG=False`:

- las rutas del simulador responden 404;
- el portal responde 403 "Autenticación no disponible", aunque haya quedado una sesión
  simulada guardada.

Por eso la Etapa 1 **no está pensada para exponerse a usuarios finales**: sirve para
validar el catálogo, la regla de visibilidad y la interfaz.

## Administración del portal (`/gestion/`)

Visible solo para usuarios con rol **Admin** (el resto recibe 403). Aparece en el menú lateral:

- **Resumen**: usuarios por estado, aperturas de hoy y de 7 días, intentos denegados, webs más abiertas y usuarios sin actividad.
- **Usuarios**: lista con filtros (rol, team, estado, búsqueda), último acceso y aperturas de 30 días; alta, edición, suspender y activar. No concede acceso al admin de Django (`is_staff`/`is_superuser` solo se cambian en `/admin/`) y un Admin no puede suspenderse ni quitarse el rol a sí mismo. Los usuarios nuevos no tienen contraseña hasta la Etapa 2.
- **Actividad**: registro de `/go/` con filtros (usuario, web, team, resultado, fechas) y exportación a CSV.

- **Acceso extra por usuario**: en la ficha de un usuario se le pueden agregar webs de otros teams (con motivo opcional). Aparecen en su inicio, no vencen y **no saltan el rol mínimo** de la web (si su rol no alcanza, se muestra bloqueada). Se retiran con «Quitar». También se gestionan en `/admin/` (Portal → Accesos extra). Es una ampliación de lo que el portal muestra; no da permisos dentro de la web de destino.

Alcance: solo se ve lo que ocurre **en el portal** (quién abrió o intentó abrir qué web). Lo que el usuario hace dentro de las webs de destino no se registra; "actividad reciente" no equivale a "conectado ahora". Para eso hace falta Nginx `auth_request` o SSO/API en cada web (Etapa 2).

## Etapa 2 (prevista, no implementada)

- Login con usuario y contraseña (hash argon2), bloqueo tras intentos fallidos,
  expiración de sesión, rate limiting y auditoría de logins.
- Permisos extra por usuario.
- Nginx con `auth_request` como punto único de entrada a las plataformas.
- LDAP / SSO opcional.

El código ya está preparado: las vistas no leen la sesión directamente, sino que piden
el usuario a `accounts.auth.get_current_user()`. Para añadir login real basta con
escribir un proveedor nuevo (una clase con `get_user(request)`) y apuntar
`PORTAL_AUTH_PROVIDER` a él; las vistas no cambian.

## Pruebas

```powershell
.venv\Scripts\python -m pytest
```

Cubren el modelo de usuario y el admin, el seed, la regla de visibilidad
(team × rol × exploración × estado), las vistas, la redirección `/go/` con su
auditoría, el health check y las cabeceras de seguridad.

## Estilos (Tailwind)

El CSS compilado (`static/css/app.css`) está versionado, así que no hace falta
compilar para ejecutar el portal. Si cambias clases en las plantillas, recompila:

```powershell
.venv\Scripts\tailwindcss -i assets/tailwind.css -o static/css/app.css --minify
```

La primera vez, `pytailwindcss` descarga el ejecutable de Tailwind (requiere Internet).

## Marca YOFC

La interfaz sigue la YOFC Brand Guideline 2021.11. Los tokens están en
`assets/tailwind.css` y son los únicos colores disponibles (la paleta por defecto de
Tailwind está desactivada):

| Uso | Token | Color |
|---|---|---|
| Acción principal (botones, enlaces, selección) | `brand` | Rosa `#CE0F69` |
| Información (banner de área, foco) | `info` | Azul `#009CDE` |
| Éxito (badge PROD, "En línea") | `success` | Verde `#A5C84B` |
| Alertas (badge TEST, franja de simulación) | `warning` | Amarillo `#FFB932` |
| Texto y neutros | `ink-*` | Negro y grises `#58595B`, `#808285`, `#A7A9AC` |

- **Tipografía:** Montserrat autoalojada (`static/fonts/`, licencia OFL), con los pesos
  de la guía: H1 200, títulos 700, cuerpo 300 y texto secundario 400.
- **Contraste:** verde y amarillo se usan solo como fondo o acento, nunca como texto
  sobre blanco; el azul, solo en elementos de interfaz.
- **Logo:** no se incluye. La guía prohíbe recrearlo, así que el portal muestra el SVG
  oficial solo cuando se copia en `static/brand/` (ver `static/brand/README.md`).

Puntos que la guía no define y que deben cerrarse con el área de marca:

1. **Color de error** distinto del rosa primario (hoy `danger` `#B42318`, provisional).
2. **Paleta del tema oscuro** (hoy negro y tonos derivados del negro).
3. **Neutros claros** para fondos y bordes (hoy tints de negro `#F7F7F7`–`#D1D3D4`).
4. **Logo sin slogan** para espacios reducidos como la barra lateral.

## Estructura

```
config/      settings, urls, middleware de cabeceras, seed_catalog.yaml
accounts/    User, Team, roles, admin de usuarios
  auth/      capa de autenticación (proveedor simulado en la Etapa 1)
portal/      Module, Endpoint, Favorite, AccessLog, vistas y admin
  services/  visibility (regla), launcher (interfaz), audit, health, seed
  icons/     sprite de íconos Lucide
templates/   plantillas Django
static/      CSS compilado, JS propio, HTMX y Alpine
assets/      fuente de Tailwind
tests/       pruebas pytest
```

## Paso a PostgreSQL

1. Instalar el driver: `pip install "psycopg[binary]"`.
2. Definir `DATABASE_URL=postgres://usuario:clave@host:5432/base` en `.env`.
3. Ejecutar `python manage.py migrate` y `python manage.py seed_portal`.

Los modelos no usan nada específico de SQLite.

## Notas para un despliegue futuro

- `DJANGO_DEBUG=False`, `DJANGO_ALLOWED_HOSTS` con el nombre real y una
  `DJANGO_SECRET_KEY` propia del entorno.
- Ejecutar `python manage.py collectstatic` y servir `staticfiles/` con Nginx: con
  `DEBUG=False` Django no sirve archivos estáticos.
- Usar un servidor WSGI (gunicorn, waitress…) en lugar de `runserver`.
- Si se sirve por HTTPS: `DJANGO_SECURE_COOKIES=True`, `DJANGO_SSL_REDIRECT=True` y
  `DJANGO_HSTS_SECONDS`.
- Detrás de Nginx: `PORTAL_TRUST_X_FORWARDED_FOR=True` para auditar la IP real.
- El health check con varios procesos necesita una caché compartida (Redis/Memcached);
  con la caché en memoria por defecto cada proceso guarda la suya.

## Seguridad aplicada

- Solo se aceptan URLs `http`/`https`, al guardar y de nuevo al redirigir.
- CSRF activo en todos los formularios; sin scripts en línea ni recursos externos.
- Cabeceras: Content-Security-Policy, X-Frame-Options, X-Content-Type-Options,
  Referrer-Policy y Permissions-Policy.
- Sin credenciales ni secretos en el repositorio. Las IPs de las plataformas están
  solo en `config/seed_catalog.yaml` (datos, no código); conviene mantener el
  repositorio privado.

## Pendientes

- Módulo SOC: solo tiene la web de login (`https://10.171.5.23:8005/login`), visible para el team SOC; confirmar si otros teams deben verla y si hay más URLs.
- Confirmar qué teams ven cada web y su rol mínimo: los del catálogo son una propuesta.
- Función exacta del módulo IBB y descripciones de módulos y webs (el catálogo no las trae).
- Categorías de los módulos (vacías; el filtro por categoría aparece al asignarlas).
