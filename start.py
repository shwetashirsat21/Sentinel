#!/usr/bin/env python3
"""Sentinel startup: migrations, workers, API server."""

from __future__ import annotations

import asyncio
import logging
import subprocess
import sys

import uvicorn

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("sentinel.start")


def run_migrations() -> None:
    logger.info("Running alembic upgrade head...")
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(__import__("pathlib").Path(__file__).resolve().parent),
    )
    if result.returncode != 0:
        logger.warning("Alembic migration failed (DB may be unavailable): exit %s", result.returncode)


async def start_workers() -> None:
    from sentinel.workers.pipeline_worker import run_workers

    logger.info("Starting pipeline workers...")
    await run_workers()


def main() -> None:
    run_migrations()

    async def _run() -> None:
        worker_task = asyncio.create_task(start_workers())
        config = uvicorn.Config(
            "sentinel.main:app",
            host="0.0.0.0",
            port=8000,
            reload=False,
        )
        server = uvicorn.Server(config)
        api_task = asyncio.create_task(server.serve())
        await asyncio.gather(worker_task, api_task)

    try:
        asyncio.run(_run())
    except KeyboardInterrupt:
        logger.info("Stopped.")


if __name__ == "__main__":
    main()
