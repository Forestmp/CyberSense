# CyberSense

Sistema móvil para la concientización y evaluación educativa ante ataques de ingeniería social mediante simulaciones interactivas.

Trabajo Terminal 2027-A087 · ESCOM-IPN

La app enseña a reconocer **phishing** (correo electrónico) y **smishing** (SMS y mensajería) con simulaciones educativas controladas. Todas las instituciones, personas, dominios y números de los escenarios son ficticios.

```
App móvil (Flutter)  →  API REST (FastAPI, Render)  →  PostgreSQL (Supabase)
                              │
                              ├─ Motor de evaluación por reglas (RN-03 a RN-05)
                              ├─ Modelo de regresión del puntaje esperado (Gradient Boosting)
                              └─ Motor adaptativo (RN-08 a RN-11)
```

La app nunca se conecta directamente a la base de datos: todo pasa por la API. Supabase se usa solo como PostgreSQL administrado, con RLS habilitado y sin políticas.

## Estructura

| Carpeta | Contenido |
|---|---|
| [`api/`](api) | API REST en Python 3.14 con FastAPI: autenticación, escenarios, simulaciones, examen diagnóstico, modelo de regresión y motor adaptativo. Incluye el esquema SQL, los datos iniciales y las pruebas. |
| [`app/`](app) | App móvil en Flutter (Dart) para Android 7.0 o superior. |
| [`.github/workflows/`](.github/workflows) | Pruebas de la API y compilación del APK en GitHub Actions. |

Cada carpeta tiene su propio README con la puesta en marcha.

## En producción

| Pieza | Dónde |
|---|---|
| API | Render, Blueprint [`api/render.yaml`](api/render.yaml). Se despliega con cada push a `main`. |
| Base de datos | Supabase (PostgreSQL). La API aplica las migraciones pendientes al arrancar. |
| APK | GitHub Actions → **APK de la app** → artefacto `cybersense-apk`, firmado con la llave fija del proyecto. |

En el plan gratuito de Render la API se suspende tras 15 minutos sin uso; la primera petición después de eso tarda entre 30 y 50 segundos.

## Reglas de negocio principales

- **Evaluación (RN-03 a RN-05):** cada simulación parte de 100 puntos; un error mayor resta 25, uno menor 10 y una decisión mejorable 5; cada regla del escenario suma o resta hasta 10. Con menos de 60 puntos el resultado es «Vulnerable».
- **Examen diagnóstico (RN-22, RN-25):** 15 preguntas, una por subcategoría; es obligatorio antes de la primera simulación y es la primera evaluación del usuario.
- **Modelo de regresión (RN-06, RN-07):** estima el puntaje esperado en las 15 subcategorías a partir de la evaluación anterior; la probabilidad de error es 1 − puntaje esperado. Sin modelo activo se usa el baseline (repetir el último puntaje).
- **Motor adaptativo (RN-08 a RN-11, RN-31):** recomienda un escenario de la subcategoría con mayor probabilidad de error, con la dificultad ajustada a esa probabilidad y al historial reciente.
- **Reentrenamiento (RF-23, RN-26):** con al menos 30 usuarios con dos simulaciones terminadas; la versión nueva solo se activa si mejora al baseline y a la versión activa.
- **Privacidad (RN-23, RN-24):** aviso de privacidad y mayoría de edad al registrarse; el administrador puede anonimizar una cuenta a solicitud de su titular.
