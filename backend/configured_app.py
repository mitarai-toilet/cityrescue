"""Uvicorn factory for the algorithm-backed integration deployment."""

import logging
import os
from pathlib import Path

from fastapi import FastAPI

from backend.app import create_app
from backend.campus import DEFAULT_DATA
from backend.networkx_dispatch import NetworkXDispatchProvider


def create_configured_app() -> FastAPI:
    data_directory = Path(os.environ.get("CITYRESCUE_DATA_DIR") or DEFAULT_DATA).resolve()
    dispatch_provider = NetworkXDispatchProvider()
    logging.getLogger("uvicorn.error").info(
        "CITYRESCUE providers: simulation=fixture_replay, dispatch=%s", dispatch_provider.name
    )
    return create_app(data_directory=data_directory, dispatch_provider=dispatch_provider)
