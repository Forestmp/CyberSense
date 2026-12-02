/// Administración del examen diagnóstico (CU-14, RF-22, RN-25): lista de
/// preguntas, vista previa y editor.
library;

import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';

import '../../api/client.dart';
import '../../theme.dart';
import '../../util/etiquetas.dart';
import '../../widgets/avisos.dart';
import '../../widgets/contenido_simulado.dart';
import '../../widgets/editor_contenido.dart';
import '../../widgets/ui.dart';

const _formatosExamen = ['sms', 'mensaje_chat', 'correo', 'sitio_web'];
const _puntuaciones = [(0.0, '0'), (0.25, '0.25'), (0.5, '0.5'), (0.75, '0.75'), (1.0, '1 · segura')];

String _p(Object? v) => v is num ? (v == v.roundToDouble() ? '${v.round()}' : '$v') : '—';

/* ------------------------------------------------------------------ Lista */

class AdminDiagnostico extends StatefulWidget {
  const AdminDiagnostico({super.key});

  @override
  State<AdminDiagnostico> createState() => _AdminDiagnosticoState();
}

class _AdminDiagnosticoState extends State<AdminDiagnostico> {
  String _tipo = '';
  String _estado = '';
  Json? _r;
  String? _error;

  @override
  void initState() {
    super.initState();
    _cargar();
  }

  Future<void> _cargar() async {
    setState(() => _error = null);
    try {
      final r = await Api.get('/diagnostic/questions',
          query: {'tipo': _tipo, 'activa': _estado == '' ? null : _estado == 'activas'}) as Json;
      if (mounted) setState(() => _r = r);
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e.message);
    }
  }

  Future<void> _ir(String ruta) async {
    await context.push(ruta);
    if (mounted) _cargar();
  }

  @override
  Widget build(BuildContext context) {
    if (_error != null) return EstadoError(onRetry: _cargar);
    if (_r == null) return const Cargando();
    final resumen = _r!['resumen'] as Json;
    final datos = (_r!['datos'] as List).cast<Json>();
    final completo = resumen['con_activa'] == resumen['subcategorias'];

    return Pantalla(onRefresh: _cargar, children: [
      Aviso(
        tono: completo ? Tono.success : Tono.warning,
        mensaje: '${resumen['con_activa']} de ${resumen['subcategorias']} subcategorías tienen pregunta activa. '
            'Cada subcategoría debe tener exactamente una (RN-25).',
      ),
      Boton('Nueva pregunta', icono: Icons.add, onPressed: () => _ir('/admin/diagnostico/nueva')),
      Segmentado<String>(
        etiqueta: 'Tipo de ataque',
        valor: _tipo,
        opciones: const [('', 'Todos'), ('phishing', 'Phishing'), ('smishing', 'Smishing')],
        onChanged: (v) {
          setState(() => _tipo = v);
          _cargar();
        },
      ),
      Segmentado<String>(
        etiqueta: 'Estado',
        valor: _estado,
        opciones: const [('', 'Todas'), ('activas', 'Activas'), ('inactivas', 'Inactivas')],
        onChanged: (v) {
          setState(() => _estado = v);
          _cargar();
        },
      ),
      if (datos.isEmpty) const EstadoVacio(titulo: 'Sin preguntas', mensaje: 'No hay preguntas con estos criterios.'),
      for (final q in datos)
        Tarjeta(
          onTap: () => _ir('/admin/diagnostico/${q['id']}'),
          semantica: 'Pregunta de ${q['subcategoria_nombre']}',
          child: Col(gap: 6, children: [
            Row(children: [
              Icon(tipoInfo(q['tipo']).icon, size: 18, color: C.primary),
              const SizedBox(width: 8),
              Expanded(child: Text('${q['activa'] == true ? '${q['orden']}. ' : ''}${q['subcategoria_nombre']}', style: T.h3)),
              q['activa'] == true
                  ? const Insignia('Activa', tono: TonoInsignia.success, icono: Icons.check_circle)
                  : const Insignia('Inactiva'),
            ]),
            Text('${q['enunciado']}', style: T.small, maxLines: 2, overflow: TextOverflow.ellipsis),
            Text('${q['respuestas']} respuesta(s)', style: T.caption),
          ]),
        ),
    ]);
  }
}

/* ------------------------------------------------------------ Vista previa */

class VerPregunta extends StatefulWidget {
  const VerPregunta({super.key, required this.preguntaId});
  final int preguntaId;

  @override
  State<VerPregunta> createState() => _VerPreguntaState();
}

class _VerPreguntaState extends State<VerPregunta> {
  Json? _p0;
  String? _error;
  bool _activando = false;

  @override
  void initState() {
    super.initState();
    _cargar();
  }

  Future<void> _cargar() async {
    setState(() => _error = null);
    try {
      final r = await Api.get('/diagnostic/questions/${widget.preguntaId}');
      if (mounted) setState(() => _p0 = r['pregunta'] as Json);
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e.message);
    }
  }

  Future<void> _activar() async {
    if (!await confirmar(context,
        titulo: 'Activar pregunta',
        mensaje: 'Esta pregunta reemplazará a la que está activa en «${_p0!['subcategoria_nombre']}». '
            'Los exámenes ya presentados conservan su puntaje.',
        textoConfirmar: 'Activar')) {
      return;
    }
    setState(() => _activando = true);
    try {
      final r = await Api.patch('/diagnostic/questions/${widget.preguntaId}', {'activa': true});
      setState(() => _p0 = r['pregunta'] as Json);
      avisoExito('Pregunta activada');
    } on ApiError catch (e) {
      avisoError(e.message);
    } finally {
      if (mounted) setState(() => _activando = false);
    }
  }

  Future<void> _editar() async {
    final nueva = await context.push<int>('/admin/diagnostico/${widget.preguntaId}/editar');
    if (!mounted) return;
    // Editar una pregunta ya respondida crea una versión nueva: se muestra esa.
    if (nueva != null && nueva != widget.preguntaId) {
      context.pushReplacement('/admin/diagnostico/$nueva');
    } else {
      _cargar();
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Pregunta del examen')),
      body: SafeArea(top: false, child: _cuerpo()),
    );
  }

  Widget _cuerpo() {
    if (_error != null) return EstadoError(onRetry: _cargar);
    if (_p0 == null) return const Cargando();
    final q = _p0!;
    final opciones = (q['opciones'] as List).cast<Json>();
    final senales = (q['senales'] as List).cast<String>();
    return Pantalla(children: [
      Wrap(spacing: 8, runSpacing: 8, children: [
        Insignia('${q['tipo_nombre']} · ${q['subcategoria_nombre']}', tono: TonoInsignia.info, icono: tipoInfo(q['tipo']).icon),
        q['activa'] == true
            ? const Insignia('Activa', tono: TonoInsignia.success, icono: Icons.check_circle)
            : const Insignia('Inactiva'),
      ]),
      Text('${q['enunciado']}', style: T.h2),
      ContenidoSimulado(q['contenido'] as Json?),
      const TituloSeccion('Opciones y puntuación'),
      for (final o in opciones)
        Tarjeta(
          padding: const EdgeInsets.all(12),
          child: Row(children: [
            Expanded(child: Text('${o['texto']}', style: T.body)),
            const SizedBox(width: 8),
            Insignia(_p(o['puntuacion']),
                tono: o['puntuacion'] == 1 ? TonoInsignia.success : o['puntuacion'] == 0 ? TonoInsignia.danger : TonoInsignia.warning),
          ]),
        ),
      if (senales.isNotEmpty) ...[
        const TituloSeccion('Señales de alerta'),
        for (final s in senales) Text('• $s', style: T.body),
      ],
      Text('${q['respuestas']} respuesta(s). Si ya se respondió, al editarla se crea una versión nueva y los exámenes '
          'presentados conservan su puntaje.', style: T.caption),
      Boton('Editar', icono: Icons.edit_outlined, variante: VarianteBoton.secondary, onPressed: _editar),
      if (q['activa'] != true) Boton('Activar', icono: Icons.check_circle_outline, cargando: _activando, onPressed: _activar),
    ]);
  }
}

/* ------------------------------------------------------------------ Editor */

class EditorPregunta extends StatefulWidget {
  const EditorPregunta({super.key, this.preguntaId});
  final int? preguntaId;

  @override
  State<EditorPregunta> createState() => _EditorPreguntaState();
}

class _EditorPreguntaState extends State<EditorPregunta> {
  List<Json>? _subcategorias;
  String _tipo = 'smishing';
  String _subcategoria = '';
  String _enunciado = '';
  Json _contenido = {'formato': 'sms'};
  List<String> _senales = [];
  List<Json> _opciones = [
    {'texto': '', 'puntuacion': 1.0},
    {'texto': '', 'puntuacion': 0.0},
  ];
  bool _activa = false;
  String? _error;
  List<String> _errores = [];
  bool _guardando = false;
  int _version = 0; // fuerza a reconstruir los campos al quitar elementos

  @override
  void initState() {
    super.initState();
    _cargar();
  }

  Future<void> _cargar() async {
    try {
      final cat = await Api.get('/catalogos') as Json;
      Json? q;
      if (widget.preguntaId != null) q = (await Api.get('/diagnostic/questions/${widget.preguntaId}'))['pregunta'] as Json;
      if (!mounted) return;
      setState(() {
        _subcategorias = (cat['subcategorias'] as List).cast<Json>();
        if (q != null) {
          _tipo = '${q['tipo']}';
          _subcategoria = '${q['subcategoria']}';
          _enunciado = '${q['enunciado']}';
          _contenido = contenidoParaEditar(q['contenido'] as Json);
          _senales = (q['senales'] as List).cast<String>().toList();
          _opciones = [
            for (final o in (q['opciones'] as List).cast<Json>()) {'texto': o['texto'], 'puntuacion': numero(o['puntuacion'])},
          ];
          _activa = q['activa'] == true;
        }
      });
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e.message);
    }
  }

  List<String> _validar() => [
        if (_subcategoria.isEmpty) 'Elige la subcategoría',
        if (_enunciado.trim().length < 5) 'Escribe el enunciado de la pregunta',
        if (_opciones.length < 2) 'La pregunta necesita al menos 2 opciones',
        if (_opciones.any((o) => '${o['texto']}'.trim().isEmpty)) 'Todas las opciones necesitan texto',
        if (!_opciones.any((o) => o['puntuacion'] == 1.0)) 'Al menos una opción debe tener puntuación 1 (respuesta segura)',
      ];

  Future<void> _guardar() async {
    final errores = _validar();
    setState(() {
      _errores = errores;
      _error = null;
    });
    if (errores.isNotEmpty) return;
    setState(() => _guardando = true);
    final cuerpo = {
      'subcategoria': _subcategoria,
      'enunciado': _enunciado.trim(),
      'contenido': contenidoParaApi(_contenido),
      'senales': [for (final s in _senales) if (s.trim().isNotEmpty) s.trim()],
      'opciones': [for (final o in _opciones) {'texto': '${o['texto']}'.trim(), 'puntuacion': o['puntuacion']}],
    };
    try {
      final Json r = widget.preguntaId == null
          ? await Api.post('/diagnostic/questions', cuerpo)
          : await Api.put('/diagnostic/questions/${widget.preguntaId}', cuerpo);
      final q = r['pregunta'] as Json;
      avisoExito(r['version_nueva'] == true
          ? 'Se guardó como versión nueva; los exámenes presentados conservan su puntaje'
          : q['activa'] == true
              ? 'Pregunta guardada y activa'
              : 'Pregunta guardada como inactiva');
      if (mounted) context.pop(q['id'] as int);
    } on ApiError catch (e) {
      setState(() {
        _error = e.message;
        _errores = [
          if (e.details is List)
            for (final d in (e.details as List).whereType<Map>()) '${d['mensaje']}',
        ];
      });
    } finally {
      if (mounted) setState(() => _guardando = false);
    }
  }

  void _upd(VoidCallback f) => setState(f);

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: Text(widget.preguntaId == null ? 'Nueva pregunta' : 'Editar pregunta')),
      body: SafeArea(top: false, child: _cuerpo()),
    );
  }

  Widget _cuerpo() {
    if (_error != null && _subcategorias == null) return EstadoError(mensaje: _error!, onRetry: _cargar);
    if (_subcategorias == null) return const Cargando();
    return Pantalla(children: [
      ErrorFormulario(_error),
      if (_errores.isNotEmpty)
        Aviso(tono: Tono.error, titulo: 'Revisa la pregunta', mensaje: _errores.map((e) => '• $e').join('\n')),
      Segmentado<String>(
        etiqueta: 'Tipo de ataque',
        valor: _tipo,
        opciones: const [('smishing', 'Smishing'), ('phishing', 'Phishing')],
        onChanged: (v) => _upd(() {
          _tipo = v;
          _subcategoria = '';
        }),
      ),
      if (_activa)
        Text('Es la pregunta activa de su subcategoría; para cambiarla de subcategoría primero activa otra.', style: T.small)
      else
        Segmentado<String>(
          etiqueta: 'Subcategoría',
          valor: _subcategoria,
          opciones: [
            for (final s in _subcategorias!)
              if (s['tipo'] == _tipo) ('${s['clave']}', '${s['nombre']}'),
          ],
          onChanged: (v) => _upd(() => _subcategoria = v),
        ),
      Campo(
          etiqueta: 'Enunciado',
          multilinea: true,
          valor: _enunciado,
          ayuda: 'La situación y la pregunta, por ejemplo: «Te llega este SMS. ¿Qué haces?»',
          onChanged: (v) => _enunciado = v),
      Tarjeta(
        child: Col(gap: 12, children: [
          Text('CONTENIDO SIMULADO', style: T.overline),
          const Text('Usa entidades, dominios y números ficticios.'),
          EditorContenido(
              contenido: _contenido, prefijo: 'p$_version', cambiar: _upd, formatosPermitidos: _formatosExamen),
        ]),
      ),
      Text('OPCIONES', style: T.overline),
      for (final (i, o) in _opciones.indexed)
        Tarjeta(
          key: ValueKey('op_${_version}_$i'),
          child: Col(gap: 10, children: [
            Campo(etiqueta: 'Opción ${i + 1}', valor: '${o['texto']}', onChanged: (v) => o['texto'] = v),
            Segmentado<double>(
              etiqueta: 'Puntuación',
              valor: o['puntuacion'] as double,
              opciones: _puntuaciones,
              onChanged: (v) => _upd(() => o['puntuacion'] = v),
            ),
            if (_opciones.length > 2)
              Boton('Quitar opción',
                  tamano: TamanoBoton.sm,
                  variante: VarianteBoton.danger,
                  onPressed: () => _upd(() {
                        _opciones.removeAt(i);
                        _version++;
                      })),
          ]),
        ),
      if (_opciones.length < 6)
        Boton('+ Opción',
            tamano: TamanoBoton.sm,
            variante: VarianteBoton.secondary,
            onPressed: () => _upd(() => _opciones.add({'texto': '', 'puntuacion': 0.0}))),
      Text('SEÑALES DE ALERTA (se muestran en el resultado)', style: T.overline),
      for (final (i, s) in _senales.indexed)
        Row(key: ValueKey('se_${_version}_$i'), children: [
          Expanded(child: Campo(etiqueta: 'Señal ${i + 1}', valor: s, onChanged: (v) => _senales[i] = v)),
          BotonIcono(
              icono: Icons.close,
              etiqueta: 'Quitar señal',
              onPressed: () => _upd(() {
                    _senales.removeAt(i);
                    _version++;
                  })),
        ]),
      if (_senales.length < 10)
        Boton('+ Señal', tamano: TamanoBoton.sm, variante: VarianteBoton.secondary, onPressed: () => _upd(() => _senales.add(''))),
      Boton('Guardar pregunta', tamano: TamanoBoton.lg, cargando: _guardando, onPressed: _guardar),
    ]);
  }
}
