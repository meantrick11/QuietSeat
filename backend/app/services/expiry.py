"""预约过期结算、违约限制与按需和周期调用。"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import logging
import os

from app import database
from app.repositories import expiry as repository
from app.services import audit as audit_service

logger = logging.getLogger(__name__)
INTERVAL_ENV = "QUIETSEAT_EXPIRY_INTERVAL_SECONDS"


def _current_time(now) -> datetime:
    value = now if now is not None else datetime.now(timezone.utc)
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("过期处理当前时间必须带时区")
    return value


def process_expired_reservations(*, now=None, user_id=None, profile: str = "app") -> dict:
    current = _current_time(now)
    if user_id is not None and (not isinstance(user_id, int) or user_id <= 0):
        raise ValueError("用户范围必须为正整数")
    with database.transaction(profile) as conn:
        audit_service.bind_system(conn, audit_service.REASON_SYSTEM_SETTLEMENT)
        return repository.process_expired(conn, current, user_id)


async def periodic_expiry(
    interval_seconds: float,
    stop_event: asyncio.Event,
    *,
    now_provider=None,
    process=None,
    profile: str = "app",
) -> int:
    if interval_seconds <= 0:
        raise ValueError("周期间隔必须为正数")
    runner = process if process is not None else process_expired_reservations
    runs = 0
    while not stop_event.is_set():
        current = now_provider() if now_provider is not None else datetime.now(timezone.utc)
        try:
            runner(now=current, profile=profile)
        except Exception:
            logger.exception("周期预约过期处理失败，将在下一周期重试")
        runs += 1
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval_seconds)
        except asyncio.TimeoutError:
            continue
    return runs


def configured_interval(environ=None) -> int | None:
    source = os.environ if environ is None else environ
    raw = source.get(INTERVAL_ENV)
    if raw is None:
        return None
    text = raw.strip()
    if not text.isdigit():
        return None
    value = int(text)
    if value <= 0:
        return None
    return value
