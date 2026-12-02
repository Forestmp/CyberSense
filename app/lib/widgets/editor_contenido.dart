import 'package:flutter/material.dart';

import '../api/client.dart';
import '../util/formatos.dart';
import 'ui.dart';

/// Formulario del contenido simulado (correo, SMS, chat, sitio web…): el
/// selector de formato y los campos de ese formato. Lo usan el editor de
/// escenarios y el de preguntas del examen diagnóstico.
/// `cambiar` envuelve cada modificación (normalmente en un setState).
class EditorContenido extends StatelessWidget {
  const EditorContenido({
    super.key,
    required this.contenido,
    required this.cambiar,
    required this.prefijo,
    this.formatosPermitidos,
  });

  final Json contenido;
  final void Function(VoidCallback cambio) cambiar;

  /// Distingue los campos de varios editores en la misma pantalla (llaves de widgets).
  final String prefijo;

  /// Si se indica, solo se ofrecen estos formatos.
  final List<String>? formatosPermitidos;

  @override
  Widget build(BuildContext context) {
    final formato = formatos['${contenido['formato']}'] ?? formatos['texto']!;
    final opciones = [
      for (final f in formatos.entries)
        if (formatosPermitidos == null || formatosPermitidos!.contains(f.key)) (f.key, f.value.label),
    ];
    return Col(gap: 12, children: [
      Segmentado<String>(
        etiqueta: 'Formato del contenido',
        valor: '${contenido['formato']}',
        opciones: opciones,
        onChanged: (v) => cambiar(() => contenido['formato'] = v),
      ),
      for (final campo in formato.campos)
        campo.tipo == TipoCampo.booleano
            ? Segmentado<bool?>(
                key: ValueKey('${prefijo}_${campo.clave}'),
                etiqueta: campo.label,
                valor: contenido[campo.clave] as bool?,
                opciones: const [(true, 'Sí'), (false, 'No')],
                onChanged: (v) => cambiar(() => contenido[campo.clave] = v),
              )
            : Campo(
                key: ValueKey('${prefijo}_${campo.clave}'),
                etiqueta: campo.label,
                multilinea: campo.tipo == TipoCampo.multilinea,
                mayusculas: TextCapitalization.none,
                valor: '${contenido[campo.clave] ?? ''}',
                onChanged: (v) => cambiar(() => contenido[campo.clave] = v),
              ),
    ]);
  }
}

/// Contenido de la API → estado editable (las listas se editan como texto separado por comas).
Json contenidoParaEditar(Json c) => <String, dynamic>{
      for (final e in c.entries) e.key: e.value is List ? (e.value as List).join(', ') : e.value,
    };

/// Estado editable → contenido para la API: solo los campos del formato, sin vacíos.
Json contenidoParaApi(Json c) {
  final contenido = <String, dynamic>{'formato': c['formato']};
  for (final campo in formatos[c['formato']]?.campos ?? const <CampoFormato>[]) {
    final v = c[campo.clave];
    if (campo.tipo == TipoCampo.booleano) {
      if (v is bool) contenido[campo.clave] = v;
      continue;
    }
    if (v == null || '$v'.trim().isEmpty) continue;
    contenido[campo.clave] = campo.tipo == TipoCampo.lista
        ? '$v'.split(',').map((x) => x.trim()).where((x) => x.isNotEmpty).toList()
        : '$v';
  }
  return contenido;
}
