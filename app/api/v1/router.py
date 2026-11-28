from fastapi import APIRouter

from app.api.v1.episodes import router as episodes_router
from app.api.v1.health import router as health_router
from app.api.v1.observations import router as observations_router
from app.api.v1.patients import router as patients_router

router = APIRouter(prefix="/api/v1")
router.include_router(health_router)
router.include_router(patients_router)
router.include_router(episodes_router)
router.include_router(observations_router)
