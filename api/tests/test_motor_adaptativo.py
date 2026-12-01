"""Pruebas unitarias del motor adaptativo (función pura, sin BD): RN-08 a RN-11 y RN-31."""
import pytest

from app.modules.selector import dificultad_por_probabilidad, elegir


def esc(codigo, sub, dificultad, completados=0):
    return {'id': codigo, 'codigo': codigo, 'titulo': codigo, 'subcategoria': sub, 'dificultad': dificultad,
            'completados': completados}


def pred(sub, prob, nombre=None):
    return {'subcategoria': sub, 'subcategoria_nombre': nombre or sub, 'probabilidad_error': prob,
            'modelo_version': None}


@pytest.mark.parametrize('p, nivel', [(0.9, 1), (0.51, 1), (0.5, 2), (0.3, 2), (0.29, 3), (0.0, 3)])
def test_dificultad_segun_probabilidad(p, nivel):
    assert dificultad_por_probabilidad(p) == nivel


def test_elige_la_subcategoria_con_mayor_probabilidad():
    cands = [esc('A1', 'a', 1), esc('B1', 'b', 1), esc('B3', 'b', 3)]
    r = elegir(cands, [pred('b', 0.2, 'Premio falso'), pred('a', 0.1)], [])
    assert r['subcategoria'] == 'b'
    assert r['escenario']['codigo'] == 'B3'  # 20 % → avanzado
    assert r['motivo'].startswith('Tu probabilidad de error en «Premio falso» es de 20 %')
    assert r['modelo'] == 'baseline'


def test_salta_subcategorias_sin_escenarios_disponibles():
    cands = [esc('A1', 'a', 2), esc('B1', 'b', 1, completados=1)]
    r = elegir(cands, [pred('b', 0.8), pred('a', 0.4)], [])
    assert r['escenario']['codigo'] == 'A1'
    assert 'mayor probabilidad de error que tiene escenarios disponibles' in r['motivo']


def test_no_recomienda_completados_rn10():
    assert elegir([esc('A1', 'a', 1, completados=2)], [pred('a', 0.9)], []) is None
    assert elegir([esc('A1', 'a', 1)], [], []) is None  # sin diagnóstico no hay predicciones


def test_sube_un_nivel_tras_dos_resultados_altos_rn09():
    cands = [esc('A1', 'a', 1), esc('A2', 'a', 2)]
    recientes = [{'puntaje': 90, 'es_vulnerable': False}, {'puntaje': 85, 'es_vulnerable': False}]
    r = elegir(cands, [pred('a', 0.7)], recientes)  # 70 % → básico, +1 → intermedio
    assert (r['dificultad_objetivo'], r['escenario']['codigo']) == (2, 'A2')
    assert 'subimos un nivel' in r['motivo']
    # Con 80 exactos no sube (debe ser más de 80).
    r = elegir(cands, [pred('a', 0.7)], [{'puntaje': 80, 'es_vulnerable': False}] * 2)
    assert r['dificultad_objetivo'] == 1


def test_baja_un_nivel_tras_tres_vulnerables_rn11():
    cands = [esc('A2', 'a', 2), esc('A3', 'a', 3)]
    recientes = [{'puntaje': 40, 'es_vulnerable': True}] * 3
    r = elegir(cands, [pred('a', 0.1)], recientes)  # 10 % → avanzado, −1 → intermedio
    assert (r['dificultad_objetivo'], r['escenario']['codigo']) == (2, 'A2')
    assert 'bajamos un nivel' in r['motivo']


def test_dificultad_mas_cercana_y_empate_hacia_la_menor_rn31():
    # Objetivo intermedio sin escenarios intermedios: básico y avanzado están a la misma distancia.
    r = elegir([esc('A3', 'a', 3), esc('A1', 'a', 1)], [pred('a', 0.4)], [])
    assert r['escenario']['codigo'] == 'A1'
    assert 'elegimos la más cercana' in r['motivo']
