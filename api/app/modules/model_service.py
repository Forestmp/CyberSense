"""
Versiones del modelo de regresión y reentrenamiento (CU-15, RF-23, RN-26, RNF-09).

Una versión nueva se registra siempre con sus métricas, pero solo se activa si
su MAE y su RMSE son menores que los del baseline y que los de la versión
activa, medidos con el mismo conjunto de prueba.
"""
from psycopg import Connection

from app.config import settings
from app.db import pool, transaction
from app.errors import AppError
from app.modules import ml, predictions

_CANDADO = 727_001  # pg_advisory_xact_lock: un solo reentrenamiento a la vez

_CAMPOS = """id, version, algoritmo, registros_entrenamiento, mae, rmse, mae_baseline, rmse_baseline,
             activo, entrenado_por, fecha_entrenamiento"""


def _usuarios_elegibles(conn: Connection) -> int:
    """RN-26: usuarios con examen diagnóstico y al menos dos simulaciones terminadas."""
    return conn.execute(
        """SELECT count(*)::int AS n FROM (
             SELECT i.usuario_id FROM intentos i
               JOIN examenes_diagnostico e ON e.usuario_id = i.usuario_id AND e.estado = 'finalizado'
              WHERE i.estado = 'finalizado'
              GROUP BY i.usuario_id HAVING count(*) >= 2) x"""
    ).fetchone()['n']


def estado() -> dict:
    with pool.connection() as conn:
        versiones = conn.execute(f'SELECT {_CAMPOS} FROM modelos_regresion ORDER BY id DESC').fetchall()
        elegibles = _usuarios_elegibles(conn)
    minimo = settings.MIN_USUARIOS_REENTRENAMIENTO
    return {
        'activo': next((v for v in versiones if v['activo']), None),
        'versiones': versiones,
        'reentrenamiento': {'usuarios_elegibles': elegibles, 'minimo': minimo, 'disponible': elegibles >= minimo},
        'entrenamiento_disponible': ml.disponible(),
    }


def registrar(conn: Connection, ent: ml.Entrenamiento, entrenado_por: int | None) -> dict:
    """
    Guarda la versión entrenada y la activa si mejora al baseline y a la versión
    activa (RF-23). Devuelve la comparación entre las tres.
    """
    activa = conn.execute(f'SELECT {_CAMPOS} FROM modelos_regresion WHERE activo').fetchone()
    comparacion_activa = None
    if activa and ml.disponible():
        mae_a, rmse_a = ml.evaluar_en(ml.cargar(conn, activa['id']), ent.X_prueba, ent.y_prueba)
        comparacion_activa = {'version': activa['version'], 'mae': round(mae_a, 4), 'rmse': round(rmse_a, 4)}

    mejora_baseline = ent.mae < ent.mae_baseline and ent.rmse < ent.rmse_baseline
    mejora_activa = comparacion_activa is None or (
        ent.mae < comparacion_activa['mae'] and ent.rmse < comparacion_activa['rmse'])
    activar = mejora_baseline and mejora_activa

    n = conn.execute('SELECT count(*)::int AS n FROM modelos_regresion').fetchone()['n']
    nueva = conn.execute(
        f"""INSERT INTO modelos_regresion
              (version, algoritmo, registros_entrenamiento, mae, rmse, mae_baseline, rmse_baseline, artefacto,
               activo, entrenado_por)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, false, %s) RETURNING {_CAMPOS}""",
        (f'v{n + 1}.0', ml.ALGORITMO, ent.registros, round(ent.mae, 4), round(ent.rmse, 4),
         round(ent.mae_baseline, 4), round(ent.rmse_baseline, 4), ml.serializar(ent.modelo), entrenado_por),
    ).fetchone()

    recalculados = 0
    if activar:
        conn.execute('UPDATE modelos_regresion SET activo = false WHERE activo')
        nueva = conn.execute(
            f'UPDATE modelos_regresion SET activo = true WHERE id = %s RETURNING {_CAMPOS}', (nueva['id'],)
        ).fetchone()
        ml._cache[nueva['id']] = ent.modelo
        recalculados = predictions.recalcular_todos(conn)  # RN-06

    if activar:
        motivo = 'La versión nueva mejora al baseline y a la versión activa; ahora es la versión activa.'
    elif not mejora_baseline:
        motivo = 'La versión nueva no mejora al baseline; se conserva la versión activa.'
    else:
        motivo = 'La versión nueva no mejora a la versión activa; se conserva la versión activa.'
    return {
        'version': nueva,
        'activada': activar,
        'motivo': motivo,
        'comparacion': {
            'nueva': {'mae': nueva['mae'], 'rmse': nueva['rmse']},
            'activa': comparacion_activa,
            'baseline': {'mae': nueva['mae_baseline'], 'rmse': nueva['rmse_baseline']},
        },
        'usuarios_recalculados': recalculados,
    }


def reentrenar(administrador_id: int) -> dict:
    """CU-15: entrena una versión nueva con las evaluaciones de los usuarios (sin nombre ni correo)."""
    if not ml.disponible():
        raise AppError(503, 'El entrenamiento del modelo no está disponible en este servidor', 'ML_NO_DISPONIBLE')
    with transaction() as conn:
        if not conn.execute('SELECT pg_try_advisory_xact_lock(%s) AS ok', (_CANDADO,)).fetchone()['ok']:
            raise AppError.conflict('Ya hay un reentrenamiento en proceso')
        elegibles = _usuarios_elegibles(conn)
        minimo = settings.MIN_USUARIOS_REENTRENAMIENTO
        if elegibles < minimo:
            raise AppError.conflict(
                f'Faltan {minimo - elegibles} usuario(s) con al menos dos simulaciones terminadas para reentrenar',
                {'usuarios_elegibles': elegibles, 'minimo': minimo})
        X, y, grupos = ml.pares(ml.evaluaciones(conn))
        ent = ml.entrenar(X, y, grupos)
        return registrar(conn, ent, administrador_id)


def entrenar_version_inicial(conn: Connection) -> dict | None:
    """Versión inicial con el dataset sintético del anexo 1 (solo si aún no hay ninguna versión)."""
    if conn.execute('SELECT 1 FROM modelos_regresion LIMIT 1').fetchone():
        return None
    X, y, grupos = ml.pares(ml.simular_cohorte())
    return registrar(conn, ml.entrenar(X, y, grupos), None)
