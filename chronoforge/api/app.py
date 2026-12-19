from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from ..runs import TaskDispatcher
from ..storage.db import Store
from . import accounts, auth, lab, papers, projects, runs, tasks


def create_app(db=None):
    @asynccontextmanager
    async def lifespan(app):
        store = db or Store()
        app.state.db = store
        app.state.dispatcher = TaskDispatcher(store)
        try:
            yield
        finally:
            app.state.dispatcher.pool.shutdown()
            store.engine.dispose()

    app = FastAPI(title="ChronoForge", lifespan=lifespan)

    @app.middleware("http")
    async def protect(request: Request, call_next):
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            origin = request.headers.get("origin")
            if (
                origin and origin != str(request.base_url).rstrip("/")
            ) or request.headers.get("x-forge") != "1":
                return JSONResponse({"detail": "需要同源请求"}, 403)
            length = request.headers.get("content-length", "0")
            if not length.isdigit() or len(length) > 16:
                return JSONResponse({"detail": "无效的请求长度"}, 400)
            if int(length) > 21 * 1024**2:
                return JSONResponse({"detail": "上传文件过大"}, 413)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return JSONResponse({"detail": "请检查参数、账号和密码长度"}, 422)

    for router in [
        accounts.api,
        auth.api,
        projects.api,
        papers.api,
        runs.api,
        tasks.api,
        lab.api,
    ]:
        app.include_router(router, prefix="/api/v1")
    dist = Path(__file__).resolve().parents[2] / "frontend/dist"
    if dist.is_dir():
        app.mount("/", StaticFiles(directory=dist, html=True))
    return app


app = create_app()
