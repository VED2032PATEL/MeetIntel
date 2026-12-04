from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from filelock import FileLock
from starlette.middleware.trustedhost import TrustedHostMiddleware

from sqlalchemy import update
from app.models import Capture
from app.api.live import router as live_router
from app.api.management import router as management_router
from app.services.transcription.diarization import execute as diarize
from app.api.documents import router as document_router, extract_job
from app.api.intelligence import router as study_router
from app.services.ai.study import generate
from app.api.retrieval import router as retrieval_router, schedule
from app.services.retrieval.index import index_job
from app.api.product import restore, router as product_router
from app.api.decks import router as decks_router
from app.api.tasks import router as tasks_router
from app.api.routes import router
from app.api.recordings import router as media_router
from app.services.transcription.jobs import execute
from app.services.transcription.media import recover_files
from app.core.config import Settings
from app.core.database import connect, migrate
from app.core.resources import ResourceManager
from app.services.ai.policy import ProviderPolicy
from app.services.ai.providers import Providers
from app.workers.runner import Worker


def create_app(settings=None):
    @asynccontextmanager
    async def lifespan(app):
        s = settings or Settings()
        engine = connect(s)
        try:
            with FileLock(engine.url.database + ".migration.lock", timeout=30):
                migrate(engine)
            restore(engine, s)
            resources = ResourceManager(s.data_dir)
            worker = Worker(engine, engine.url.database, resources)
            app.state.settings = s
            app.state.engine = engine
            app.state.worker = worker
            app.state.policy = ProviderPolicy(s, engine)
            app.state.providers = Providers(app.state.policy, resources)
            worker.transcribe = lambda job: execute(worker, job, app.state.providers)
            worker.recover_files = lambda: recover_files(engine, s.data_dir)
            worker.diarize = lambda job: diarize(worker, job, s)
            worker.job_handlers = {
                "extract": lambda job: extract_job(app.state, job),
                "generate": lambda job: generate(app.state, job),
                "reindex": lambda job: index_job(app.state, job),
            }
            worker.maintenance = lambda: schedule(app.state)
            worker.start()
            with engine.begin() as conn:
                conn.execute(update(Capture).where(Capture.status.in_(("connected", "ready"))).values(status="interrupted"))
            try:
                yield
            finally:
                worker.stop()
        finally:
            engine.dispose()

    app = FastAPI(title="MeetIntel", version="0.1.0", lifespan=lifespan,
                  docs_url=None, redoc_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])

    @app.middleware("http")
    async def protect_writes(request: Request, call_next):
        # Browsers preflight custom headers cross-origin. This application serves no CORS grants.
        if request.method in {"POST", "PUT", "PATCH", "DELETE"} and request.headers.get("X-MeetIntel") != "workspace":
            return JSONResponse({"detail": "Workspace request header required."}, status_code=403)
        return await call_next(request)

    app.include_router(router)
    app.include_router(product_router)
    app.include_router(decks_router)
    app.include_router(tasks_router)
    app.include_router(media_router)
    app.include_router(retrieval_router)
    app.include_router(document_router)
    app.include_router(study_router)
    app.include_router(management_router)
    app.include_router(live_router)
    return app


app = create_app()
