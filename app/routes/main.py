from fastapi import APIRouter

from app.routes import health, infomation_points, user_insight

api_router = APIRouter()

api_router.include_router(infomation_points.router)
api_router.include_router(user_insight.router)
api_router.include_router(health.router)
