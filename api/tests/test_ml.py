"""Pruebas del modelo de regresión sin BD: datos sintéticos, ventanas t → t+1 y entrenamiento."""
import numpy as np
import pytest

from app.modules import ml


def test_simulador_reproduce_el_anexo_1():
    c = ml.simular_cohorte()
    assert len(c) == 3000
    assert sum(len(s) for s in c.values()) == 25638  # cifras del documento técnico
    X, y, grupos = ml.pares(c)
    assert X.shape == (22638, 19) and y.shape == (22638, 15)
    assert len(set(grupos)) == 3000


def test_caracteristicas():
    v = np.array([0.2] * 9 + [0.8] * 6)
    f = ml.caracteristicas(v, 3)
    assert f[0] == 3
    assert f[1] == pytest.approx(v.mean())
    assert (f[2], f[3]) == (pytest.approx(0.2), pytest.approx(0.8))
    assert list(f[4:]) == list(v)


def test_modelo_mejora_al_baseline():
    pytest.importorskip('sklearn')
    X, y, grupos = ml.pares(ml.simular_cohorte(num_students=400))
    e = ml.entrenar(X, y, grupos)
    assert e.mae < e.mae_baseline and e.rmse < e.rmse_baseline
    # El modelo serializado predice lo mismo que el original.
    import pickle
    copia = pickle.loads(ml.serializar(e.modelo))
    assert np.allclose(copia.predict(e.X_prueba[:5]), e.modelo.predict(e.X_prueba[:5]))
