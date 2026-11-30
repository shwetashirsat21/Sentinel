"""Uvicorn entry shim: `uvicorn main:app --reload` from project root."""

from sentinel.main import app

__all__ = ["app"]
