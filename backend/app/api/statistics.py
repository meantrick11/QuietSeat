"""统计只读 HTTP 路由：鉴权、严格查询参数与错误映射。"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query, Request

from app.api.auth import database_profile, get_current_user, require_admin
from app.services import auth as auth_service
from app.services import statistics as service

router = APIRouter(tags=["统计"])


def clock_provider():
    return lambda: datetime.now(timezone.utc)


def require_student(user: dict = Depends(get_current_user)) -> dict:
    if user["role"] != "STUDENT":
        raise auth_service.Forbidden()
    return user


def _strict_query(request: Request, allowed: set[str]) -> None:
    seen = set()
    for key, _ in request.query_params.multi_items():
        if key not in allowed:
            raise service.StatisticsValidationError("未知查询参数")
        if key in seen:
            raise service.StatisticsValidationError("查询参数不得重复")
        seen.add(key)


@router.get("/me/statistics")
def me_statistics(
    request: Request,
    from_date: str | None = Query(None, alias="from"),
    to_date: str | None = Query(None, alias="to"),
    user: dict = Depends(require_student),
    profile: str = Depends(database_profile),
    clock=Depends(clock_provider),
) -> dict:
    _strict_query(request, {"from", "to"})
    return service.get_student_statistics(
        user["id"], from_date, to_date, clock=clock, profile=profile,
    )


@router.get("/admin/dashboard")
def admin_dashboard(
    request: Request,
    from_date: str | None = Query(None, alias="from"),
    to_date: str | None = Query(None, alias="to"),
    room_id: str | None = Query(None),
    include_heatmap: str | None = Query(None),
    _user: dict = Depends(require_admin),
    profile: str = Depends(database_profile),
    clock=Depends(clock_provider),
) -> dict:
    _strict_query(request, {"from", "to", "room_id", "include_heatmap"})
    return service.get_admin_dashboard(
        from_date, to_date, room_id, include_heatmap, clock=clock, profile=profile,
    )


@router.get("/admin/heatmap")
def admin_heatmap(
    request: Request,
    from_date: str | None = Query(None, alias="from"),
    to_date: str | None = Query(None, alias="to"),
    room_id: str | None = Query(None),
    _user: dict = Depends(require_admin),
    profile: str = Depends(database_profile),
    clock=Depends(clock_provider),
) -> dict:
    _strict_query(request, {"from", "to", "room_id"})
    return service.get_admin_heatmap(
        from_date, to_date, room_id, clock=clock, profile=profile,
    )
