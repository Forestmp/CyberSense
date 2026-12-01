"""
Administración de las preguntas del examen diagnóstico (CU-14, RF-22, RN-25).

- Cada subcategoría tiene exactamente una pregunta activa; activar otra
  desactiva la anterior y no se puede desactivar la única activa.
- Una pregunta nueva se guarda inactiva, o activa si su subcategoría no tenía.
- Editar una pregunta que ya se respondió crea una versión nueva y retira la
  anterior, para que los exámenes finalizados conserven su puntaje.
"""
from typing import Annotated, Literal

from fastapi import APIRouter, Path, Query
from psycopg import Connection
from psycopg.types.json import Jsonb
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator

from app.db import pool, transaction
from app.errors import AppError
from app.modules.scenarios_schemas import Clave, Texto, _contenido_paso
from app.security import Admin

router = APIRouter(prefix='/api/diagnostic/questions', tags=['diagnostic-admin'])

IdPath = Annotated[int, Path(gt=0)]


class OpcionIn(BaseModel):
    texto: Texto(300)
    puntuacion: float = Field(ge=0, le=1)


class PreguntaIn(BaseModel):
    model_config = ConfigDict(extra='forbid')
    subcategoria: Clave
    enunciado: Texto(1000, 5)
    contenido: Annotated[dict, AfterValidator(_contenido_paso)]
    senales: list[Texto(200, 3)] = Field(default_factory=list, max_length=10)
    opciones: list[OpcionIn] = Field(max_length=6)

    @field_validator('opciones')
    @classmethod
    def _rn25(cls, v):
        if len(v) < 2:
            raise ValueError('La pregunta necesita al menos 2 opciones')
        if not any(o.puntuacion == 1 for o in v):
            raise ValueError('Al menos una opción debe tener puntuación 1 (respuesta segura)')
        return v


class ListaQuery(BaseModel):
    tipo: Literal['phishing', 'smishing'] | None = None
    activa: bool | None = None


class ActivaIn(BaseModel):
    model_config = ConfigDict(extra='forbid')
    activa: bool


_SELECT = """
  SELECT p.id, p.orden, p.enunciado, p.contenido, p.activa, sc.clave AS subcategoria,
         sc.nombre AS subcategoria_nombre, t.clave AS tipo, t.nombre AS tipo_nombre,
         (SELECT count(*)::int FROM respuestas_diagnostico r WHERE r.pregunta_id = p.id) AS respuestas
    FROM preguntas_diagnostico p
    JOIN subcategorias sc ON sc.id = p.subcategoria_id
    JOIN tipos_ataque t ON t.id = sc.tipo_ataque_id"""


def _documento(conn: Connection, id_: int) -> dict:
    p = conn.execute(f'{_SELECT} WHERE p.id = %s', (id_,)).fetchone()
    if not p:
        raise AppError.not_found('Pregunta no encontrada')
    contenido = dict(p.pop('contenido') or {})
    p['senales'] = contenido.pop('senales', [])
    p['contenido'] = contenido
    p['opciones'] = conn.execute(
        'SELECT id, orden, texto, puntuacion FROM opciones_diagnostico WHERE pregunta_id = %s ORDER BY orden', (id_,)
    ).fetchall()
    return p


def _subcategoria(conn: Connection, clave: str) -> int:
    fila = conn.execute('SELECT id FROM subcategorias WHERE clave = %s', (clave,)).fetchone()
    if not fila:
        raise AppError.bad_request('Datos de entrada inválidos',
                                   [{'campo': 'body.subcategoria', 'mensaje': 'Subcategoría desconocida'}])
    return fila['id']


def _activa_de(conn: Connection, subcategoria_id: int) -> dict | None:
    return conn.execute(
        'SELECT id, orden FROM preguntas_diagnostico WHERE subcategoria_id = %s AND activa FOR UPDATE',
        (subcategoria_id,),
    ).fetchone()


def _siguiente_orden(conn: Connection) -> int:
    return conn.execute(
        'SELECT COALESCE(max(orden), 0) + 1 AS n FROM preguntas_diagnostico WHERE activa'
    ).fetchone()['n']


def _insertar(conn: Connection, doc: PreguntaIn, subcategoria_id: int, orden: int, activa: bool) -> int:
    id_ = conn.execute(
        """INSERT INTO preguntas_diagnostico (subcategoria_id, orden, enunciado, contenido, activa)
           VALUES (%s, %s, %s, %s, %s) RETURNING id""",
        (subcategoria_id, orden, doc.enunciado, Jsonb({**doc.contenido, 'senales': doc.senales}), activa),
    ).fetchone()['id']
    for i, o in enumerate(doc.opciones, start=1):
        conn.execute('INSERT INTO opciones_diagnostico (pregunta_id, orden, texto, puntuacion) VALUES (%s, %s, %s, %s)',
                     (id_, i, o.texto, round(o.puntuacion, 2)))
    return id_


@router.get('')
def listar(_: Admin, q: Annotated[ListaQuery, Query()]):
    """Preguntas por subcategoría y cuántas subcategorías tienen pregunta activa (por ejemplo, 15 de 15)."""
    cond, params = [], []
    if q.tipo:
        cond.append('t.clave = %s')
        params.append(q.tipo)
    if q.activa is not None:
        cond.append('p.activa = %s')
        params.append(q.activa)
    where = f'WHERE {" AND ".join(cond)}' if cond else ''
    with pool.connection() as conn:
        filas = conn.execute(f'{_SELECT} {where} ORDER BY p.activa DESC, p.orden, p.id', params).fetchall()
        resumen = conn.execute(
            """SELECT (SELECT count(DISTINCT subcategoria_id)::int FROM preguntas_diagnostico WHERE activa) AS con_activa,
                      (SELECT count(*)::int FROM subcategorias) AS subcategorias"""
        ).fetchone()
    for f in filas:
        f.pop('contenido')
    return {'datos': filas, 'resumen': resumen}


@router.get('/{id}')
def obtener(_: Admin, id: IdPath):
    """La pregunta como la verá el usuario, con sus opciones y puntuaciones."""
    with pool.connection() as conn:
        return {'pregunta': _documento(conn, id)}


@router.post('', status_code=201)
def crear(_: Admin, doc: PreguntaIn):
    with transaction() as conn:
        sub = _subcategoria(conn, doc.subcategoria)
        actual = _activa_de(conn, sub)
        id_ = (_insertar(conn, doc, sub, actual['orden'], activa=False) if actual
               else _insertar(conn, doc, sub, _siguiente_orden(conn), activa=True))
        return {'pregunta': _documento(conn, id_)}


@router.put('/{id}')
def editar(_: Admin, id: IdPath, doc: PreguntaIn):
    with transaction() as conn:
        actual = conn.execute(
            """SELECT p.id, p.orden, p.activa, p.subcategoria_id,
                      EXISTS (SELECT 1 FROM respuestas_diagnostico r WHERE r.pregunta_id = p.id) AS respondida
                 FROM preguntas_diagnostico p WHERE p.id = %s FOR UPDATE""",
            (id,),
        ).fetchone()
        if not actual:
            raise AppError.not_found('Pregunta no encontrada')
        sub = _subcategoria(conn, doc.subcategoria)
        if actual['activa'] and sub != actual['subcategoria_id']:
            raise AppError.conflict('Para cambiar la subcategoría de una pregunta activa, primero activa otra '
                                    'pregunta en su subcategoría actual (RN-25)')

        if actual['respondida']:
            # Versión nueva: la anterior queda inactiva con sus respuestas y puntuaciones intactas.
            conn.execute('UPDATE preguntas_diagnostico SET activa = false WHERE id = %s', (id,))
            nuevo = _insertar(conn, doc, sub, actual['orden'], activa=actual['activa'])
            return {'pregunta': _documento(conn, nuevo), 'version_nueva': True}

        conn.execute(
            'UPDATE preguntas_diagnostico SET subcategoria_id = %s, enunciado = %s, contenido = %s WHERE id = %s',
            (sub, doc.enunciado, Jsonb({**doc.contenido, 'senales': doc.senales}), id),
        )
        conn.execute('DELETE FROM opciones_diagnostico WHERE pregunta_id = %s', (id,))
        for i, o in enumerate(doc.opciones, start=1):
            conn.execute('INSERT INTO opciones_diagnostico (pregunta_id, orden, texto, puntuacion) VALUES (%s, %s, %s, %s)',
                         (id, i, o.texto, round(o.puntuacion, 2)))
        return {'pregunta': _documento(conn, id), 'version_nueva': False}


@router.patch('/{id}')
def cambiar_activa(_: Admin, id: IdPath, datos: ActivaIn):
    """Activar una pregunta desactiva la que estaba activa en su subcategoría (RN-25)."""
    with transaction() as conn:
        p = conn.execute('SELECT id, activa, subcategoria_id FROM preguntas_diagnostico WHERE id = %s FOR UPDATE',
                         (id,)).fetchone()
        if not p:
            raise AppError.not_found('Pregunta no encontrada')
        if not datos.activa:
            if p['activa']:
                raise AppError.conflict('Es la única pregunta activa de su subcategoría; primero activa otra '
                                        'pregunta de esa subcategoría (RN-25)')
            return {'pregunta': _documento(conn, id)}
        if not p['activa']:
            anterior = _activa_de(conn, p['subcategoria_id'])
            if anterior:
                conn.execute('UPDATE preguntas_diagnostico SET activa = false WHERE id = %s', (anterior['id'],))
            orden = anterior['orden'] if anterior else _siguiente_orden(conn)
            conn.execute('UPDATE preguntas_diagnostico SET activa = true, orden = %s WHERE id = %s', (orden, id))
        return {'pregunta': _documento(conn, id)}
