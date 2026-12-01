"""
Predicciones de error por subcategoría (RN-06, RN-07, RN-08).

Con la secuencia de evaluaciones del usuario (ver ml.py), el modelo de
regresión activo estima su puntaje esperado en cada subcategoría para la
siguiente evaluación. Si no hay modelo activo se usa el criterio del baseline:
el puntaje esperado es el último puntaje obtenido.
probabilidad de error = 1 − puntaje esperado.
"""
from psycopg import Connection

from app.modules import ml


def recalcular(conn: Connection, usuario_id: int):
    """Recalcula y guarda la predicción del usuario en las 15 subcategorías (requiere el diagnóstico)."""
    secuencia = ml.evaluaciones(conn, usuario_id).get(usuario_id)
    if secuencia is None:
        return
    esperado, modelo_id = ml.predecir(conn, secuencia)
    for subcategoria_id, valor in zip(ml.orden_subcategorias(conn), esperado):
        valor = round(float(valor), 3)
        conn.execute(
            """INSERT INTO predicciones_error
                 (usuario_id, subcategoria_id, puntaje_esperado, probabilidad_error, modelo_id, fecha_calculo)
               VALUES (%s, %s, %s, %s, %s, now())
               ON CONFLICT (usuario_id, subcategoria_id) DO UPDATE SET
                 puntaje_esperado = EXCLUDED.puntaje_esperado, probabilidad_error = EXCLUDED.probabilidad_error,
                 modelo_id = EXCLUDED.modelo_id, fecha_calculo = now()""",
            (usuario_id, subcategoria_id, valor, round(1 - valor, 3), modelo_id),
        )


def recalcular_todos(conn: Connection) -> int:
    """Tras activar una versión nueva del modelo, recalcula las predicciones de todos los usuarios."""
    usuarios = conn.execute("SELECT usuario_id FROM examenes_diagnostico WHERE estado = 'finalizado'").fetchall()
    for u in usuarios:
        recalcular(conn, u['usuario_id'])
    return len(usuarios)


def del_usuario(conn: Connection, usuario_id: int) -> list[dict]:
    return conn.execute(
        """SELECT sc.clave AS subcategoria, sc.nombre AS subcategoria_nombre, t.clave AS tipo,
                  pe.puntaje_esperado, pe.probabilidad_error, pe.modelo_id, m.version AS modelo_version,
                  pe.fecha_calculo
             FROM predicciones_error pe
             JOIN subcategorias sc ON sc.id = pe.subcategoria_id
             JOIN tipos_ataque t ON t.id = sc.tipo_ataque_id
             LEFT JOIN modelos_regresion m ON m.id = pe.modelo_id
            WHERE pe.usuario_id = %s
            ORDER BY pe.probabilidad_error DESC, sc.id""",
        (usuario_id,),
    ).fetchall()
