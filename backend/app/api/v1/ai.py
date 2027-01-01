"""Controlled AI explanation endpoint."""

from fastapi import APIRouter, Depends

from app.core.auth import AuthenticatedUser, get_current_user
from app.core.config import Settings, get_settings
from app.schemas.domain import AIExplainRequest, AIExplainResponse
from app.services.ai_adapter import generate_grounded_explanation

router = APIRouter(prefix="/ai", tags=["ai"])


@router.post("/explain", response_model=AIExplainResponse)
async def explain_health_context(
    payload: AIExplainRequest,
    _user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> AIExplainResponse:
    return await generate_grounded_explanation(payload, settings)
