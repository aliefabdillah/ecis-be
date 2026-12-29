from fastapi import APIRouter

from app.api.v1 import auth, companies, employees, master_data, recommendations
from app.schemas.common import ErrorOut

router = APIRouter(
    prefix="/api/v1",
    responses={status: {"model": ErrorOut} for status in (401, 403, 404, 409, 422, 429, 500, 503)},
)
for module in (auth, companies, employees, master_data, recommendations):
    router.include_router(module.router)
