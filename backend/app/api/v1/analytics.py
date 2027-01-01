"""Deterministic personal baseline and trend endpoints."""

from fastapi import APIRouter, Depends

from app.core.auth import AuthenticatedUser, get_current_user
from app.schemas.domain import BaselineRequest, BaselineResponse
from app.services.analytics import compute_baselines_and_trends

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.post("/baselines", response_model=BaselineResponse)
async def calculate_baselines(
    payload: BaselineRequest,
    _user: AuthenticatedUser = Depends(get_current_user),
) -> BaselineResponse:
    return compute_baselines_and_trends(payload)
