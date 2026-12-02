import 'package:flutter/foundation.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

import '../api/client.dart';

const _tokenKey = 'tt_token';

/// Sesión del usuario. El token se guarda cifrado en el almacenamiento seguro del sistema.
class Auth extends ChangeNotifier {
  Auth() {
    Api.onUnauthorized = cerrarSesion;
  }

  final _storage = const FlutterSecureStorage();

  Json? usuario;
  bool cargando = true;

  /// RN-22: el usuario aún no termina el examen diagnóstico; la app se lo muestra
  /// en lugar del inicio hasta que lo complete (CU-05, 5a). No aplica al administrador.
  bool diagnosticoPendiente = false;

  bool get esAdmin => usuario?['rol'] == 'administrador';

  /// Cuentas creadas por un administrador: el titular debe aceptar el aviso de privacidad (RN-23).
  bool get avisoPendiente => usuario != null && usuario!['fecha_aceptacion_aviso'] == null;
  int get id => usuario!['id'] as int;
  String get nombre => '${usuario?['nombre'] ?? ''}';

  /// Restaura la sesión guardada al abrir la app.
  Future<void> restaurar() async {
    try {
      final token = await _storage.read(key: _tokenKey);
      if (token != null) {
        Api.token = token;
        usuario = (await Api.get('/auth/me'))['usuario'] as Json;
        await _revisarDiagnostico();
      }
    } catch (_) {
      await _limpiar();
    } finally {
      cargando = false;
      notifyListeners();
    }
  }

  /// Consulta si falta el examen diagnóstico. Se hace antes de avisar a la app,
  /// para que no alcance a mostrarse el inicio un instante antes del examen.
  Future<void> _revisarDiagnostico() async {
    diagnosticoPendiente = false;
    if (usuario == null || esAdmin || avisoPendiente) return;
    try {
      final examen = (await Api.get('/diagnostic'))['examen'] as Json?;
      diagnosticoPendiente = examen == null || examen['estado'] != 'finalizado';
    } on ApiError {
      // Si no se pudo consultar, no se bloquea la app; la API vuelve a exigirlo al simular.
    }
  }

  Future<void> _abrir(dynamic r) async {
    Api.token = r['token'] as String;
    await _storage.write(key: _tokenKey, value: Api.token);
    usuario = r['usuario'] as Json;
    await _revisarDiagnostico();
    notifyListeners();
  }

  void marcarDiagnosticoCompleto() {
    if (!diagnosticoPendiente) return;
    diagnosticoPendiente = false;
    notifyListeners();
  }

  Future<void> _limpiar() async {
    Api.token = null;
    usuario = null;
    await _storage.delete(key: _tokenKey);
  }

  Future<void> iniciarSesion(String correo, String password) async =>
      _abrir(await Api.post('/auth/login', {'correo': correo, 'password': password}));

  Future<void> registrarse(Json datos) async => _abrir(await Api.post('/auth/register', datos));

  /// Restablece la contraseña con el código recibido por correo e inicia sesión.
  Future<void> restablecerPassword(Json datos) async => _abrir(await Api.post('/auth/reset-password', datos));

  /// Tras cambiar la contraseña la API emite un token nuevo (el anterior deja de valer).
  Future<void> renovarToken(String token) async {
    Api.token = token;
    await _storage.write(key: _tokenKey, value: token);
  }

  Future<void> aceptarAviso() async {
    final r = await Api.post('/auth/accept-privacy', {'acepta_aviso_privacidad': true, 'mayor_de_edad': true});
    usuario = r['usuario'] as Json;
    await _revisarDiagnostico();
    notifyListeners();
  }

  void actualizarUsuario(Json u) {
    usuario = u;
    notifyListeners();
  }

  Future<void> cerrarSesion() async {
    await _limpiar();
    diagnosticoPendiente = false;
    notifyListeners();
  }
}
