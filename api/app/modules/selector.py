"""
Motor adaptativo: elige el siguiente escenario del usuario (CU-06).

  RN-10  solo escenarios activos que el usuario no ha completado
  RN-08  la subcategoría con mayor probabilidad de error que tenga escenarios
         disponibles; la dificultad depende de esa probabilidad:
         más de 50 % → básico, de 30 % a 50 % → intermedio, menos de 30 % → avanzado
  RN-09  dos simulaciones seguidas con más de 80 puntos → un nivel más
  RN-11  tres resultados «Vulnerable» seguidos → un nivel menos
  RN-31  si no hay escenarios de esa dificultad, la más cercana; en empate, la menor
"""
from app.db import pool
from app.modules import predictions

ESTRATEGIA = 'motor-adaptativo-v1'
NOMBRE_NIVEL = {1: 'básica', 2: 'intermedia', 3: 'avanzada'}


def dificultad_por_probabilidad(p: float) -> int:
    return 1 if p > 0.5 else 2 if p >= 0.3 else 3


def ajuste_por_historial(recientes: list[dict]) -> tuple[int, str | None]:
    """`recientes`: simulaciones finalizadas, de la más reciente a la más antigua."""
    if len(recientes) >= 2 and all(r['puntaje'] > 80 for r in recientes[:2]):
        return 1, 'subimos un nivel porque obtuviste más de 80 puntos en tus dos últimas simulaciones'
    if len(recientes) >= 3 and all(r['es_vulnerable'] for r in recientes[:3]):
        return -1, 'bajamos un nivel porque tus tres últimas simulaciones resultaron vulnerables'
    return 0, None


def elegir(candidatos: list[dict], predicciones: list[dict], recientes: list[dict]) -> dict | None:
    """
    Función pura del motor adaptativo.
      candidatos: escenarios activos con su subcategoría, dificultad (1 a 3) y `completados`
      predicciones: probabilidad de error por subcategoría, de mayor a menor
    """
    nuevos = [c for c in candidatos if c['completados'] == 0]
    if not nuevos or not predicciones:
        return None

    por_sub: dict[str, list[dict]] = {}
    for c in nuevos:
        por_sub.setdefault(c['subcategoria'], []).append(c)
    elegida = next((p for p in predicciones if p['subcategoria'] in por_sub), None)
    if elegida is None:
        return None
    prob = float(elegida['probabilidad_error'])

    objetivo = dificultad_por_probabilidad(prob)
    ajuste, razon_ajuste = ajuste_por_historial(recientes)
    objetivo = min(3, max(1, objetivo + ajuste))

    escenario = min(por_sub[elegida['subcategoria']],
                    key=lambda c: (abs(c['dificultad'] - objetivo), c['dificultad'], c['codigo']))

    partes = [f"Tu probabilidad de error en «{elegida['subcategoria_nombre']}» es de {round(prob * 100)} %"]
    if elegida is not predicciones[0]:
        partes.append('es la subcategoría con mayor probabilidad de error que tiene escenarios disponibles')
    if razon_ajuste:
        partes.append(razon_ajuste)
    if escenario['dificultad'] != objetivo:
        partes.append(f'no hay escenarios de dificultad {NOMBRE_NIVEL[objetivo]} disponibles, '
                      f'así que elegimos la más cercana')
    return {
        'escenario': escenario,
        'subcategoria': elegida['subcategoria'],
        'probabilidad_error': prob,
        'dificultad_objetivo': objetivo,
        'motivo': '; '.join(partes) + '.',
        'modelo': elegida.get('modelo_version') or 'baseline',
    }


def _candidatos(conn, usuario_id: int) -> list[dict]:
    return conn.execute(
        """SELECT e.id, e.codigo, e.titulo, t.clave AS tipo, t.nombre AS tipo_nombre,
                  sc.clave AS subcategoria, sc.nombre AS subcategoria_nombre,
                  d.valor AS dificultad, d.clave AS dificultad_clave, d.nombre AS dificultad_nombre,
                  (SELECT count(*)::int FROM intentos i
                    WHERE i.usuario_id = %(u)s AND i.escenario_id = e.id AND i.estado = 'finalizado') AS completados
             FROM escenarios e
             JOIN subcategorias sc ON sc.id = e.subcategoria_id
             JOIN tipos_ataque t ON t.id = sc.tipo_ataque_id
             JOIN niveles_dificultad d ON d.id = e.dificultad_id
            WHERE e.estado = 'activo'""",
        {'u': usuario_id},
    ).fetchall()


def _recientes(conn, usuario_id: int) -> list[dict]:
    return conn.execute(
        """SELECT puntaje, es_vulnerable FROM intentos
            WHERE usuario_id = %s AND estado = 'finalizado'
            ORDER BY fecha_fin DESC, id DESC LIMIT 3""",
        (usuario_id,),
    ).fetchall()


def seleccionar_siguiente(usuario_id: int) -> dict | None:
    with pool.connection() as conn:
        r = elegir(_candidatos(conn, usuario_id), predictions.del_usuario(conn, usuario_id),
                   _recientes(conn, usuario_id))
    if not r:
        return None
    e = r.pop('escenario')
    return {
        'escenario': {k: e[k] for k in ('id', 'codigo', 'titulo', 'tipo', 'tipo_nombre', 'subcategoria',
                                         'subcategoria_nombre', 'dificultad_clave', 'dificultad_nombre')},
        **r,
        'estrategia': ESTRATEGIA,
    }
