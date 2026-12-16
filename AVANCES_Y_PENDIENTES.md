# OSC_Team_platforms — Avances y pendientes

Última actualización: 2026-11-25 · Rama de trabajo: `feat/ui-mejoras`

## Estado
- Pruebas: 228 pasan. `manage.py check` sin problemas; sin migraciones pendientes.
- BD de desarrollo: 15 módulos y 68 webs activas.
- GitHub: repositorio privado `brandontbp3/OSC_Team_platforms`, con `main` y `feat/ui-mejoras`.
- `main` sigue en la fase 6; `feat/ui-mejoras` está por delante.

## Avances

### Etapa 1 (completa, fases 1–6)
1. Proyecto Django, usuario personalizado, Team y admin de usuarios.
2. Modelos Module/Endpoint, admin del portal y `seed_portal`.
3. Servicio único de la regla de visibilidad.
4. Dashboard, vista de módulo, "Ver otra área", favoritos y simulador de usuario.
5. Auditoría de `/go/<endpoint_id>/`.
6. Health check opcional, cabeceras de seguridad y README.

### Mejoras posteriores
- Marca YOFC: paleta, Montserrat autoalojada, espacio para el logo oficial.
- Dashboard: banda de bienvenida, recientes, atajo `/`, corrección del menú móvil.
- Catálogo ampliado con 54 webs de la intranet; clasificación en lote en el admin.
- Administración dentro del portal: resumen, usuarios y actividad (solo Admin).
- Acceso extra por usuario: ver webs de otros teams sin saltar el rol mínimo.
- Interfaz: módulos agrupados por categoría, vista previa de webs.
- Accesibilidad: más contraste en los títulos del menú lateral.
- Web del SOC en el catálogo (visible para el team SOC, rol mínimo Viewer).

## Pendientes inmediatos
- [ ] Fusionar `feat/ui-mejoras` en `main` mediante pull request.
- [ ] Agregar al colaborador en GitHub (confirmar antes que puede ver las direcciones internas).
- [ ] Probar el health check con la URL HTTPS del SOC: si el certificado es autofirmado puede salir rojo.
- [ ] Añadir el logo oficial (ver `static/brand/README.md`).
- [ ] Completar descripciones: 63 de las 68 webs no tienen.

## Preguntas abiertas
- ¿Qué teams deben ver la web del SOC? Hoy solo SOC (es una suposición). Si es para todos: `teams: []`.
- ¿Hay más URLs para el módulo SOC?
- Confirmar qué teams ven cada web y su rol mínimo (los del catálogo son una propuesta).
- Función exacta del módulo IBB.
- Confirmar las categorías de los módulos (las del catálogo son una propuesta).

## Etapa 2 (diseñar para que crezca, NO implementar sin plan aprobado)
Login usuario/contraseña (argon2), bloqueo por intentos fallidos, expiración de sesión,
rate limiting, permisos extra por usuario (el acceso extra a webs de otros teams ya existe;
definir si falta algo más), auditoría de logins, Nginx con `auth_request` como punto único
de entrada, LDAP/SSO opcional. Autenticación detrás de una capa abstraída.
Según CLAUDE.md: presentar plan por fases y esperar aprobación antes de codificar.

## Cómo retomar
- Entorno: `.venv\Scripts\python.exe` (pytest no está en el Python global).
- Pruebas: `.venv\Scripts\python.exe -m pytest -q`
- Después de cada commit: `git push`.
- Recordar: ocultar enlaces en el portal NO protege las webs de destino; el control real
  requiere firewall o Nginx `auth_request` (Etapa 2).
