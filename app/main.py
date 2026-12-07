from typing import Any

from fastapi import FastAPI, HTTPException, Response
from pydantic import BaseModel

from .db import MISSING, PreferenceStore, resolve_db_path

MAX_KEY_LENGTH = 128


class PreferenceUpdate(BaseModel):
    # `...` keeps the field required even though it accepts any JSON value,
    # so a body without "value" (including {"value": null}) is handled
    # correctly: missing -> 422, explicit null -> stored as null.
    value: Any = ...


def _validate_key(key: str) -> None:
    if not key or len(key) > MAX_KEY_LENGTH:
        raise HTTPException(
            status_code=422,
            detail=f"Preference key must be 1-{MAX_KEY_LENGTH} characters",
        )


def create_app(db_path: str | None = None) -> FastAPI:
    """Build the API backed by a SQLite preference store.

    Pass ``db_path`` (or set the ``PREFS_DB_PATH`` env var) to control
    where preferences are stored. Data written through this store lives
    in the database file, so it survives server restarts.
    """
    app = FastAPI(title="Zero Magic API")
    store = PreferenceStore(resolve_db_path(db_path))

    @app.get("/health")
    def health_check():
        return {"status": "ok"}

    @app.get("/api/v1/preferences")
    def list_preferences() -> dict[str, Any]:
        return store.get_all()

    @app.get("/api/v1/preferences/{key}")
    def get_preference(key: str):
        _validate_key(key)
        value = store.get(key)
        if value is MISSING:
            raise HTTPException(
                status_code=404, detail=f"Preference '{key}' not found"
            )
        return {"key": key, "value": value}

    @app.put("/api/v1/preferences/{key}")
    def put_preference(key: str, update: PreferenceUpdate):
        _validate_key(key)
        store.set(key, update.value)
        return {"key": key, "value": update.value}

    @app.delete("/api/v1/preferences/{key}", status_code=204)
    def delete_preference(key: str):
        _validate_key(key)
        if not store.delete(key):
            raise HTTPException(
                status_code=404, detail=f"Preference '{key}' not found"
            )
        return Response(status_code=204)

    return app


app = create_app()
