"""FastAPI application entrypoint."""

from fastapi import FastAPI

from app.api.v1.google_play import router as google_play_router
from app.services.google_play_service import scheduler_shutdown, scheduler_startup

app = FastAPI(title="Google Play Scraper API", version="1.0.0")
app.include_router(google_play_router)


@app.on_event("startup")
async def on_startup() -> None:
    """Initialize optional background scheduler at application startup."""

    scheduler_startup()


@app.on_event("shutdown")
async def on_shutdown() -> None:
    """Stop background scheduler cleanly when the API process exits."""

    scheduler_shutdown()
