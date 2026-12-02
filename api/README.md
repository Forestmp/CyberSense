# CyberSense · API (FastAPI)

API REST del sistema de concientización ante ataques de ingeniería social. Usa Python 3.14, FastAPI, psycopg 3 y PostgreSQL. En producción la base de datos está en Supabase, que se usa solo como PostgreSQL administrado.

## Puesta en marcha

```powershell
cd api
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt -r requirements-dev.txt
copy .env.example .env          # y completa DATABASE_URL, JWT_SECRET, ADMIN_*

python -m scripts.migrate       # crea o actualiza el esquema
python -m scripts.seed          # catálogos, administrador, escenarios, examen diagnóstico y modelo v1.0
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

- La documentación interactiva queda en <http://localhost:8000/api/docs>. Fuera de producción se publica; en producción está desactivada.
- `python -m scripts.migrate --reset` borra las tablas y vuelve a crear el esquema. Está bloqueado con `ENV=production`.
- `python -m scripts.seed --actualizar-escenarios` sobrescribe los escenarios y las preguntas del examen con su JSON.
- El seed entrena la versión inicial del modelo (v1.0) con el dataset sintético del anexo 1 del documento técnico si aún no hay ninguna versión; tarda alrededor de un minuto.

## Pruebas

```powershell
$env:TEST_DATABASE_URL="postgresql://postgres:postgres@localhost:5432/tt_test"
pytest
```

Las pruebas de integración borran y recrean el esquema de `TEST_DATABASE_URL`: **nunca la apuntes a Supabase**. Sin esa variable solo corren las pruebas que no usan base de datos. En GitHub Actions el flujo [**Pruebas de la API**](../.github/workflows/api.yml) las corre completas en cada cambio de `api/` en `main`.

## Estructura

| Ruta | Contenido |
|---|---|
| `app/main.py` | Aplicación, CORS, cabeceras de seguridad y rutas |
| `app/config.py` | Variables de entorno (`.env`) |
| `app/db.py` | Pool de conexiones (psycopg 3) y transacciones |
| `app/errors.py` | Formato de errores `{error: {code, message, details}}` |
| `app/security.py` | bcrypt, JWT y dependencias de autenticación (incluido el aviso de privacidad pendiente) |
| `app/rate_limit.py` | Límites de intentos por IP y bloqueo por correo (RN-28) |
| `app/modules/auth.py`, `recovery.py`, `mail.py` | Registro, inicio de sesión, aviso de privacidad y recuperación con código por correo (Brevo) |
| `app/modules/users*.py`, `metrics_repo.py` | Perfil, administración de usuarios, anonimización, historial y métricas |
| `app/modules/scenarios*.py` | Escenarios: esquema, validación del grafo, repositorio y rutas |
| `app/modules/attempts*.py` | Ejecución de simulaciones |
| `app/modules/engine.py` | Motor de evaluación por reglas (función pura) |
| `app/modules/diagnostic*.py` | Examen diagnóstico y administración de sus preguntas |
| `app/modules/ml.py`, `model*.py`, `predictions.py` | Modelo de regresión, versiones, reentrenamiento y predicciones de error |
| `app/modules/selector.py` | Motor adaptativo (función pura `elegir`) |
| `db/migrations`, `db/seeds` | Esquema SQL (21 tablas), catálogos, escenarios y preguntas del examen |

## Despliegue

[`render.yaml`](render.yaml) es un Blueprint de Render (`rootDir: api`, rama `main`). Antes de arrancar aplica las migraciones pendientes. Los secretos (`DATABASE_URL`, `BREVO_API_KEY`, `MAIL_FROM_EMAIL`) se capturan en el panel de Render.
