"""FastAPI application entrypoint."""

from fastapi import FastAPI

from app.api.v1.google_play import router as google_play_router

app = FastAPI(title="Google Play Scraper API", version="1.0.0")
app.include_router(google_play_router)
