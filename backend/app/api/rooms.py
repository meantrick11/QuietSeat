"""房间只读接口。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from app.api.auth import database_profile, get_current_user
from app.services import rooms as service

router = APIRouter(tags=["房间"], dependencies=[Depends(get_current_user)])


@router.get("/rooms")
def list_rooms(
    start_time: str | None = None,
    end_time: str | None = None,
    has_power: bool | None = None,
    is_window: bool | None = None,
    is_quiet: bool | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    profile: str = Depends(database_profile),
) -> dict:
    return service.list_rooms(
        profile=profile, start_time=start_time, end_time=end_time,
        has_power=has_power, is_window=is_window, is_quiet=is_quiet,
        page=page, page_size=page_size,
    )


@router.get("/rooms/{room_id}")
def room_detail(
    room_id: int,
    start_time: str | None = None,
    end_time: str | None = None,
    profile: str = Depends(database_profile),
) -> dict:
    return service.get_room(
        profile=profile, room_id=room_id, start_time=start_time, end_time=end_time,
    )


@router.get("/rooms/{room_id}/schedule")
def room_schedule(room_id: int, profile: str = Depends(database_profile)) -> dict:
    return service.get_room_schedule(profile=profile, room_id=room_id)


@router.get("/rooms/{room_id}/seats")
def room_seats(
    room_id: int,
    start_time: str | None = None,
    end_time: str | None = None,
    has_power: bool | None = None,
    is_window: bool | None = None,
    is_quiet: bool | None = None,
    profile: str = Depends(database_profile),
) -> dict:
    return service.get_room_seats(
        profile=profile, room_id=room_id, start_time=start_time, end_time=end_time,
        has_power=has_power, is_window=is_window, is_quiet=is_quiet,
    )


@router.get("/rooms/{room_id}/availability")
def room_availability(
    room_id: int,
    start_time: str | None = None,
    end_time: str | None = None,
    has_power: bool | None = None,
    is_window: bool | None = None,
    is_quiet: bool | None = None,
    profile: str = Depends(database_profile),
) -> dict:
    return service.get_room_availability(
        profile=profile, room_id=room_id, start_time=start_time, end_time=end_time,
        has_power=has_power, is_window=is_window, is_quiet=is_quiet,
    )
