"""管理端 HTTP 路由：鉴权、同源写防护与请求模型。"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr, field_validator

from app.api.auth import database_profile, require_admin
from app.services import admin as service
from app.services import audit as audit_service
from app.services.admin import AdminForbidden

router = APIRouter(tags=["管理"])

USER_COLLECTION = "/admin/" + "users"
USER_ITEM = USER_COLLECTION + "/{user_id}"


SmallInt = Annotated[StrictInt, Field(ge=-32768, le=32767)]
NonNegativeInt32 = Annotated[StrictInt, Field(ge=0, le=2147483647)]
ReasonText = Annotated[StrictStr, Field(min_length=1, max_length=200)]


def _validate_aware_iso(value):
    if not isinstance(value, str):
        raise ValueError("必须为带偏移量的 ISO 8601 字符串")
    try:
        parsed = datetime.fromisoformat(value.strip())
    except ValueError:
        raise ValueError("必须为带偏移量的 ISO 8601 字符串") from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("必须为带偏移量的 ISO 8601 字符串")
    return value


def clock_provider():
    return lambda: datetime.now(timezone.utc)


def verify_same_origin(request: Request, _user: dict = Depends(require_admin)) -> None:
    origin = request.headers.get("origin")
    if origin is None:
        return
    parsed = urlsplit(origin)
    expected = f"{request.url.scheme}://{request.url.netloc}"
    actual = f"{parsed.scheme}://{parsed.netloc}"
    if not parsed.scheme or not parsed.netloc or actual.lower() != expected.lower():
        raise AdminForbidden("跨站请求被拒绝")


class SeatCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    seat_number: StrictStr = Field(min_length=1, max_length=16)
    position_x: NonNegativeInt32
    position_y: NonNegativeInt32
    rotation: StrictInt = 0
    has_power: StrictBool = False
    is_window: StrictBool = False
    is_quiet: StrictBool = False


class ScheduleEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    weekday: StrictInt = Field(ge=1, le=7)
    open_time: StrictStr
    close_time: StrictStr


class RoomCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: StrictStr = Field(min_length=1, max_length=100)
    building: StrictStr = Field(min_length=1, max_length=100)
    floor: SmallInt
    description: StrictStr | None = None
    reason: ReasonText
    seats: list[SeatCreate] = Field(min_length=1)
    schedules: list[ScheduleEntry] = Field(default_factory=list, max_length=7)


class RoomPatchFields(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: StrictStr | None = None
    building: StrictStr | None = None
    floor: SmallInt | None = None
    description: StrictStr | None = None
    status: Literal["ACTIVE", "DISABLED"] | None = None


class RoomPatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    changes: RoomPatchFields
    expected: RoomPatchFields
    reason: ReasonText


class SeatPatchFields(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["ACTIVE", "MAINTENANCE", "DISABLED"] | None = None
    has_power: StrictBool | None = None
    is_window: StrictBool | None = None
    is_quiet: StrictBool | None = None


class SeatPatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    changes: SeatPatchFields
    expected: SeatPatchFields
    reason: ReasonText


class ScheduleWindow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    open_time: StrictStr
    close_time: StrictStr


class SchedulePutRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected: ScheduleWindow | None
    schedule: ScheduleWindow | None
    reason: ReasonText


class ClosureCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start_time: StrictStr
    end_time: StrictStr
    reason: ReasonText

    @field_validator("start_time", "end_time")
    @classmethod
    def _aware_iso_times(cls, value):
        return _validate_aware_iso(value)


class UserPatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    restricted_until: StrictStr | None
    expected_updated_at: StrictStr
    reason: ReasonText

    @field_validator("restricted_until", "expected_updated_at")
    @classmethod
    def _aware_iso_user_times(cls, value):
        if value is None:
            return None
        return _validate_aware_iso(value)


class ReservationCancelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: ReasonText
    expected_status: Literal["BOOKED"]


@router.get("/admin/rooms")
def admin_list_rooms(
    q: str | None = Query(None, max_length=100),
    status: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    _user: dict = Depends(require_admin),
    profile: str = Depends(database_profile),
) -> dict:
    return service.list_rooms(profile=profile, q=q, status=status, page=page, page_size=page_size)


@router.get("/admin/rooms/{room_id}")
def admin_room_detail(
    room_id: int,
    _user: dict = Depends(require_admin),
    profile: str = Depends(database_profile),
    clock=Depends(clock_provider),
) -> dict:
    return service.get_room(room_id, profile=profile, clock=clock)


@router.post("/admin/rooms", status_code=201, dependencies=[Depends(verify_same_origin)])
def admin_create_room(
    payload: RoomCreateRequest,
    user: dict = Depends(require_admin),
    profile: str = Depends(database_profile),
    clock=Depends(clock_provider),
) -> dict:
    return service.create_room(
        payload.model_dump(), operator_id=user["id"], profile=profile, clock=clock,
    )


@router.patch("/admin/rooms/{room_id}", dependencies=[Depends(verify_same_origin)])
def admin_patch_room(
    room_id: int,
    payload: RoomPatchRequest,
    user: dict = Depends(require_admin),
    profile: str = Depends(database_profile),
    clock=Depends(clock_provider),
) -> dict:
    return service.patch_room(
        room_id,
        payload.changes.model_dump(exclude_unset=True),
        payload.expected.model_dump(exclude_unset=True),
        payload.reason,
        operator_id=user["id"],
        profile=profile,
        clock=clock,
    )


@router.put("/admin/rooms/{room_id}/schedules/{weekday}", dependencies=[Depends(verify_same_origin)])
def admin_put_schedule(
    room_id: int,
    weekday: int,
    payload: SchedulePutRequest,
    user: dict = Depends(require_admin),
    profile: str = Depends(database_profile),
    clock=Depends(clock_provider),
) -> dict:
    expected = payload.expected.model_dump() if payload.expected is not None else None
    schedule = payload.schedule.model_dump() if payload.schedule is not None else None
    return service.put_schedule(
        room_id, weekday, expected, schedule, payload.reason,
        operator_id=user["id"], profile=profile, clock=clock,
    )


@router.get("/admin/rooms/{room_id}/closures")
def admin_list_closures(
    room_id: int,
    from_date: str | None = Query(None, alias="from"),
    to_date: str | None = Query(None, alias="to"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    _user: dict = Depends(require_admin),
    profile: str = Depends(database_profile),
) -> dict:
    return service.list_closures(
        room_id, from_date, to_date, page=page, page_size=page_size, profile=profile,
    )


@router.post("/admin/rooms/{room_id}/closures", status_code=201, dependencies=[Depends(verify_same_origin)])
def admin_create_closure(
    room_id: int,
    payload: ClosureCreateRequest,
    user: dict = Depends(require_admin),
    profile: str = Depends(database_profile),
    clock=Depends(clock_provider),
) -> dict:
    return service.create_closure(
        room_id, payload.start_time, payload.end_time, payload.reason,
        operator_id=user["id"], profile=profile, clock=clock,
    )


@router.patch("/admin/seats/{seat_id}", dependencies=[Depends(verify_same_origin)])
def admin_patch_seat(
    seat_id: int,
    payload: SeatPatchRequest,
    user: dict = Depends(require_admin),
    profile: str = Depends(database_profile),
    clock=Depends(clock_provider),
) -> dict:
    return service.patch_seat(
        seat_id,
        payload.changes.model_dump(exclude_unset=True),
        payload.expected.model_dump(exclude_unset=True),
        payload.reason,
        operator_id=user["id"],
        profile=profile,
        clock=clock,
    )


@router.get(USER_COLLECTION)
def admin_list_users(
    q: str | None = Query(None, max_length=100),
    restricted: bool | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    _user: dict = Depends(require_admin),
    profile: str = Depends(database_profile),
    clock=Depends(clock_provider),
) -> dict:
    return service.list_users(
        profile=profile, q=q, restricted=restricted, page=page, page_size=page_size, clock=clock,
    )


@router.patch(USER_ITEM, dependencies=[Depends(verify_same_origin)])
def admin_patch_user(
    user_id: int,
    payload: UserPatchRequest,
    user: dict = Depends(require_admin),
    profile: str = Depends(database_profile),
    clock=Depends(clock_provider),
) -> dict:
    return service.patch_user(
        user_id,
        payload.restricted_until,
        payload.expected_updated_at,
        payload.reason,
        operator_id=user["id"],
        profile=profile,
        clock=clock,
    )


@router.get("/admin/reservations")
def admin_list_reservations(
    date_value: str | None = Query(None, alias="date"),
    room_id: int | None = Query(None, ge=1),
    seat_id: int | None = Query(None, ge=1),
    status: str | None = None,
    user_id: int | None = Query(None, ge=1),
    q: str | None = Query(None, max_length=100),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    _user: dict = Depends(require_admin),
    profile: str = Depends(database_profile),
) -> dict:
    return service.list_admin_reservations(
        date_raw=date_value, room_id=room_id, seat_id=seat_id, status=status,
        user_id=user_id, q=q, page=page, page_size=page_size, profile=profile,
    )


@router.post("/admin/reservations/{reservation_id}/cancel", dependencies=[Depends(verify_same_origin)])
def admin_cancel_reservation(
    reservation_id: int,
    payload: ReservationCancelRequest,
    user: dict = Depends(require_admin),
    profile: str = Depends(database_profile),
    clock=Depends(clock_provider),
) -> dict:
    return service.cancel_reservation_admin(
        reservation_id, payload.reason, payload.expected_status,
        operator_id=user["id"], profile=profile, clock=clock,
    )


@router.get("/admin/audit-logs")
def admin_list_audit_logs(
    operator_id: int | None = Query(None, ge=1),
    table_name: str | None = None,
    record_id: str | None = None,
    operation: str | None = None,
    from_date: str | None = Query(None, alias="from"),
    to_date: str | None = Query(None, alias="to"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    _user: dict = Depends(require_admin),
    profile: str = Depends(database_profile),
) -> dict:
    return audit_service.list_audit_logs(
        operator_id=operator_id, table_name=table_name, record_id=record_id,
        operation=operation, from_raw=from_date, to_raw=to_date,
        page=page, page_size=page_size, profile=profile,
    )


@router.get("/admin/violations")
def admin_list_violations(
    user_id: int | None = Query(None, ge=1),
    reservation_id: int | None = Query(None, ge=1),
    from_date: str | None = Query(None, alias="from"),
    to_date: str | None = Query(None, alias="to"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    _user: dict = Depends(require_admin),
    profile: str = Depends(database_profile),
) -> dict:
    return service.list_violations(
        user_id=user_id, reservation_id=reservation_id,
        from_raw=from_date, to_raw=to_date, page=page, page_size=page_size,
        profile=profile,
    )
