"""
Content Moderation Agent - FastAPI app entry point.
"""
import logging

from fastapi import FastAPI

from api.routes import router
from config import settings
from db.connection import init_db

logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("moderation_agent.main")

app = FastAPI(
    title="Content Moderation Agent",
    description=(
        "6-agent AI system: orchestrator -> content ingestion -> "
        "classification (Claude vision+text) -> policy & escalation -> "
        "action formatter -> enforcement & notification"
    ),
    version="1.0.0",
)

app.include_router(router)


@app.on_event("startup")
async def on_startup():
    logger.info("Starting up. Config: %s", settings.safe_dict())
    init_db()
    logger.info("DB initialized.")


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/")
async def root():
    return {
        "service": "Content Moderation Agent",
        "docs": "/docs",
        "health": "/health",
    }
