"""FastAPI application entrypoint."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.apple_app_store import router as apple_app_store_router
from app.api.v1.google_play import router as google_play_router
from app.api.v1.reddit import router as reddit_router
from app.api.v1.scheduler import router as scheduler_router
from app.api.v1.search import router as search_router
from app.services.shared.logger import configure_logging
from app.services.shared.scheduler_registry_service import (
    scheduler_shutdown_all,
    scheduler_startup_all,
)

app = FastAPI(title="App Intelligence Scraper API", version="1.0.0")

# Configure CORS for frontend access
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Allow all origins for development
    allow_credentials=True,
    allow_methods=["*"],  # Allow all methods
    allow_headers=["*"],  # Allow all headers
    expose_headers=["*"],  # Expose all headers
)
app.include_router(google_play_router)
app.include_router(apple_app_store_router)
app.include_router(reddit_router)
app.include_router(scheduler_router)
app.include_router(search_router)


@app.on_event("startup")
async def on_startup() -> None:
    """Initialize application logging and background scheduler at startup.

    Configures Loguru logging with appropriate handlers for the environment,
    then starts any enabled periodic scraping schedulers.
    """

    # Configure logging first before anything else
    configure_logging()

    # Start schedulers if enabled
    scheduler_startup_all()


@app.on_event("shutdown")
async def on_shutdown() -> None:
    """Stop background scheduler cleanly when the API process exits.

    Ensures all periodic tasks complete their current execution before
    shutdown.
    """

    scheduler_shutdown_all()
