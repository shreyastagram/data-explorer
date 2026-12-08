"""FastAPI entrypoint: `uvicorn app.main:app`. Wiring only: logging, CORS, error handling, routers."""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .api import router
from .core.config import settings
from .core.logging import setup_logging

setup_logging()
log = logging.getLogger("app")


@asynccontextmanager
async def lifespan(_: FastAPI):
    log.info("starting env=%s llm=%s model=%s", settings.app_env, settings.llm_provider, settings.llm_model_name)
    if problems := settings.startup_problems():
        if settings.app_env == "production":
            raise RuntimeError("refusing to start in production: " + "; ".join(problems))
        for p in problems:
            log.warning("config: %s", p)
    yield
    log.info("shutting down")


app = FastAPI(title="Data Explorer API", lifespan=lifespan,
              docs_url=None if settings.app_env == "production" else "/docs", redoc_url=None)
if origins := [o.strip() for o in settings.cors_origins.split(",") if o.strip()]:
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["GET", "POST"],
                       allow_headers=["Content-Type"])


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    """Unexpected errors: log the trace, return a JSON body without internals."""
    log.exception("unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse({"code": "internal_error", "message": "Something went wrong on the server."}, status_code=500)


app.include_router(router)
