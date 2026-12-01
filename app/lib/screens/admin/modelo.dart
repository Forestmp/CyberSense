import 'package:flutter/material.dart';

import '../../api/client.dart';
import '../../theme.dart';
import '../../util/etiquetas.dart';
import '../../widgets/avisos.dart';
import '../../widgets/ui.dart';

String _m(Object? v) => v is num ? v.toStringAsFixed(4) : '—';

/// CU-15: versión activa del modelo de regresión, historial y reentrenamiento (RF-23, RN-26).
class AdminModelo extends StatefulWidget {
  const AdminModelo({super.key});

  @override
  State<AdminModelo> createState() => _AdminModeloState();
}

class _AdminModeloState extends State<AdminModelo> {
  Json? _estado;
  String? _error;
  bool _entrenando = false;

  @override
  void initState() {
    super.initState();
    _cargar();
  }

  Future<void> _cargar() async {
    setState(() => _error = null);
    try {
      final r = await Api.get('/model') as Json;
      if (mounted) setState(() => _estado = r);
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e.message);
    }
  }

  Future<void> _reentrenar() async {
    final ok = await confirmar(context,
        titulo: 'Reentrenar modelo',
        mensaje: 'Se entrenará una versión nueva con los resultados de los usuarios. '
            'Solo se activará si mejora al baseline y a la versión activa.',
        textoConfirmar: 'Reentrenar');
    if (!ok) return;
    setState(() => _entrenando = true);
    try {
      final r = await Api.post('/model/retrain') as Json;
      if (!mounted) return;
      await showDialog<void>(
        context: context,
        builder: (ctx) => Dialogo(
          titulo: 'Versión ${r['version']['version']}',
          mensaje: '${r['motivo']}',
          icono: r['activada'] == true ? Icons.check_circle : Icons.info_outline,
          colorIcono: r['activada'] == true ? C.success : C.primary,
          acciones: [Boton('Cerrar', onPressed: () => Navigator.pop(ctx))],
          child: _Comparacion(r['comparacion'] as Json),
        ),
      );
      _cargar();
    } on ApiError catch (e) {
      avisoError(e.message);
    } finally {
      if (mounted) setState(() => _entrenando = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    if (_error != null) return EstadoError(onRetry: _cargar);
    if (_estado == null) return const Cargando();
    final activo = _estado!['activo'] as Json?;
    final re = _estado!['reentrenamiento'] as Json;
    final versiones = (_estado!['versiones'] as List).cast<Json>();
    final listo = re['disponible'] == true && _estado!['entrenamiento_disponible'] == true;

    return Pantalla(onRefresh: _cargar, children: [
      Tarjeta(
        child: Col(gap: 10, children: [
          Text('VERSIÓN ACTIVA', style: T.overline),
          if (activo == null)
            Text('Sin versión activa: las predicciones usan el baseline (repetir el último puntaje).', style: T.body)
          else ...[
            Text('${activo['version']}', style: T.h1),
            Text('${activo['algoritmo']}', style: T.small),
            _Comparacion({
              'nueva': {'mae': activo['mae'], 'rmse': activo['rmse']},
              'baseline': {'mae': activo['mae_baseline'], 'rmse': activo['rmse_baseline']},
            }, etiquetaNueva: 'Modelo'),
            Text('${activo['registros_entrenamiento']} registros · entrenado el ${fechaHora(activo['fecha_entrenamiento'])}',
                style: T.caption),
          ],
        ]),
      ),
      Tarjeta(
        variante: VarianteTarjeta.suave,
        elevada: false,
        child: Col(gap: 10, children: [
          Text('Reentrenamiento', style: T.h3.copyWith(color: C.navy)),
          Text('Usuarios con al menos dos simulaciones terminadas: ${re['usuarios_elegibles']} de ${re['minimo']} necesarios.',
              style: T.body),
          BarraProgreso(valor: numero(re['usuarios_elegibles']) / numero(re['minimo']) * 100, etiqueta: 'Usuarios elegibles'),
          if (_estado!['entrenamiento_disponible'] != true)
            const Aviso(tono: Tono.warning, mensaje: 'El servidor no tiene disponible el entrenamiento del modelo.'),
          Boton('Reentrenar modelo',
              icono: Icons.model_training,
              cargando: _entrenando,
              deshabilitado: !listo,
              onPressed: _reentrenar),
        ]),
      ),
      if (versiones.isNotEmpty) ...[
        const TituloSeccion('Versiones'),
        for (final v in versiones)
          Tarjeta(
            child: Row(children: [
              Expanded(
                child: Col(gap: 2, cross: CrossAxisAlignment.start, children: [
                  Text('${v['version']}', style: T.h3),
                  Text('MAE ${_m(v['mae'])} · RMSE ${_m(v['rmse'])}', style: T.small),
                  Text(fechaHora(v['fecha_entrenamiento']), style: T.caption),
                ]),
              ),
              if (v['activo'] == true) const Insignia('Activa', tono: TonoInsignia.success, icono: Icons.check_circle),
            ]),
          ),
      ],
    ]);
  }
}

/// MAE y RMSE de la versión nueva (o activa), de la versión activa y del baseline.
class _Comparacion extends StatelessWidget {
  const _Comparacion(this.c, {this.etiquetaNueva = 'Nueva'});
  final Json c;
  final String etiquetaNueva;

  @override
  Widget build(BuildContext context) {
    final filas = [
      (etiquetaNueva, c['nueva'] as Json?),
      if (c['activa'] != null) ('Activa (${(c['activa'] as Json)['version']})', c['activa'] as Json?),
      ('Baseline', c['baseline'] as Json?),
    ];
    return Table(
      columnWidths: const {0: FlexColumnWidth(2), 1: FlexColumnWidth(1), 2: FlexColumnWidth(1)},
      children: [
        TableRow(children: [
          Text('', style: T.label),
          Text('MAE', style: T.label, textAlign: TextAlign.right),
          Text('RMSE', style: T.label, textAlign: TextAlign.right),
        ]),
        for (final (nombre, m) in filas)
          TableRow(children: [
            Padding(padding: const EdgeInsets.symmetric(vertical: 4), child: Text(nombre, style: T.body)),
            Padding(
                padding: const EdgeInsets.symmetric(vertical: 4),
                child: Text(_m(m?['mae']), style: T.body, textAlign: TextAlign.right)),
            Padding(
                padding: const EdgeInsets.symmetric(vertical: 4),
                child: Text(_m(m?['rmse']), style: T.body, textAlign: TextAlign.right)),
          ]),
      ],
    );
  }
}
