from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware

from app.api.dependencies import get_current_user
from app.api.routes.retrieval import router as retrieval_router
from app.api.routes.graph import router as graph_router
from app.api.routes.health import router as health_router
from app.api.routes.auth import router as auth_router
from app.api.routes.organizations import router as organizations_router
from app.api.routes.workspaces import router as workspaces_router
from app.api.routes.documents import router as documents_router
from app.api.routes.conversations import router as conversations_router
from app.api.routes.workflows import router as workflows_router
from app.core.database import close_database, init_database
from app.core.middleware import ObservabilityMiddleware, ResearchBodyLimit
from app.core.config import get_settings
from app.research.checkpoints import initialize_research_checkpoints
from app.research.memory import initialize_semantic_memory
from app.api.routes.platform import router as platform_router


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    await init_database()
    try:
        if get_settings().research_cloud_enabled:
            await initialize_research_checkpoints(get_settings())
        if get_settings().research_semantic_memory_enabled:
            await initialize_semantic_memory(get_settings())
        yield
    finally:
        await close_database()


app = FastAPI(
    title="DocuMind AI",
    version="0.1.0",
    lifespan=lifespan,
)

@app.exception_handler(RequestValidationError)
async def handle_validation_error(request: Request, exc: RequestValidationError):
    if request.url.path.startswith("/auth/"):
        return JSONResponse(status_code=422, content={"detail": "Invalid authentication input"})
    return JSONResponse(status_code=422, content={"detail": [
        {key: error[key] for key in ("loc", "type", "msg")} for error in exc.errors()
    ]})


settings = get_settings()
app.add_middleware(ObservabilityMiddleware)
app.add_middleware(ResearchBodyLimit, upload_limit=settings.max_upload_bytes + 64 * 1024)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in settings.cors_origins.split(",")],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
    expose_headers=["X-Request-ID"],
)

app.include_router(health_router)
app.include_router(auth_router)
protected_router = APIRouter(dependencies=[Depends(get_current_user)])
protected_router.include_router(organizations_router)
protected_router.include_router(workspaces_router)
protected_router.include_router(documents_router)
protected_router.include_router(retrieval_router)
protected_router.include_router(graph_router)
protected_router.include_router(conversations_router)
protected_router.include_router(workflows_router)
protected_router.include_router(platform_router)
app.include_router(protected_router)
