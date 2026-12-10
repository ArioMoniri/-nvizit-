"""ASGI entrypoint: ``uvicorn onvizit_api.main:app``."""

from onvizit_api.app import create_app

app = create_app()
