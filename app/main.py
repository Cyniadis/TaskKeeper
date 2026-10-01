"""Point d'entrée FastAPI : uvicorn app.main:app"""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from .web.routes import router

BASE_DIR = Path(__file__).parent

app = FastAPI(title="TaskKeeper")
app.mount("/static", StaticFiles(directory=BASE_DIR / "web" / "static"), name="static")
app.include_router(router)
