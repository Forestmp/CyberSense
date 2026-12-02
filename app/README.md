# CyberSense · App móvil (Flutter)

App de concientización ante ataques de ingeniería social. Está escrita en Flutter (Dart), funciona en Android 7.0 (API 24) o superior y consume la API de [`../api`](../api).

## APK

El APK se compila en GitHub Actions con el flujo [**APK de la app**](../.github/workflows/apk.yml) en cada cambio de `app/` en `main`, o a mano desde **Actions → APK de la app → Run workflow**, donde se puede indicar otra URL de la API. El APK queda como artefacto `cybersense-apk` del run.

- Apunta a la API de producción (`https://cybersense-fastapi.onrender.com`) y solo usa HTTPS.
- Se firma con la llave fija del proyecto, que GitHub toma de los secretos `ANDROID_KEYSTORE_BASE64`, `ANDROID_KEYSTORE_PASSWORD` y `ANDROID_KEY_ALIAS`. Así cada versión nueva se instala encima de la anterior. Sin esos secretos se firma con la llave de depuración.
- Para publicar una versión nueva, sube el número de `version` en [`pubspec.yaml`](pubspec.yaml) (por ejemplo `2.0.2+6` → `2.0.3+7`); Android no instala una versión con el mismo número o uno menor.

## Desarrollo local

```powershell
flutter pub get
flutter analyze
flutter test
flutter run --dart-define=API_URL=http://192.168.1.50:8000   # celular físico en la misma red que la API
```

Sin `API_URL`, el emulador de Android usa `http://10.0.2.2:8000` y el navegador `http://<host>:8000`.

> **Windows con Smart App Control:** esa protección bloquea algunos binarios de Flutter que no están firmados (por ejemplo `impellerc.exe`), así que en esas computadoras no se puede compilar ni ejecutar la app; `flutter analyze` y `flutter test` sí funcionan. Por eso el APK se compila en GitHub Actions.

El ícono se genera con `dart run flutter_launcher_icons` a partir de `assets/icon.png` y de la configuración en `pubspec.yaml`.

## Estructura

| Ruta | Contenido |
|---|---|
| `lib/main.dart`, `lib/router.dart` | Arranque, rutas (go_router), barra de pestañas y redirecciones (aviso de privacidad y examen diagnóstico pendientes) |
| `lib/theme.dart` | Colores, tipografía (Inter), radios y sombras |
| `lib/api/client.dart` | Cliente HTTP y `ApiError` |
| `lib/state/auth.dart` | Sesión; el token se guarda en el almacenamiento seguro del sistema |
| `lib/util/` | Etiquetas, formatos de contenido simulado y validaciones |
| `lib/widgets/` | Componentes base, contenido simulado, editor de contenido y aviso de privacidad |
| `lib/screens/` | Acceso, pestañas, examen diagnóstico, simulación, resultado, retroalimentación y aprender |
| `lib/screens/admin/` | Escenarios, examen diagnóstico, usuarios y modelo de regresión |
