# OSC_Team_platforms — Portal de plataformas del equipo

## Qué es
Portal web (hub/launcher) que centraliza las plataformas internas (NOC, CAD, IBB, Reporter, BMS, etc.), alojadas en OTRAS VMs. No las reimplementa: muestra enlaces según team y rol y redirige a su URL.

## Stack y convenciones
- Proyecto Django NUEVO e independiente, con apps `accounts` y `portal`.
- Plantillas Django + Tailwind + HTMX/Alpine. Sin SPA. UI en español.
- Base de datos: SQLite en desarrollo; diseñar para migrar a PostgreSQL.
- Configuración por variables de entorno (.env); sin credenciales ni IPs hardcodeadas en el código.
- Código tipado, modular, con logging. Pruebas con pytest.
- Estructura sugerida: config/ (settings, urls, seed_catalog.yaml), accounts/, portal/, templates/, static/, tests/.

## Usuarios (modelo propio)
- Modelo de usuario personalizado (AbstractUser) en `accounts`, definido ANTES de la primera migración; configurar AUTH_USER_MODEL.
- Campos propios: role (Admin, Manager, Operator, Viewer), team (FK a Team, nullable), status (Pending, Active, Suspended, Rejected), full_name opcional.
- Modelo Team: name único. Teams iniciales: NOC, O&M, OSC, PMO, SOC, TI, TSC.
- Django Admin de usuarios: list_display (username, email, nombre, rol, team, estado, activo); filtros por rol, team, estado, activo e is_staff; búsqueda por username/email/nombre; acciones masivas para activar/suspender.
- Referencia funcional: un panel tipo admin con filtros por rol y team. No hay sistema externo que reutilizar.

## Modelo del portal (app portal)
- Module: name, descripción, ícono, categoría, orden, is_active.
- Endpoint: module (FK), name, descripción, url, vm_host, env (prod/test), teams (M2M Team, vacío = todos), min_role, open_in_new_tab, is_active, orden.
- Todo gestionable desde el Django Admin (filtros por módulo, team, rol mínimo, ambiente).
- Un módulo puede tener varias webs/endpoints.

## Regla de visibilidad
Rangos: Viewer=1 < Operator=2 < Manager=3 < Admin=4.
Un endpoint es accesible si: usuario Active Y (endpoint sin teams O team del usuario incluido O exploración de otra área activa) Y rol >= min_role.
- Vista por defecto: webs del team del usuario.
- Selector "Ver otra área": permite ver y abrir webs de otros teams (setting PORTAL_ALLOW_CROSS_TEAM_BROWSING, True por defecto), con banner "Estás viendo: <área>" y botón "Mi área".
- Endpoints con min_role mayor al rol del usuario: visibles pero bloqueados (candado + tooltip con el motivo).
- Admin ve todo.

## Redirección
Los botones "Abrir" pasan por /go/<endpoint_id>/, que valida la regla, registra auditoría (usuario, endpoint, fecha, IP) y redirige. Sin iframes; pestaña nueva por defecto.

## Alcance ETAPA 1 (actual)
- Sin pantalla de login real todavía: los usuarios se crean en el admin y, para probar, un selector "simular usuario" (solo con DEBUG=True) permite cambiar de usuario/team/rol.
- Dashboard tipo launcher: tarjetas por módulo con ícono, descripción y cantidad de webs; buscador, filtro por categoría, favoritos, badge prod/test, tema claro/oscuro, breadcrumbs, 403/404 profesionales.
- Vista de módulo: lista de endpoints con nombre, descripción, VM/host, ambiente y botón "Abrir".
- Health check opcional por endpoint (verde/rojo, timeout corto, caché), activable por setting.
- Seed: `python manage.py seed_portal` crea los teams, carga EXACTAMENTE config/seed_catalog.yaml y crea usuarios de demo (uno por rol y team principal; contraseña solo para desarrollo). SOC queda sin endpoints y se muestra como "Próximamente".

## ETAPA 2 (diseñar para que crezca, NO implementar aún)
Login con usuario/contraseña (hash argon2), bloqueo tras intentos fallidos, expiración de sesión, rate limiting, permisos extra por usuario, auditoría de logins, Nginx con auth_request como punto único de entrada, LDAP/SSO opcional. Dejar la autenticación detrás de una capa abstraída.

## Seguridad
- README debe aclarar: ocultar o bloquear enlaces en el portal NO protege las webs de destino; el control real requiere firewall o Nginx auth_request (Etapa 2).
- Validar URLs (solo http/https), CSRF activo, cabeceras seguras.
- El selector "simular usuario" debe quedar inaccesible cuando DEBUG=False.

## Cómo trabajar
- Antes de codificar: presentar plan por fases y esperar mi aprobación.
- Cambios pequeños y verificables; correr pruebas tras cada fase; un commit por fase.
- Si falta información, usar placeholders y listar preguntas al final; no inventar URLs ni teams.

## Pendientes conocidos
- URLs del módulo SOC.
- Confirmar qué teams ven cada web (los teams y min_role del seed son una propuesta).
- Función exacta de IBB.
