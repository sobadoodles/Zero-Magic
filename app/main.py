"""Zero Magic API — application entry point.

This module wires up the FastAPI application instance that Uvicorn
serves (`app.main:app`). All HTTP routes for the API live here or are
registered on `app` from sibling modules as the project grows.

See README.md for endpoint documentation and usage, and
architecture.md for the overall design and the planned card endpoints.
"""

from fastapi import FastAPI

# The single shared application object. FastAPI uses this instance to
# build the routing table and auto-generate the OpenAPI schema that
# powers the interactive docs at /docs.
app = FastAPI(title="Zero Magic API")


@app.get("/health")
def health_check():
    """Liveness probe used by operators and deployment tooling.

    Kept intentionally dependency-free: it performs no database or
    network checks, so a 200 here only means the web process is up
    and serving requests. A non-200 (or timeout) means the app is not
    handling traffic.
    """
    # Fixed-shape payload so callers can rely on {"status": "ok"};
    # documented in README.md and asserted in tests/test_health.py.
    return {"status": "ok"}
