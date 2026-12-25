"""API and page routers package."""

from app.routers.admin import router as admin_router
from app.routers.candidate import router as candidate_router
from app.routers.exam import router as exam_router

__all__ = ["admin_router", "candidate_router", "exam_router"]
