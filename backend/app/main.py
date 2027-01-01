from contextlib import asynccontextmanager
import asyncio

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api import admin, auth, reservations, rooms, statistics
from app.services import expiry as expiry_service
from app.services.admin import AdminError
from app.services.auth import AuthError
from app.services.reservations import ReservationError
from app.services.rooms import RoomQueryError
from app.services.statistics import StatisticsError


def health() -> dict[str, str]:
    """仅检查 API 进程，避免把进程存活误报为数据库可用。"""
    return {"service": "quietseat", "status": "ok"}


def _status_code_name(status: int) -> str:
    return {
        401: "UNAUTHENTICATED",
        403: "FORBIDDEN",
        404: "NOT_FOUND",
        405: "METHOD_NOT_ALLOWED",
    }.get(status, f"HTTP_{status}")


def create_app() -> FastAPI:
    @asynccontextmanager
    async def lifespan(app_instance: FastAPI):
        stop_event = asyncio.Event()
        task = None
        interval = expiry_service.configured_interval()
        if interval is not None:
            profile = getattr(app_instance.state, "db_profile", "app")
            task = asyncio.create_task(
                expiry_service.periodic_expiry(interval, stop_event, profile=profile)
            )
            app_instance.state.expiry_task = task
        try:
            yield
        finally:
            if task is not None:
                stop_event.set()
                await task

    app = FastAPI(title="静隅 QuietSeat", version="0.1.0", lifespan=lifespan)
    app.include_router(auth.router, prefix="/api")
    app.include_router(admin.router, prefix="/api")
    app.include_router(rooms.router, prefix="/api")
    app.include_router(reservations.router, prefix="/api")
    app.include_router(statistics.router, prefix="/api")
    app.add_api_route("/api/health", health, methods=["GET"], tags=["系统"])

    @app.exception_handler(StatisticsError)
    async def statistics_error_handler(request: Request, exc: StatisticsError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"code": exc.code, "message": exc.message})

    @app.exception_handler(AdminError)
    async def admin_error_handler(request: Request, exc: AdminError) -> JSONResponse:
        content = {"code": exc.code, "message": exc.message}
        content.update(exc.extra)
        return JSONResponse(status_code=exc.status_code, content=jsonable_encoder(content))

    @app.exception_handler(AuthError)
    async def auth_error_handler(request: Request, exc: AuthError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"code": exc.code, "message": exc.message})

    @app.exception_handler(RoomQueryError)
    async def room_error_handler(request: Request, exc: RoomQueryError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"code": exc.code, "message": exc.message})

    @app.exception_handler(ReservationError)
    async def reservation_error_handler(request: Request, exc: ReservationError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"code": exc.code, "message": exc.message})

    @app.exception_handler(StarletteHTTPException)
    async def http_error_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        message = exc.detail if isinstance(exc.detail, str) else "请求失败"
        return JSONResponse(
            status_code=exc.status_code,
            content={"code": _status_code_name(exc.status_code), "message": message},
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"code": "VALIDATION_ERROR", "message": "请求参数不符合要求"})

    return app


app = create_app()
