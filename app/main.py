"""应用装配。"""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from . import __version__
from .routers import internal, member, relations


def create_app() -> FastAPI:
    app = FastAPI(
        title="会员空间平台 · 企业关系表与标注接口",
        version=__version__,
        description="company_relation 无序对 / 可见性分档 / 成交事件幂等 / 增删审计",
    )
    app.include_router(relations.router)
    app.include_router(internal.router)
    app.include_router(member.router)

    @app.get("/healthz", tags=["ops"])
    def healthz() -> dict:
        return {"status": "ok", "version": __version__}

    @app.middleware("http")
    async def member_surface_guard(request: Request, call_next):
        """纵深防御：会员端前缀下任何带 relation 的路径一律 404。"""
        path = request.url.path.lower()
        if path.startswith("/api/member") and "relation" in path:
            return JSONResponse(status_code=404, content={"detail": {"code": "not_found"}})
        return await call_next(request)

    return app


app = create_app()
