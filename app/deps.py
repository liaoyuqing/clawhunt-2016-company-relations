"""FastAPI 依赖：主体解析、访问面与内部服务令牌。"""

from __future__ import annotations

import hmac

from fastapi import Depends, Header, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .config import Settings, get_settings
from .enums import Surface
from .security import Principal, TokenError, verify_token

_bearer = HTTPBearer(auto_error=False)

_UNAUTHORIZED_HEADERS = {"WWW-Authenticate": "Bearer"}


def current_principal(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    settings: Settings = Depends(get_settings),
) -> Principal:
    """从 Bearer 令牌解出主体；没有令牌、签名错或过期都是 401。"""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=401,
            detail={"code": "missing_token", "message": "缺少 Bearer 令牌"},
            headers=_UNAUTHORIZED_HEADERS,
        )
    try:
        return verify_token(credentials.credentials, settings.auth_signing_key)
    except TokenError as exc:
        raise HTTPException(
            status_code=401,
            detail={"code": exc.code, "message": "令牌无效"},
            headers=_UNAUTHORIZED_HEADERS,
        ) from exc


def workbench_principal(principal: Principal = Depends(current_principal)) -> Principal:
    """关系接口只对内部工作台开放，会员端访问面直接 403。"""
    if principal.surface is not Surface.WORKBENCH:
        raise HTTPException(status_code=403, detail={"code": "surface_forbidden", "message": "会员端不可访问关系数据"})
    return principal


def internal_service_guard(
    x_internal_token: str | None = Header(default=None, alias="X-Internal-Token"),
    settings: Settings = Depends(get_settings),
) -> None:
    """内部事件入口用服务令牌，常量时间比较。"""
    if not x_internal_token or not hmac.compare_digest(x_internal_token, settings.internal_service_token):
        raise HTTPException(status_code=401, detail={"code": "internal_token_required", "message": "内部服务令牌无效"})
