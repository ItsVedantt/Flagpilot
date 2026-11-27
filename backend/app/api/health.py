from datetime import datetime, timezone
from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.database import get_db
from app.schemas.flags import FlagsmithHealthInfo, HealthResponse
from app.services.flagsmith import flagsmith_service

router = APIRouter(prefix="/health", tags=["Health"])


@router.get("", response_model=HealthResponse)
async def check_health(db: Session = Depends(get_db)):
    """
    Health check endpoint:
    Verifies FastAPI responsiveness, SQLite connectivity, environment key status,
    and probes the local Flagsmith instance (/health).
    """
    db_status = "connected"
    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:
        db_status = f"unhealthy: {str(exc)}"

    configured_envs = flagsmith_service.get_configured_environments()
    mgmt_ready = flagsmith_service.is_management_token_configured()
    flagsmith_ready = any(configured_envs.values()) or mgmt_ready
    instance_health = await flagsmith_service.check_instance_health()

    return HealthResponse(
        status="healthy" if db_status == "connected" else "degraded",
        version="1.0.0",
        timestamp=datetime.now(timezone.utc),
        database=db_status,
        flagsmith_configured=flagsmith_ready,
        management_token_configured=mgmt_ready,
        environments_configured=configured_envs,
        flagsmith_instance=FlagsmithHealthInfo(**instance_health),
    )
