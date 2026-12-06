from fastapi import FastAPI

from app.preferences import PreferenceStore, router as preferences_router

app = FastAPI(title="Zero Magic API")

# Preferences are durable (card #45): they live in the SQLite database that
# this store points at, not in process memory.
app.state.preferences = PreferenceStore()

app.include_router(preferences_router)


@app.get("/health")
def health_check():
    return {"status": "ok"}