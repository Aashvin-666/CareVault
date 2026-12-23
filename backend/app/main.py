from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse

import app.models
from app.api.v1.checkpoint2 import router as cp2_router
from app.api.v1.clinical import router as clin_router
from app.api.v1.datasets import router as ds_router
from app.api.v1.documents import router as docs_router
from app.api.v1.passkeys import router as passkeys_router
from app.api.v1.plan import router as plan_router
from app.api.v1.profile_keys import router as profile_keys_router
from app.api.v1.routes import router
from app.api.v1.security import router as sec_router
from app.api.v1.stage6 import router as s6_router
from app.api.v1.stepup import router as stepup_router
from app.core import network
from app.core.config import ROOT, settings
from app.core.hostguard import request_allowed
from app.database.session import Base, engine
from app.services.pairing.rules import check_access


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Alembic is the source of truth; create_all is a first-run safety net.
    Base.metadata.create_all(engine)
    from app.database.session import SessionLocal
    from app.models import SystemSetting
    with SessionLocal() as db:
        st = db.get(SystemSetting, "lan_mode")
        network.set_lan(bool(st and st.value == "true") and network.tls_ready())
    if settings.worker_enabled:
        from app.workers import queue
        queue.start()
    yield
    if settings.worker_enabled:
        queue.stop()

def create_app() -> FastAPI:
    a = FastAPI(title="CareVault", version="1.0.0", docs_url="/api/docs", lifespan=lifespan)
    a.include_router(router)
    a.include_router(docs_router)
    a.include_router(ds_router)
    a.include_router(clin_router)
    a.include_router(cp2_router)
    a.include_router(plan_router)
    a.include_router(profile_keys_router)
    a.include_router(passkeys_router)
    a.include_router(s6_router)
    a.include_router(sec_router)
    a.include_router(stepup_router)

    @a.middleware("http")
    async def security_headers(request, call_next):
        r = await call_next(request)
        r.headers.setdefault("X-Content-Type-Options", "nosniff")
        r.headers.setdefault("X-Frame-Options", "DENY")
        r.headers.setdefault("Referrer-Policy", "no-referrer")
        r.headers.setdefault("Content-Security-Policy", "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'")
        if request.url.path.startswith("/api/"):
            r.headers.setdefault("Cache-Control", "no-store")
        if request.url.path == "/api/v1/auth/logout" and request.method == "POST" and r.status_code == 200:
            r.headers["Clear-Site-Data"] = '"cache", "cookies"'
        return r

    @a.middleware("http")
    async def host_origin_guard(request, call_next):
        ok, why = request_allowed(request.headers.get("host"), request.headers.get("origin"),
                                  request.headers.get("sec-fetch-site"), request.method, network.lan_enabled())
        if not ok:
            return JSONResponse({"detail": why}, status_code=403)
        return await call_next(request)

    @a.middleware("http")
    async def network_gate(request, call_next):
        ip = request.client.host if request.client else None
        if ip not in network.test_hosts:
            ok, why = check_access(ip, request.url.scheme, network.lan_enabled())
            if not ok:
                return JSONResponse({"detail": why}, status_code=403)
        return await call_next(request)

    dist = ROOT / "frontend" / "dist"
    if dist.is_dir():
        @a.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            if path.startswith("api/"):
                return JSONResponse({"detail": "Not found"}, status_code=404)
            f = (dist / path).resolve()
            return FileResponse(f if f.is_file() and dist.resolve() in f.parents else dist / "index.html")
    return a

app = create_app()
