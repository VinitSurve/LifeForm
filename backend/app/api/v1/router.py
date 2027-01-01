"""Versioned API v1 router."""

from fastapi import APIRouter

from app.api.v1 import account, ai, analytics, anatomy, cloud, health, ocr, simulator

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(account.router)
api_router.include_router(analytics.router)
api_router.include_router(ocr.router)
api_router.include_router(simulator.router)
api_router.include_router(ai.router)
api_router.include_router(anatomy.router)
api_router.include_router(cloud.router)
