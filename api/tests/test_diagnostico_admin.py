"""Pruebas de la administración del examen diagnóstico (CU-14, RF-22, RN-25)."""
from tests.conftest import auth

PREGUNTA = {
    'subcategoria': 'premio_falso',
    'enunciado': 'Te llega este SMS. ¿Qué haces?',
    'contenido': {'formato': 'sms', 'remitente': 'SORTEOS', 'mensaje': 'Ganaste un celular. Paga el envío aquí.'},
    'senales': ['Premio de un sorteo en el que no participaste'],
    'opciones': [
        {'texto': 'Pago el envío', 'puntuacion': 0},
        {'texto': 'Lo reporto como spam', 'puntuacion': 1},
    ],
}


def test_listado_y_resumen(client, admin, registrar):
    r = client.get('/api/diagnostic/questions', headers=auth(admin['token'])).json()
    assert r['resumen'] == {'con_activa': 15, 'subcategorias': 15}
    assert client.get('/api/diagnostic/questions', headers=auth(registrar()['token'])).status_code == 403
    smishing = client.get('/api/diagnostic/questions', params={'tipo': 'smishing', 'activa': True},
                          headers=auth(admin['token'])).json()['datos']
    assert len(smishing) == 9


def test_validacion_rn25(client, admin):
    sin_segura = {**PREGUNTA, 'opciones': [{'texto': 'A', 'puntuacion': 0}, {'texto': 'B', 'puntuacion': 0.5}]}
    r = client.post('/api/diagnostic/questions', json=sin_segura, headers=auth(admin['token']))
    assert r.status_code == 400
    assert 'puntuación 1' in r.json()['error']['details'][0]['mensaje']
    una = {**PREGUNTA, 'opciones': [{'texto': 'A', 'puntuacion': 1}]}
    assert client.post('/api/diagnostic/questions', json=una, headers=auth(admin['token'])).status_code == 400


def test_crear_activar_y_editar(client, admin, registrar):
    t = auth(admin['token'])
    nueva = client.post('/api/diagnostic/questions', json=PREGUNTA, headers=t).json()['pregunta']
    assert nueva['activa'] is False  # su subcategoría ya tenía pregunta activa
    assert nueva['senales'] == PREGUNTA['senales']

    original = next(p for p in client.get('/api/diagnostic/questions', params={'activa': True}, headers=t).json()['datos']
                    if p['subcategoria'] == 'premio_falso')

    # RN-25: no se puede desactivar la única activa.
    r = client.patch(f"/api/diagnostic/questions/{original['id']}", json={'activa': False}, headers=t)
    assert r.status_code == 409

    # Activar la nueva desactiva la original y conserva su orden.
    r = client.patch(f"/api/diagnostic/questions/{nueva['id']}", json={'activa': True}, headers=t).json()['pregunta']
    assert (r['activa'], r['orden']) == (True, original['orden'])
    assert client.get(f"/api/diagnostic/questions/{original['id']}", headers=t).json()['pregunta']['activa'] is False

    # Un usuario responde el examen con la pregunta nueva; editarla crea una versión nueva.
    registrar()
    editada = {**PREGUNTA, 'enunciado': 'Recibes este SMS de un número desconocido. ¿Qué haces?'}
    r = client.put(f"/api/diagnostic/questions/{nueva['id']}", json=editada, headers=t).json()
    assert r['version_nueva'] is True
    assert r['pregunta']['id'] != nueva['id'] and r['pregunta']['activa'] is True
    assert client.get(f"/api/diagnostic/questions/{nueva['id']}", headers=t).json()['pregunta']['activa'] is False

    # Se restaura la pregunta original para el resto de las pruebas.
    client.patch(f"/api/diagnostic/questions/{original['id']}", json={'activa': True}, headers=t)
    r = client.get('/api/diagnostic/questions', headers=t).json()
    assert r['resumen']['con_activa'] == 15
