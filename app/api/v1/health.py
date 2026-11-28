from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app.models.errors import ErrorResponse
from app.models.health import HealthResponse
from app.services.health import check_dependencies

router = APIRouter(prefix="/health", tags=["Health"])


@router.get("", response_model=HealthResponse)
async def health() -> HealthResponse:
    return HealthResponse(status="ok")


@router.get("/ready", response_model=HealthResponse, responses={503: {"model": ErrorResponse}})
async def readiness(request: Request):
    from app.core.errors import ErrorCode, error_response

    checks = await check_dependencies(request.app.state.clients, request.app.state.settings)
    if "unavailable" in checks.values():
        return error_response(
            request,
            503,
            ErrorCode.DEPENDENCY_UNAVAILABLE,
            "A required dependency is unavailable.",
            [{"dependency": key, "status": value} for key, value in checks.items()],
        )
    return JSONResponse(HealthResponse(status="ready", dependencies=checks).model_dump())
