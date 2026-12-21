"""Serve the HTTP API: ``uv run pipelines api`` or ``python -m just_dna_lite.api``."""

from __future__ import annotations

import os
from typing import Annotated, Optional

import typer
import uvicorn

from just_dna_lite.api.app import create_app

DEFAULT_API_PORT = 3007
API_PORT_ENV = "JUST_DNA_API_PORT"
API_HOST_ENV = "JUST_DNA_API_HOST"

cli = typer.Typer(add_completion=False, help="Serve the just-dna-lite HTTP API.")


def resolve_api_port(port: Optional[int]) -> int:
    """The port given, else ``$JUST_DNA_API_PORT``, else 3007."""
    return port or int(os.getenv(API_PORT_ENV, str(DEFAULT_API_PORT)))


@cli.command()
def serve(
    host: Annotated[Optional[str], typer.Option(help=f"Bind address (default ${API_HOST_ENV} or 127.0.0.1)")] = None,
    port: Annotated[Optional[int], typer.Option(help=f"Port (default ${API_PORT_ENV} or {DEFAULT_API_PORT})")] = None,
) -> None:
    """Serve the HTTP API at http://HOST:PORT/api (schema at /openapi.json, pages at /docs)."""
    uvicorn.run(create_app(), host=host or os.getenv(API_HOST_ENV, "127.0.0.1"), port=resolve_api_port(port))


def main() -> None:
    cli()
