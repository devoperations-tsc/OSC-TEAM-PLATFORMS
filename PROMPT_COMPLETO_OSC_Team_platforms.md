# Prompt completo — OSC_Team_platforms (Etapa 1)

Pegar en Claude Code dentro de una carpeta vacía, con plan mode activado (Shift+Tab).

```
Actúa como un arquitecto de software senior y desarrollador full-stack con experiencia en portales corporativos para operación de redes y telecomunicaciones. Desarrolla la ETAPA 1 de "OSC_Team_platforms": un portal web unificado (hub de aplicaciones) que organiza las plataformas internas del equipo y redirige a ellas según el team y el rol del usuario.

Las plataformas viven en OTRAS máquinas virtuales. Este portal NO las reimplementa: solo las presenta y redirige a su URL.

Antes de escribir código, presenta un plan por fases con los archivos que vas a crear y espera mi aprobación. Después trabaja fase por fase, corriendo pruebas y haciendo un commit por fase.

## 1. Stack y convenciones
- Proyecto Django NUEVO e independiente (carpeta actual), con apps `accounts` y `portal`.
- Plantillas Django + Tailwind CSS + HTMX/Alpine.js. Sin SPA. Interfaz en español.
- SQLite en desarrollo, diseñado para migrar a PostgreSQL.
- Configuración por variables de entorno (.env); sin credenciales ni IPs hardcodeadas en el código.
- Código tipado, modular, con logging; pruebas con pytest; README con instalación y configuración.
- Estructura: config/ (settings, urls, seed_catalog.yaml), accounts/, portal/, templates/, static/, tests/.

## 2. Usuarios (modelo propio)
- Modelo de usuario personalizado (AbstractUser) en `accounts`, definido ANTES de la primera migración; configura AUTH_USER_MODEL.
- Campos propios: role (Admin, Manager, Operator, Viewer), team (FK a Team, nullable), status (Pending, Active, Suspended, Rejected), full_name opcional.
- Modelo Team con name único. Teams iniciales: NOC, O&M, OSC, PMO, SOC, TI, TSC.
- Django Admin de usuarios, tipo panel de gestión: list_display (username, email, nombre, rol, team, estado, activo); filtros por rol, team, estado, activo e is_staff; búsqueda por username/email/nombre; acciones masivas para activar y suspender. Al crear un usuario se le asigna team, rol y estado.

## 3. Modelo del portal
- Module: name, descripción, ícono, categoría, orden, is_active.
- Endpoint: module (FK), name, descripción, url, vm_host, env (prod/test), teams (M2M a Team; vacío = visible para todos), min_role, open_in_new_tab, is_active, orden.
- Todo gestionable desde el Django Admin, con filtros por módulo, team, rol mínimo y ambiente, y búsqueda por nombre/URL.
- Un módulo puede tener varias webs.

## 4. Regla de visibilidad
Rangos de rol: Viewer=1 < Operator=2 < Manager=3 < Admin=4.
Un endpoint es accesible para un usuario si:
  estado Active
  Y (el endpoint no tiene teams, O el team del usuario está entre ellos, O el usuario está explorando otra área con la opción activada)
  Y rol del usuario >= min_role.
- Vista por defecto: las webs del team del usuario.
- Selector "Ver otra área": permite a una persona de un área ver y abrir las webs de otra. Al usarlo, muestra un banner "Estás viendo: <área>" y un botón "Mi área" para volver. Se controla con el setting PORTAL_ALLOW_CROSS_TEAM_BROWSING (True por defecto).
- Los endpoints con min_role mayor al rol del usuario se muestran bloqueados (candado y tooltip con el motivo), no ocultos.
- Admin ve todo.
- Implementa la regla en un servicio único y reutilizable, con pruebas (team × rol × exploración × estado).

## 5. Redirección y auditoría
Los botones "Abrir" pasan por /go/<endpoint_id>/, que valida la regla de visibilidad, registra auditoría (usuario, endpoint, fecha, IP) y redirige a la URL. No uses iframes (la mayoría de las apps los bloquean); abre en pestaña nueva por defecto.

## 6. Interfaz
- Dashboard tipo launcher: tarjetas por módulo con ícono, descripción y cantidad de webs; buscador, filtro por categoría, favoritos por usuario, badge de ambiente (prod/test).
- Vista de módulo: lista de endpoints con nombre, descripción, VM/host, ambiente y botón "Abrir".
- Barra superior con usuario, rol, team, selector "Ver otra área" y tema claro/oscuro; navegación lateral y breadcrumbs.
- Módulo sin endpoints (SOC): estado vacío "Próximamente".
- Páginas 403/404 profesionales. Diseño sobrio, responsive y accesible.
- Health check opcional por endpoint (indicador verde/rojo, timeout corto, caché), activable por setting.

## 7. Alcance de la Etapa 1
- Sin pantalla de login real todavía. Los usuarios se crean en el admin y, para probar, un selector "simular usuario" (solo con DEBUG=True) permite cambiar de usuario/team/rol. Debe ser inaccesible con DEBUG=False.
- Comando `python manage.py seed_portal`: crea los teams, carga EXACTAMENTE el catálogo de la sección 8 y crea usuarios de demostración (uno por rol y por team principal; contraseña solo para desarrollo).
- Fuera de alcance, pero con el diseño preparado para crecer (NO implementar): login con usuario/contraseña y hash argon2, bloqueo por intentos fallidos, expiración de sesión, rate limiting, permisos extra por usuario, Nginx con auth_request como punto único de entrada, LDAP/SSO. Deja la autenticación detrás de una capa abstraída.

## 8. Catálogo inicial (guardar como config/seed_catalog.yaml)
Todos los endpoints son env=prod y se abren en pestaña nueva. `teams: []` significa visible para todos. Los teams y min_role son una propuesta y deben poder ajustarse desde el admin.

modules:
  - id: noc
    name: NOC
    icon: radar
    endpoints:
      - {name: NOC, url: "http://192.168.20.46/", vm_host: 192.168.20.46, teams: [], min_role: Viewer}
  - id: soc
    name: SOC
    icon: shield
    endpoints: []   # pendiente: URLs del SOC
  - id: monitoreo
    name: Monitoreo
    icon: activity
    endpoints:
      - {name: IBB Monitoring, url: "http://192.168.20.46:8100/", vm_host: 192.168.20.46, teams: [NOC, OSC, SOC], min_role: Viewer}
      - {name: SNMP Monitoring, url: "http://192.168.20.46:8001/", vm_host: 192.168.20.46, teams: [NOC, OSC, SOC], min_role: Viewer}
      - {name: Topología, url: "http://192.168.20.44:8080/graphs_tx_ax/", vm_host: 192.168.20.44, teams: [NOC, OSC, TI], min_role: Viewer}
  - id: reportes
    name: Reportes y calidad
    icon: file-chart
    endpoints:
      - {name: Reporter, url: "http://192.168.20.44:8080/reports_generator/login/?next=/reports_generator/", vm_host: 192.168.20.44, teams: [NOC, OSC, PMO], min_role: Operator}
      - {name: Indisponibilidad, url: "http://192.168.20.47:5000", vm_host: 192.168.20.47, teams: [NOC, OSC, PMO], min_role: Operator}
      - {name: "BW – Reporte de calidad Speedtest IBB SM v2", url: "http://10.254.31.188/yofc-operador", vm_host: 10.254.31.188, teams: [NOC, OSC, O&M], min_role: Viewer}
      - {name: "BW – Reporte de calidad Speedtest IBB LL v2", url: "http://10.254.21.188/yofc-operador", vm_host: 10.254.21.188, teams: [NOC, OSC, O&M], min_role: Viewer}
      - {name: "BW – Reporte de calidad Speedtest IBB AR v2", url: "http://10.254.11.188/yofc-operador", vm_host: 10.254.11.188, teams: [NOC, OSC, O&M], min_role: Viewer}
      - {name: "BW – Reporte de calidad Speedtest IBB AN v2", url: "http://10.254.1.188/yofc-operador", vm_host: 10.254.1.188, teams: [NOC, OSC, O&M], min_role: Viewer}
  - id: ibb
    name: IBB
    icon: network
    endpoints:
      - {name: IBBS, url: "http://10.171.8.203:8082/index.html", vm_host: 10.171.8.203, teams: [NOC, OSC, O&M], min_role: Viewer}
  - id: bms
    name: BMS
    icon: battery-charging
    endpoints:
      - {name: "BMS – Alertas", url: "http://192.168.20.47:8080/#/alertas_confirm", vm_host: 192.168.20.47, teams: [NOC, O&M], min_role: Operator}
  - id: cad
    name: CAD
    icon: drafting-compass
    endpoints:
      - {name: CAD Dashboard, url: "http://fms.yofc.com.pe:8088/cad/dashboard.html", vm_host: fms.yofc.com.pe, teams: [OSC, TI, PMO], min_role: Viewer}

## 9. Seguridad y calidad
- El README debe aclarar que ocultar o bloquear enlaces en el portal NO protege las webs de destino; el control real requiere firewall o Nginx con auth_request (Etapa 2).
- Validar URLs al guardar (solo http/https), CSRF activo, cabeceras seguras, sin secretos en el repositorio.
- Pruebas automatizadas de la regla de visibilidad, del seed y de la vista /go/.

## 10. Entregables y forma de trabajo
1. Plan por fases (espera mi aprobación).
2. Proyecto con usuario personalizado, Team, admin de usuarios, modelos del portal y seed.
3. Dashboard, vista de módulo, selector "Ver otra área" y vista /go/ con auditoría.
4. Pruebas, README e instrucciones de ejecución.
Si falta información (URLs del SOC, función de IBB, teams definitivos), usa placeholders, no inventes datos y lista las preguntas pendientes al final de cada fase.
```
