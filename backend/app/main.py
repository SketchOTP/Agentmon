from __future__ import annotations

import gc
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.agent import router as agent_router
from app.api.audit_ledger import router as audit_ledger_router
from app.api.backup import router as backup_router
from app.api.brain_map import router as brain_map_router
from app.api.diagnostics import router as diagnostics_router
from app.api.golden import router as golden_router
from app.api.knowledge_dex import router as knowledge_dex_router
from app.api.moves import router as moves_router
from app.api.origin import router as origin_router
from app.api.permissions import router as permissions_router
from app.api.production_release import router as production_release_router
from app.api.provider_lab import router as provider_lab_router
from app.api.research import router as research_router
from app.api.tasks import router as tasks_router
from app.config import AppConfig, load_app_config
from app.db.kuzudb import bootstrap_kuzu, close_kuzu
from app.db.sqlite import bootstrap_sqlite
from app.schemas.registry import registry_summary
from app.services.golden_eval_service import GoldenEvalService
from app.services.provider_service import HttpPostFn, ProviderService


@asynccontextmanager
async def lifespan(app: FastAPI):
    config: AppConfig = app.state.config
    config.ensure_data_dir()
    avatars_dir = config.data_dir / "avatars"
    avatars_dir.mkdir(parents=True, exist_ok=True)

    sqlite_conn, audit = bootstrap_sqlite(config.sqlite_path)
    kuzu_db, kuzu_conn, kuzu_summary = bootstrap_kuzu(config.kuzu_path)

    app.state.sqlite = sqlite_conn
    app.state.audit = audit
    app.state.kuzu_db = kuzu_db
    app.state.kuzu = kuzu_conn
    app.state.kuzu_summary = kuzu_summary

    audit.log(
        actor="system",
        action="kuzudb_initialized",
        resource=str(config.kuzu_path),
        details=kuzu_summary,
    )

    provider_service = ProviderService(
        sqlite_conn,
        http_post=getattr(app.state, "http_post", None),
    )
    probe_reports = provider_service.run_startup_probes(config)
    audit.log(
        actor="system",
        action="provider_capability_probes",
        resource="provider_lab",
        details={
            "probes_run": len(probe_reports),
            "reports": [r.model_dump() for r in probe_reports],
        },
        outcome="success" if all(r.supports_basic_completion or r.supports_embeddings for r in probe_reports) else "partial",
    )
    app.state.provider_service = provider_service

    golden_eval_service = GoldenEvalService(sqlite_conn, provider_service)
    seeded = golden_eval_service.seed_default_fixtures()
    if seeded:
        audit.log(
            actor="system",
            action="golden_fixtures_seeded",
            resource="golden_eval",
            details={"inserted": seeded},
        )
    app.state.golden_eval_service = golden_eval_service

    yield

    sqlite_conn.close()
    app.state.sqlite = None

    close_kuzu(kuzu_db, kuzu_conn)
    app.state.kuzu = None
    app.state.kuzu_db = None
    kuzu_conn = None
    kuzu_db = None
    gc.collect()


def create_app(
    config: AppConfig | None = None,
    *,
    http_post: HttpPostFn | None = None,
) -> FastAPI:
    settings = config or load_app_config()
    app = FastAPI(title="AgentMon Brain", version="0.1.0", lifespan=lifespan)
    app.state.config = settings
    app.state.http_post = http_post

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            "http://localhost:3018",
            "http://127.0.0.1:3018",
        ],
        allow_origin_regex=r"http://(localhost|127\.0\.0\.1):\d+",
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(provider_lab_router)
    app.include_router(origin_router)
    app.include_router(tasks_router)
    app.include_router(golden_router)
    app.include_router(research_router)
    app.include_router(audit_ledger_router)
    app.include_router(knowledge_dex_router)
    app.include_router(moves_router)
    app.include_router(agent_router)
    app.include_router(production_release_router)
    app.include_router(backup_router)
    app.include_router(permissions_router)
    app.include_router(diagnostics_router)
    app.include_router(brain_map_router)

    avatars_dir = settings.data_dir / "avatars"
    avatars_dir.mkdir(parents=True, exist_ok=True)
    app.mount("/avatars", StaticFiles(directory=str(avatars_dir)), name="avatars")

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "environment": settings.environment}

    @app.get("/api/schemas")
    def schemas() -> dict[str, Any]:
        return registry_summary()

    return app


app = create_app()
