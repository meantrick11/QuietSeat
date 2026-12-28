"""认证路由与身份依赖。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from app.services import auth as service

router = APIRouter(tags=["认证"])


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=1, max_length=32)
    pw: str = Field(alias="password", min_length=1, max_length=256)


def database_profile(request: Request) -> str:
    return getattr(request.app.state, "db_profile", "app")


def _cookie_secure(request: Request) -> bool:
    return request.url.scheme == "https"


def get_current_user(request: Request, profile: str = Depends(database_profile)) -> dict:
    return service.resolve_current_user(request.cookies.get(service.COOKIE_NAME), profile=profile)


def require_admin(user: dict = Depends(get_current_user)) -> dict:
    if user["role"] != "ADMIN":
        raise service.Forbidden()
    return user


@router.post("/auth/login")
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    profile: str = Depends(database_profile),
) -> dict:
    user, token = service.login(payload.username, payload.pw, profile=profile)
    response.set_cookie(
        key=service.COOKIE_NAME,
        value=token,
        max_age=service.SESSION_TTL_SECONDS,
        httponly=True,
        samesite="lax",
        secure=_cookie_secure(request),
        path="/",
    )
    return user


@router.get("/auth/me")
def me(user: dict = Depends(get_current_user)) -> dict:
    return user


@router.post("/auth/logout")
def logout(
    request: Request,
    response: Response,
    profile: str = Depends(database_profile),
) -> dict:
    service.logout(request.cookies.get(service.COOKIE_NAME), profile=profile)
    response.delete_cookie(
        key=service.COOKIE_NAME,
        path="/",
        httponly=True,
        samesite="lax",
        secure=_cookie_secure(request),
    )
    return {"status": "ok"}
