"""
Modelo de regresión del puntaje esperado (RN-07, RF-23).

Sigue el diseño del documento técnico (anexos 1 y 2): cada evaluación del
usuario es un vector con su puntaje (0 a 1) en las 15 subcategorías. El modelo
recibe la evaluación t y predice los 15 puntajes de la evaluación t+1.

  Entrada (19): test_index, global_score, cat_A, cat_B, subcat_1 … subcat_15
  Salida  (15): subcat_1 … subcat_15 en la evaluación siguiente
  cat_A = promedio de las 9 subcategorías de smishing; cat_B = de las 6 de phishing.

En la app, la evaluación 1 es el examen diagnóstico (da las 15 subcategorías)
y cada simulación finalizada genera una evaluación nueva: actualiza su
subcategoría y conserva el último puntaje de las demás.

Modelo: MultiOutputRegressor(HistGradientBoostingRegressor) con parámetros por
omisión. Baseline: repetir la última evaluación. scikit-learn se importa solo al
entrenar o predecir; si no está disponible, el sistema usa el baseline.
"""
import io
import logging
import pickle
from dataclasses import dataclass

import numpy as np
from psycopg import Connection

log = logging.getLogger('api.ml')

ALGORITMO = 'MultiOutputRegressor(HistGradientBoostingRegressor)'
N_SUB = 15
N_CAT_A = 9  # smishing; las 6 restantes son phishing


# --- Evaluaciones de los usuarios ----------------------------------------------

def orden_subcategorias(conn: Connection) -> list[int]:
    """Ids de las 15 subcategorías en el orden de las columnas del modelo: smishing (9) y phishing (6)."""
    filas = conn.execute(
        """SELECT sc.id FROM subcategorias sc JOIN tipos_ataque t ON t.id = sc.tipo_ataque_id
            ORDER BY (t.clave <> 'smishing'), sc.id"""
    ).fetchall()
    ids = [f['id'] for f in filas]
    if len(ids) != N_SUB:
        raise RuntimeError(f'El modelo espera {N_SUB} subcategorías y hay {len(ids)}')
    return ids


def evaluaciones(conn: Connection, usuario_id: int | None = None) -> dict[int, np.ndarray]:
    """
    Secuencia de evaluaciones por usuario (matriz n × 15, en orden cronológico).
    Solo usuarios con examen diagnóstico finalizado. No lee nombre ni correo (RN-24).
    """
    orden = orden_subcategorias(conn)
    columna = {sid: i for i, sid in enumerate(orden)}
    filtro = 'AND e.usuario_id = %(u)s' if usuario_id else ''
    diag = conn.execute(
        f"""SELECT e.usuario_id, p.subcategoria_id, o.puntuacion::float AS puntaje
              FROM examenes_diagnostico e
              JOIN respuestas_diagnostico r ON r.examen_id = e.id
              JOIN preguntas_diagnostico p ON p.id = r.pregunta_id
              JOIN opciones_diagnostico o ON o.id = r.opcion_id
             WHERE e.estado = 'finalizado' {filtro}""",
        {'u': usuario_id},
    ).fetchall()
    inicial: dict[int, np.ndarray] = {}
    for f in diag:
        inicial.setdefault(f['usuario_id'], np.full(N_SUB, np.nan))[columna[f['subcategoria_id']]] = f['puntaje']

    sims = conn.execute(
        f"""SELECT i.usuario_id, es.subcategoria_id, (i.puntaje / 100)::float AS puntaje
              FROM intentos i
              JOIN escenarios es ON es.id = i.escenario_id
              JOIN examenes_diagnostico e ON e.usuario_id = i.usuario_id AND e.estado = 'finalizado'
             WHERE i.estado = 'finalizado' AND i.fecha_fin >= e.fecha_fin {filtro.replace('e.usuario_id', 'i.usuario_id')}
             ORDER BY i.usuario_id, i.fecha_fin, i.id""",
        {'u': usuario_id},
    ).fetchall()

    secuencias: dict[int, list[np.ndarray]] = {}
    for uid, vector in inicial.items():
        if np.isnan(vector).any():  # examen incompleto (preguntas cambiadas a medio examen)
            vector = np.where(np.isnan(vector), np.nanmean(vector), vector)
        secuencias[uid] = [vector]
    for f in sims:
        if f['usuario_id'] not in secuencias:
            continue
        siguiente = secuencias[f['usuario_id']][-1].copy()
        siguiente[columna[f['subcategoria_id']]] = min(1.0, max(0.0, f['puntaje']))
        secuencias[f['usuario_id']].append(siguiente)
    return {uid: np.vstack(s) for uid, s in secuencias.items()}


def caracteristicas(vector: np.ndarray, indice: int) -> np.ndarray:
    """Fila de entrada del modelo para la evaluación número `indice` (1 = diagnóstico)."""
    return np.concatenate([
        [indice, vector.mean(), vector[:N_CAT_A].mean(), vector[N_CAT_A:].mean()],
        vector,
    ])


def pares(secuencias: dict) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Ventanas t → t+1: X (n × 19), y (n × 15) y el usuario de cada fila (para dividir sin mezclarlos)."""
    X, y, grupos = [], [], []
    for uid, s in secuencias.items():
        for t in range(len(s) - 1):
            X.append(caracteristicas(s[t], t + 1))
            y.append(s[t + 1])
            grupos.append(uid)
    if not X:
        return np.empty((0, 4 + N_SUB)), np.empty((0, N_SUB)), np.empty(0)
    return np.array(X), np.array(y), np.array(grupos)


# --- Datos sintéticos (anexo 1) ------------------------------------------------

def simular_cohorte(num_students: int = 3000, min_tests: int = 5, max_tests: int = 12, seed: int = 42) -> dict:
    """
    StudentCohortSimulator del anexo 1, sin pandas: mismas operaciones y mismo
    orden de llamadas al generador, por lo que produce los mismos puntajes.
    Devuelve {usuario: matriz n × 15}. Se usa para entrenar la versión inicial.
    """
    rng = np.random.default_rng(seed)
    n = num_students
    mu_general = np.clip(rng.normal(loc=0.55, scale=0.14, size=n), 0.20, 0.85)
    bias_a = rng.normal(loc=0.0, scale=0.08, size=n)
    bias_b = rng.normal(loc=0.0, scale=0.08, size=n)
    theta_0 = np.zeros((n, N_SUB))
    for idx in range(N_SUB):
        sesgo = bias_a if idx < N_CAT_A else bias_b
        ruido = rng.normal(loc=0.0, scale=0.05, size=n)
        theta_0[:, idx] = np.clip(mu_general + sesgo + ruido, 0.10, 0.90)
    alpha = rng.uniform(0.10, 0.28, size=(n, N_SUB))
    gamma = rng.uniform(0.15, 0.40, size=(n, 1))

    cohortes = {}
    for s in range(n):
        n_tests = rng.integers(min_tests, max_tests + 1)
        filas = []
        for t in range(n_tests):
            aprendizaje = alpha[s] * (1.0 - np.exp(-gamma[s][0] * t))
            fatiga_intra = -0.04 * (np.arange(N_SUB) / 14.0)
            fatiga_sesion = -0.06 if rng.random() < 0.15 else 0.0
            ruido_dia = rng.normal(loc=0.0, scale=0.03)
            ruido_item = rng.normal(loc=0.0, scale=0.04, size=N_SUB)
            crudo = theta_0[s] + aprendizaje + fatiga_intra + fatiga_sesion + ruido_dia + ruido_item
            filas.append(np.round(np.clip(crudo, 0.0, 1.0), 4))
        cohortes[f'USR_{s + 1:04d}'] = np.vstack(filas)
    return cohortes


# --- Entrenamiento y métricas --------------------------------------------------

@dataclass
class Entrenamiento:
    modelo: object
    registros: int
    mae: float
    rmse: float
    mae_baseline: float
    rmse_baseline: float
    X_prueba: np.ndarray
    y_prueba: np.ndarray


def _metricas(y_real: np.ndarray, y_pred: np.ndarray) -> tuple[float, float]:
    error = y_real - y_pred
    return float(np.mean(np.abs(error))), float(np.sqrt(np.mean(error ** 2)))


def entrenar(X: np.ndarray, y: np.ndarray, grupos: np.ndarray, semilla: int = 42) -> Entrenamiento:
    """División 80/20 por usuario (GroupShuffleSplit), entrenamiento y métricas del modelo y del baseline."""
    from sklearn.ensemble import HistGradientBoostingRegressor
    from sklearn.model_selection import GroupShuffleSplit
    from sklearn.multioutput import MultiOutputRegressor

    gss = GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=semilla)
    ent, prueba = next(gss.split(X, y, grupos))
    modelo = MultiOutputRegressor(HistGradientBoostingRegressor(random_state=semilla))
    modelo.fit(X[ent], y[ent])
    pred = np.clip(modelo.predict(X[prueba]), 0.0, 1.0)
    mae, rmse = _metricas(y[prueba], pred)
    # Baseline: la evaluación siguiente es igual a la actual (columnas subcat_1 … subcat_15 de la entrada).
    mae_b, rmse_b = _metricas(y[prueba], X[prueba][:, 4:])
    return Entrenamiento(modelo, len(X), mae, rmse, mae_b, rmse_b, X[prueba], y[prueba])


def evaluar_en(modelo, X: np.ndarray, y: np.ndarray) -> tuple[float, float]:
    """Métricas de un modelo ya entrenado (la versión activa) con otro conjunto de prueba."""
    return _metricas(y, np.clip(modelo.predict(X), 0.0, 1.0))


def serializar(modelo) -> bytes:
    buf = io.BytesIO()
    pickle.dump(modelo, buf, protocol=pickle.HIGHEST_PROTOCOL)
    return buf.getvalue()


# --- Modelo activo y predicción ------------------------------------------------

_cache: dict[int, object] = {}


def disponible() -> bool:
    try:
        import sklearn  # noqa: F401
        return True
    except Exception:  # ImportError o DLL bloqueada por el sistema operativo
        return False


def cargar(conn: Connection, modelo_id: int):
    """Modelo deserializado de la base de datos (se guarda en memoria por versión)."""
    if modelo_id not in _cache:
        fila = conn.execute('SELECT artefacto FROM modelos_regresion WHERE id = %s', (modelo_id,)).fetchone()
        _cache[modelo_id] = pickle.loads(fila['artefacto'])  # solo la API escribe esta columna
    return _cache[modelo_id]


def modelo_activo(conn: Connection) -> dict | None:
    return conn.execute('SELECT id, version FROM modelos_regresion WHERE activo').fetchone()


def predecir(conn: Connection, secuencia: np.ndarray) -> tuple[np.ndarray, int | None]:
    """
    Puntaje esperado en las 15 subcategorías para la siguiente evaluación y el
    id del modelo que lo calculó. Sin modelo activo, o si scikit-learn no está
    disponible, se usa el criterio del baseline (modelo_id = None).
    """
    ultima = secuencia[-1]
    activo = modelo_activo(conn)
    if not activo or not disponible():
        return ultima, None
    try:
        modelo = cargar(conn, activo['id'])
        fila = caracteristicas(ultima, len(secuencia)).reshape(1, -1)
        return np.clip(modelo.predict(fila)[0], 0.0, 1.0), activo['id']
    except Exception:
        log.exception('No se pudo usar el modelo %s; se usa el baseline', activo['version'])
        return ultima, None
