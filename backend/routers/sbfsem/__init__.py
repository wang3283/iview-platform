"""
SBFSEM API router package.

"""
from fastapi import APIRouter

from routers.sbfsem.stack import router as stack_router
from routers.sbfsem.segment import router as segment_router
from routers.sbfsem.recon import router as recon_router

router = APIRouter(prefix="/sbfsem", tags=["SBFSEM"])
router.include_router(stack_router)
router.include_router(segment_router)
router.include_router(recon_router)

# Compatibility: occasional `from routers.sbfsem import X` for models / helpers
from routers.sbfsem.models import *  # noqa: F401,F403
from routers.sbfsem.helpers import *  # noqa: F401,F403
