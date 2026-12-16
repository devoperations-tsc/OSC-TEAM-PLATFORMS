# Cómo empezar en Claude Code

```bash
mkdir osc_team_platforms && cd osc_team_platforms
git init
mkdir config
# copiar aquí: CLAUDE.md  y  config/seed_catalog.yaml
claude
```

Activa el *plan mode* con Shift+Tab y pega este prompt:

```
Lee CLAUDE.md y config/seed_catalog.yaml. Propón un plan por fases para la Etapa 1 (estructura del proyecto, modelo de usuario personalizado, modelos del portal, admin, seed, vistas, plantillas, pruebas) y espera mi aprobación antes de escribir código.
```

## Al revisar el plan, verifica
- El modelo de usuario personalizado (AUTH_USER_MODEL) se crea en la PRIMERA migración.
- El selector "simular usuario" solo funciona con DEBUG=True.
- El seed carga exactamente el catálogo y crea los teams.
- No se implementa login ni Nginx todavía (Etapa 2).

## Fases sugeridas para pedir una por una
1. Proyecto + apps + usuario personalizado + Team + admin de usuarios.
2. Modelos Module/Endpoint + admin + seed_portal.
3. Regla de visibilidad (servicio) + pruebas.
4. Dashboard, vista de módulo y selector "Ver otra área".
5. Vista /go/<id>/ con auditoría.
6. Health check opcional, README y pulido visual.
