"""预约创建、本人列表与详情、取消、签到与签退接口。"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field

from app.api.auth import database_profile, get_current_user
from app.services import reservations as service

router = APIRouter(tags=["预约"])

_PAYLOAD_KEYS = (
    "id", "seat_id", "start_time", "end_time", "status",
    "check_in_time", "check_out_time", "cancelled_at", "cancel_reason",
    "created_at", "updated_at",
)


class ReservationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    seat_id: int = Field(gt=0)
    start_time: datetime
    end_time: datetime


def current_time() -> datetime:
    return datetime.now(timezone.utc)


def _payload(row: dict) -> dict:
    return {key: row[key] for key in _PAYLOAD_KEYS}


@router.post("/reservations", status_code=201)
def create_reservation(
    payload: ReservationCreate,
    user: dict = Depends(get_current_user),
    profile: str = Depends(database_profile),
    now: datetime = Depends(current_time),
) -> dict:
    row = service.create_reservation(
        user["id"], payload.seat_id, payload.start_time, payload.end_time,
        now=now, profile=profile,
    )
    return _payload(row)


@router.get("/reservations")
def list_reservations(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user: dict = Depends(get_current_user),
    profile: str = Depends(database_profile),
) -> dict:
    result = service.list_reservations_page(
        user["id"], page=page, page_size=page_size, profile=profile,
    )
    return {
        "items": [_payload(item) for item in result["items"]],
        "total": result["total"],
    }


@router.get("/reservations/{reservation_id}")
def get_reservation(
    reservation_id: int,
    user: dict = Depends(get_current_user),
    profile: str = Depends(database_profile),
) -> dict:
    return _payload(service.get_reservation(user["id"], reservation_id, profile=profile))


@router.post("/reservations/{reservation_id}/cancel")
def cancel_reservation(
    reservation_id: int,
    user: dict = Depends(get_current_user),
    profile: str = Depends(database_profile),
    now: datetime = Depends(current_time),
) -> dict:
    return _payload(
        service.cancel_reservation(user["id"], reservation_id, now=now, profile=profile)
    )


@router.post("/reservations/{reservation_id}/check-in")
def check_in_reservation(
    reservation_id: int,
    user: dict = Depends(get_current_user),
    profile: str = Depends(database_profile),
    now: datetime = Depends(current_time),
) -> dict:
    return _payload(
        service.check_in_reservation(user["id"], reservation_id, now=now, profile=profile)
    )


@router.post("/reservations/{reservation_id}/check-out")
def check_out_reservation(
    reservation_id: int,
    user: dict = Depends(get_current_user),
    profile: str = Depends(database_profile),
    now: datetime = Depends(current_time),
) -> dict:
    return _payload(
        service.finish_reservation(user["id"], reservation_id, now=now, profile=profile)
    )
