"""Uvicorn factory for the algorithm-backed integration deployment."""

import logging
import os
from pathlib import Path

from fastapi import FastAPI

from backend.app import create_app
from backend.c_hazard import CProvider
from backend.campus import DEFAULT_DATA
from backend.networkx_dispatch import NetworkXDispatchProvider


def create_configured_app() -> FastAPI:
    data_directory = Path(os.environ.get("CITYRESCUE_DATA_DIR") or DEFAULT_DATA).resolve()
    simulation_provider = CProvider(data_directory)
    dispatch_provider = NetworkXDispatchProvider()
    logging.getLogger("uvicorn.error").info(
        "CITYRESCUE providers: simulation=%s, dispatch=%s",
        type(simulation_provider).__name__, dispatch_provider.name,
    )
    return create_app(
        data_directory=data_directory,
        simulation_provider=simulation_provider,
        dispatch_provider=dispatch_provider,
    )
