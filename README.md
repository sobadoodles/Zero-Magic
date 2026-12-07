# Zero Magic API

A FastAPI backend for managing work cards, comments, and assignment
through a controlled development workflow. Design decisions and the
roadmap live in [architecture.md](architecture.md); this README covers
how to run the service and the API routes it exposes.

## Project layout

```
app/main.py        FastAPI app and HTTP routes
tests/             pytest suite (TestClient-based API tests)
architecture.md    Design: data model, stages, planned endpoints
```

## Quickstart

Requirements: Python 3.13+ with `fastapi`, `uvicorn` (and `pytest` +
`httpx` for tests) installed.

Run the server locally:

```bash
uvicorn app.main:app --reload
```

The app listens on <http://127.0.0.1:8000>. FastAPI's interactive
docs — a usable client for trying every route without leaving the
browser — are at <http://127.0.0.1:8000/docs>, and the raw OpenAPI
schema at `/openapi.json`.

> Note: storage is currently in memory, so run a single process and
> expect data to be lost on restart (see architecture.md).

## API endpoints

All responses are JSON. The only implemented route is the health
check; the card routes below are **planned** and not yet served —
they document the agreed contract from architecture.md so clients can
be written against it.

### Implemented

#### `GET /health`

Liveness probe. No parameters, no dependencies — a 200 means the web
process is up and serving requests.

Example request:

```bash
curl http://127.0.0.1:8000/health
```

Example response — `200 OK`:

```json
{ "status": "ok" }
```

### Planned — cards (not yet implemented)

General rule: `PATCH /api/v1/cards/{id}` cannot change `stage`; stage
moves go through the dedicated endpoint so transitions stay validated.

#### `POST /api/v1/cards` — create a card → `201`

Example request payload:

```json
{
  "title": "Add card creation endpoint",
  "goal": "Implement POST /api/v1/cards",
  "acceptance_criteria": ["Returns 201 with the created card"],
  "out_of_scope": "Persistence"
}
```

`title` and `goal` are required non-empty text; `acceptance_criteria`,
`out_of_scope`, and `assignee` are optional. Example response —
`201 Created` (the server assigns `id` and defaults `stage` to
`Spec`):

```json
{
  "id": 1,
  "title": "Add card creation endpoint",
  "goal": "Implement POST /api/v1/cards",
  "acceptance_criteria": ["Returns 201 with the created card"],
  "out_of_scope": "Persistence",
  "stage": "Spec",
  "assignee": null
}
```

#### `GET /api/v1/cards` — list cards → `200`

Returns an array of card objects in the shape above.

#### `GET /api/v1/cards/{card_id}` — read one card → `200`, `404`

#### `PATCH /api/v1/cards/{card_id}` — update fields (not stage) → `200`

Send only the fields to change, e.g.

```json
{ "title": "Revised title", "assignee": { "kind": "agent", "identifier": "card-bot" } }
```

`assignee.kind` must be `"human"` or `"agent"`.

#### `PATCH /api/v1/cards/{card_id}/stage` — move stage → `200`, `409`

Example request payload:

```json
{ "stage": "Ready" }
```

Allowed transitions (all others return `409 Conflict`; `Done` is
terminal):

```
Spec → Ready → Building → Checks ⇄ Validation → Done
                         Checks → Building (checks failed)
                         Validation → Building (sent back)
```

#### `DELETE /api/v1/cards/{card_id}` — delete → `204` (no body)

Deleting a card also deletes its comments.

### Planned — comments (not yet implemented)

#### `POST /api/v1/cards/{card_id}/comments` → `201`, `404`

Example request payload:

```json
{ "author": "card-bot", "text": "Checks passed locally." }
```

Example response — `201 Created`:

```json
{ "id": 1, "card_id": 1, "author": "card-bot", "text": "Checks passed locally." }
```

#### `GET /api/v1/cards/{card_id}/comments` → `200`, `404`

## Response status codes

| Code | Meaning                                        |
| ---- | ---------------------------------------------- |
| 200  | Successful read, update, or health check       |
| 201  | Card or comment created (planned)              |
| 204  | Card deleted, no body (planned)                |
| 404  | Card does not exist (planned)                  |
| 409  | Stage transition not allowed (planned)         |
| 422  | Request data invalid (FastAPI validation)      |

## Running tests

```bash
python -m pytest
```

`tests/test_health.py` asserts the documented `GET /health` contract,
so the example payloads above stay honest as the code evolves.
