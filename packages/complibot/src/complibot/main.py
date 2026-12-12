from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from complibot.config import get_settings
from complibot.db.base import Base
from complibot.db.session import engine
from complibot.exceptions import AppError
from complibot.routers import auth, documents, projects, reports, reviews, scans
from complibot.ws.review_socket import router as ws_router


@asynccontextmanager
async def lifespan(_app: FastAPI):
    from pathlib import Path

    settings = get_settings()
    url = settings.database_url
    if url.startswith("sqlite"):
        Path(".data").mkdir(exist_ok=True)
    # Local/sqlite keeps create_all for fast tests. Demo and deploy use Alembic
    # (`make migrate` / scripts/deploy-ec2.sh). schema_auto_create defaults true only locally.
    if settings.schema_auto_create and (
        settings.app_env == "local" or url.startswith("sqlite")
    ):
        from complibot.db.schema_patches import apply_schema_patches

        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            await conn.run_sync(apply_schema_patches)
    yield
    await engine.dispose()


app = FastAPI(title="Compliance Review Copilot", version="0.1.0", lifespan=lifespan)
settings = get_settings()
origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
# Quick tunnels rotate hostnames; allow them in local/demo without editing CORS each time.
origin_regex = (
    r"https://.*\.trycloudflare\.com"
    if settings.app_env in ("local", "demo")
    else None
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_origin_regex=origin_regex,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(AppError)
async def app_error_handler(_request: Request, exc: AppError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status,
        content={
            "type": f"https://complibot.dev/errors/{exc.code}",
            "title": exc.code,
            "detail": exc.message,
        },
    )


app.include_router(auth.router)
app.include_router(documents.router)
app.include_router(projects.router)
app.include_router(reports.router)
app.include_router(reviews.router)
app.include_router(scans.router)
app.include_router(ws_router)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
