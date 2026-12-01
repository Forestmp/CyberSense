"""Rutas del modelo de regresión (solo administrador)."""
from fastapi import APIRouter

from app.modules import model_service as service
from app.security import Admin

router = APIRouter(prefix='/api/model', tags=['model'])


@router.get('')
def estado(_: Admin):
    """Versión activa, historial de versiones y si ya se puede reentrenar (RN-26)."""
    return service.estado()


@router.post('/retrain')
def reentrenar(yo: Admin):
    """CU-15: entrena una versión nueva y la activa solo si mejora (RF-23)."""
    return service.reentrenar(yo['id'])
