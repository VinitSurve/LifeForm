"""Two-Mode What If? simulation endpoint."""

from fastapi import APIRouter, Depends

from app.core.auth import AuthenticatedUser, get_current_user
from app.schemas.domain import WhatIfRequest, WhatIfResponse
from app.services.simulator import run_what_if_simulation

router = APIRouter(prefix="/simulator", tags=["simulator"])


@router.post("/what-if", response_model=WhatIfResponse)
async def simulate_what_if(
    payload: WhatIfRequest,
    _user: AuthenticatedUser = Depends(get_current_user),
) -> WhatIfResponse:
    return run_what_if_simulation(payload)
