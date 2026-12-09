import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api import (
    agents,
    alerts,
    automation,
    news,
    portfolio,
    reports,
    research,
    sectors,
    stocks,
    system,
)
from app import platform_auth
from app.config import get_settings

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

app = FastAPI(title="AI Stock Intelligence", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
# WorkflowHub platform sign-in: a no-op unless AUTH_MODE=platform (see app/platform_auth.py).
app.middleware("http")(platform_auth.auth_middleware)
app.include_router(platform_auth.router, prefix="/api")

for module in (system, stocks, sectors, research, reports, portfolio, news, alerts, agents, automation):
    app.include_router(module.router, prefix="/api")

# Generated charts and documents (PDF/PPTX/XLSX).
app.mount("/api/files", StaticFiles(directory=get_settings().data_path), name="files")
