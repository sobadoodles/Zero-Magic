# Zero Magic web app — FastAPI serving the API + the static vanilla-JS frontend.
# SQLite + WAL live on /app/data (a named volume at runtime, so data survives up/down).

FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1

WORKDIR /app

# Dependencies first, for layer caching. fastembed/onnxruntime ship manylinux wheels,
# so no build toolchain is needed in the final image.
COPY requirements.txt ./
RUN pip install -r requirements.txt

# Application code + the dependency-free frontend (served by FastAPI at / and /static).
COPY app ./app
COPY frontend ./frontend

# Run as a non-root user; data dir must be writable by it (bind/named volume mounts here).
RUN useradd --create-home --uid 10001 zm \
    && mkdir -p /app/data \
    && chown -R zm:zm /app
USER zm

EXPOSE 8000

# Exactly ONE worker: the in-process locks and snapshot (app/storage.py) are unsafe with
# more than one — see AGENTS.md. Do not add --workers/--reload here.
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]

# /health is a real endpoint (no auth, no DB writes). Uses stdlib so slim needs no curl.
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health',timeout=4).status==200 else 1)"
