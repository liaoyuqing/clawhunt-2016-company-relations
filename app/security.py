"""签名令牌与调用主体。

不使用明文角色头（X-Role 一类）传递身份：主体一律由签名令牌解出，
签名密钥只从环境变量 APP_AUTH_SIGNING_KEY 读取。生产环境把 verify_token
换成 S2-IAM 签发的 JWT 校验即可，Principal 字段保持不变。
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
import uuid
from dataclasses import dataclass

from .enums import Role, Surface


class TokenError(Exception):
    """令牌无效：签名错、结构错或已过期。"""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _b64encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64decode(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


@dataclass(frozen=True)
class Principal:
    """一次调用的身份上下文：谁、什么角色、哪个组织与站点、能管哪些企业。"""

    user_id: uuid.UUID
    role: Role
    org_id: uuid.UUID
    site_id: uuid.UUID | None
    surface: Surface
    company_scope: tuple[uuid.UUID, ...] = ()
    display_name: str = ""

    def claims(self) -> dict:
        return {
            "sub": str(self.user_id),
            "role": self.role.value,
            "org": str(self.org_id),
            "site": str(self.site_id) if self.site_id else None,
            "surface": self.surface.value,
            "scope": [str(item) for item in self.company_scope],
            "name": self.display_name,
        }

    @classmethod
    def from_claims(cls, claims: dict) -> "Principal":
        try:
            return cls(
                user_id=uuid.UUID(str(claims["sub"])),
                role=Role(str(claims["role"])),
                org_id=uuid.UUID(str(claims["org"])),
                site_id=uuid.UUID(str(claims["site"])) if claims.get("site") else None,
                surface=Surface(str(claims["surface"])),
                company_scope=tuple(uuid.UUID(str(item)) for item in claims.get("scope") or ()),
                display_name=str(claims.get("name") or ""),
            )
        except (KeyError, ValueError) as exc:
            raise TokenError("malformed_claims") from exc


def _signature(body: str, key: str) -> str:
    return hmac.new(key.encode("utf-8"), body.encode("utf-8"), hashlib.sha256).hexdigest()


def mint_token(
    principal: Principal,
    key: str,
    ttl_seconds: int = 3600,
    now: float | None = None,
) -> str:
    """签发令牌（单测与本地联调用；平台上由 S2-IAM 签发同构令牌）。"""
    issued = time.time() if now is None else now
    claims = dict(principal.claims())
    claims["iat"] = int(issued)
    claims["exp"] = int(issued) + int(ttl_seconds)
    body = _b64encode(json.dumps(claims, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    return f"{body}.{_signature(body, key)}"


def verify_token(token: str, key: str, now: float | None = None) -> Principal:
    """校验签名与有效期，返回 Principal；任何一步不过都抛 TokenError。"""
    if token.count(".") != 1:
        raise TokenError("malformed_token")
    body, signature = token.split(".")
    if not hmac.compare_digest(_signature(body, key), signature):
        raise TokenError("bad_signature")
    try:
        claims = json.loads(_b64decode(body))
    except (ValueError, json.JSONDecodeError) as exc:
        raise TokenError("malformed_token") from exc
    moment = time.time() if now is None else now
    try:
        expires = int(claims["exp"])
    except (KeyError, TypeError, ValueError) as exc:
        raise TokenError("malformed_claims") from exc
    if moment >= expires:
        raise TokenError("token_expired")
    return Principal.from_claims(claims)
