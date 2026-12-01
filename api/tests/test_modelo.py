"""
Pruebas del modelo de regresión con BD: versión activa, predicciones (RN-07),
recomendación (CU-06), reentrenamiento (CU-15, RF-23, RN-26) y RN-22.
Al terminar se desactiva el modelo para que el resto de las pruebas use el baseline.
"""
import pytest

from app.config import settings
from app.db import transaction
from app.modules import ml, model_service
from tests.conftest import auth


@pytest.fixture
def modelo_activo(client):
    pytest.importorskip('sklearn')
    with transaction() as conn:
        X, y, grupos = ml.pares(ml.simular_cohorte(num_students=400))
        r = model_service.registrar(conn, ml.entrenar(X, y, grupos), None)
    assert r['activada'] is True
    yield r['version']
    with transaction() as conn:
        conn.execute('UPDATE modelos_regresion SET activo = false')
        conn.execute('UPDATE predicciones_error SET modelo_id = NULL')


def test_simulacion_requiere_diagnostico_rn22(client, registrar):
    u = registrar(diagnostico=False)
    e = next(x for x in client.get('/api/scenarios', headers=auth(u['token'])).json()['datos'])
    r = client.post('/api/attempts', json={'escenario_id': e['id']}, headers=auth(u['token']))
    assert (r.status_code, r.json()['error']['code']) == (409, 'DIAGNOSTICO_PENDIENTE')


def test_prediccion_y_recomendacion_con_el_modelo(client, registrar, modelo_activo):
    u = registrar()
    m = client.get(f"/api/users/{u['usuario']['id']}/metrics", headers=auth(u['token'])).json()
    assert len(m['predicciones']) == 15
    assert all(p['modelo_version'] == modelo_activo['version'] for p in m['predicciones'])

    rec = client.get('/api/scenarios/recommended', headers=auth(u['token'])).json()['recomendacion']
    assert rec['escenario']['codigo'] == 'PH-001'  # el único escenario disponible
    assert rec['modelo'] == modelo_activo['version']
    assert rec['motivo'].startswith('Tu probabilidad de error en «Alertas de seguridad de TI»')


def test_estado_y_reentrenamiento(client, admin, registrar, monkeypatch):
    t = auth(admin['token'])
    estado = client.get('/api/model', headers=t).json()
    assert estado['reentrenamiento']['minimo'] == 30
    assert client.get('/api/model', headers=auth(registrar()['token'])).status_code == 403

    # RN-26: sin suficientes usuarios no se puede reentrenar.
    r = client.post('/api/model/retrain', headers=t)
    assert r.status_code == 409
    assert r.json()['error']['details']['minimo'] == 30

    pytest.importorskip('sklearn')
    # Usuarios con dos simulaciones terminadas cada uno (repiten PH-001).
    for _ in range(3):
        u = registrar()
        for textos in (['Ignorar el mensaje'], ['Abrir el enlace', 'Introducir la información solicitada']):
            e = next(x for x in client.get('/api/scenarios', headers=auth(u['token'])).json()['datos'])
            inicio = client.post('/api/attempts', json={'escenario_id': e['id']}, headers=auth(u['token'])).json()
            intento_id, paso = inicio['intento']['id'], inicio['paso']
            for texto in textos:
                op = next(o for o in paso['opciones'] if o['texto'] == texto)
                paso = client.post(f'/api/attempts/{intento_id}/responses', json={'opcion_id': op['id']},
                                   headers=auth(u['token'])).json()['paso']
            client.post(f'/api/attempts/{intento_id}/finish', headers=auth(u['token']))
            client.post(f'/api/attempts/{intento_id}/confirm-feedback', headers=auth(u['token']))

    monkeypatch.setattr(settings, 'MIN_USUARIOS_REENTRENAMIENTO', 3)
    r = client.post('/api/model/retrain', headers=t)
    assert r.status_code == 200, r.text
    res = r.json()
    assert res['version']['entrenado_por'] == admin['usuario']['id']
    assert set(res['comparacion']) == {'nueva', 'activa', 'baseline'}
    # RF-23: se registra siempre, pero solo queda activa si mejora al baseline y a la activa.
    c = res['comparacion']
    mejora = c['nueva']['mae'] < c['baseline']['mae'] and c['nueva']['rmse'] < c['baseline']['rmse']
    assert res['activada'] == mejora
    estado = client.get('/api/model', headers=t).json()
    assert estado['versiones'][0]['version'] == res['version']['version']
    if res['activada']:
        with transaction() as conn:
            conn.execute('UPDATE modelos_regresion SET activo = false')
