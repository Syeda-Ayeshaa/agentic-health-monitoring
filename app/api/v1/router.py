from fastapi import APIRouter

from app.api.v1.assistant import router as assistant_router
from app.api.v1.care_plans import care_plan_router
from app.api.v1.care_plans import episode_router as care_plans_episode_router
from app.api.v1.episodes import router as episodes_router
from app.api.v1.health import router as health_router
from app.api.v1.observations import corrections_router as observation_corrections_router
from app.api.v1.observations import jobs_router as ingestion_jobs_router
from app.api.v1.observations import router as observations_router
from app.api.v1.patients import router as patients_router
from app.api.v1.prescriptions import documents_router
from app.api.v1.prescriptions import router as prescriptions_router
from app.api.v1.rag import clinician_router as rag_clinician_router
from app.api.v1.rag import episode_router as rag_episode_router
from app.api.v1.twin import router as twin_router
from app.api.v1.workflows import case_router, reminder_router
from app.api.v1.workflows import episode_router as workflow_episode_router

router = APIRouter(prefix="/api/v1")
router.include_router(health_router)
router.include_router(patients_router)
router.include_router(episodes_router)
router.include_router(observations_router)
router.include_router(ingestion_jobs_router)
router.include_router(observation_corrections_router)
router.include_router(care_plans_episode_router)
router.include_router(care_plan_router)
router.include_router(prescriptions_router)
router.include_router(documents_router)
router.include_router(twin_router)
router.include_router(rag_clinician_router)
router.include_router(rag_episode_router)
router.include_router(workflow_episode_router)
router.include_router(case_router)
router.include_router(reminder_router)
router.include_router(assistant_router)

clinician_router = APIRouter(prefix="/api/v1")
clinician_router.include_router(health_router)
clinician_router.include_router(assistant_router)
