from fastapi.testclient import TestClient
from app import storage
from app.main import app
import pytest

client = TestClient(app)

@pytest.fixture(autouse=True)
def signed_in_workspace():
    # tests/conftest.py selects a temporary database before app imports.
    with storage.lock, storage.connection() as db:
        for table in (
            "card_events", "alerts", "comment_reads",
            "board_members", "team_boards", "audit_log",
            "api_tokens", "sessions", "invitations", "users", "login_attempts",
            "prd_generation_requests", "prd_revisions", "prds", "model_calls",
            "proposals", "comments", "cards", "people", "projects",
            "counters",
        ):
            db.execute(f"DELETE FROM {table}")

        for records in (
            storage.cards, storage.people, storage.comments,
            storage.proposals, storage.prds, storage.projects,
        ):
            records.clear()

        storage.card_ids = storage.Counter(1)
        storage.person_ids = storage.Counter(1)
        storage.comment_ids = storage.Counter(1)

    client.cookies.clear()
    setup = client.post(
        "/api/v1/auth/setup",
        json={
            "name": "Test Owner",
            "username": "testowner",
            "password": "test-passphrase-12345",
        },
    )
    assert setup.status_code == 201, setup.text
    yield
    client.cookies.clear()

def test_create_card():
    response = client.post(
        "/api/v1/cards",
        json={
            "title": "First card",
            "goal": "Learn FastAPI",
        },
    )

    assert response.status_code == 201
    data = response.json()
    assert data["id"] == 1
    assert data["title"] == "First card"
    assert data["goal"] == "Learn FastAPI"
    assert data["stage"] == "Spec"
    assert data["assignee"] is None
    assert data["acceptance_criteria"] == []
    assert data["out_of_scope"] == ""


def test_list_cards():
    client.post(
        "/api/v1/cards",
        json={
            "title": "First card",
            "goal": "Learn FastAPI",
        },
    )

    response = client.get("/api/v1/cards")

    assert response.status_code == 200
    data = response.json()
    assert len(data) == 1
    assert data[0]["title"] == "First card"


def test_get_card():
    client.post(
        "/api/v1/cards",
        json={
            "title": "First card",
            "goal": "Learn FastAPI",
        },
    )

    response = client.get("/api/v1/cards/1")

    assert response.status_code == 200
    assert response.json()["id"] == 1


def test_get_missing_card_returns_404():
    response = client.get("/api/v1/cards/999")

    assert response.status_code == 404
    assert response.json()["detail"] == "Card not found"


def test_update_card():
    client.post(
        "/api/v1/cards",
        json={
            "title": "Old title",
            "goal": "Old goal",
        },
    )

    response = client.patch(
        "/api/v1/cards/1",
        json={
            "title": "New title",
        },
    )

    assert response.status_code == 200
    data = response.json()
    assert data["title"] == "New title"
    assert data["goal"] == "Old goal"


def test_delete_card():
    client.post(
        "/api/v1/cards",
        json={
            "title": "Delete me",
            "goal": "Test delete",
        },
    )

    delete_response = client.delete("/api/v1/cards/1")
    assert delete_response.status_code == 204

    get_response = client.get("/api/v1/cards/1")
    assert get_response.status_code == 404

def test_update_rejects_null_title():
    created = client.post(
        "/api/v1/cards",
        json={
            "title": "Keep this title",
            "goal": "Test update validation",
        },
    )
    card_id = created.json()["id"]

    response = client.patch(
        f"/api/v1/cards/{card_id}",
        json={"title": None},
    )

    assert response.status_code == 422

    saved_card = client.get(f"/api/v1/cards/{card_id}")
    assert saved_card.json()["title"] == "Keep this title"

def test_move_card_from_spec_to_ready():
    created = client.post(
        "/api/v1/cards",
        json={"title": "First task", "goal": "Test stage transitions"},
    )
    card_id = created.json()["id"]

    response = client.patch(
        f"/api/v1/cards/{card_id}/stage",
        json={"stage": "Ready"},
    )

    assert response.status_code == 200
    assert response.json()["stage"] == "Ready"

    saved = client.get(f"/api/v1/cards/{card_id}")
    assert saved.json()["stage"] == "Ready"


def test_cannot_move_card_from_spec_to_done():
    created = client.post(
        "/api/v1/cards",
        json={"title": "First task", "goal": "Test illegal transitions"},
    )
    card_id = created.json()["id"]

    response = client.patch(
        f"/api/v1/cards/{card_id}/stage",
        json={"stage": "Done"},
    )

    assert response.status_code == 409

    saved = client.get(f"/api/v1/cards/{card_id}")
    assert saved.json()["stage"] == "Spec"

@pytest.mark.parametrize(
    "next_stage",
    ["Building", "Checks", "Validation", "Done"],
)
def test_cannot_skip_stages_from_spec(next_stage):
    created = client.post(
        "/api/v1/cards",
        json={"title": "Task", "goal": "Check stage rules"},
    )
    card_id = created.json()["id"]

    response = client.patch(
        f"/api/v1/cards/{card_id}/stage",
        json={"stage": next_stage},
    )

    assert response.status_code == 409

    saved = client.get(f"/api/v1/cards/{card_id}")
    assert saved.json()["stage"] == "Spec"


def test_card_can_complete_full_workflow():
    created = client.post(
        "/api/v1/cards",
        json={"title": "Task", "goal": "Complete the workflow"},
    )
    card_id = created.json()["id"]

    for stage in ["Ready", "Building", "Checks", "Validation", "Done"]:
        response = client.patch(
            f"/api/v1/cards/{card_id}/stage",
            json={"stage": stage},
        )

        assert response.status_code == 200
        assert response.json()["stage"] == stage


def test_unknown_stage_returns_422():
    created = client.post(
        "/api/v1/cards",
        json={"title": "Task", "goal": "Reject unknown stages"},
    )
    card_id = created.json()["id"]

    response = client.patch(
        f"/api/v1/cards/{card_id}/stage",
        json={"stage": "Banana"},
    )

    assert response.status_code == 422


def test_change_stage_of_missing_card_returns_404():
    response = client.patch(
        "/api/v1/cards/999/stage",
        json={"stage": "Ready"},
    )

    assert response.status_code == 404

@pytest.mark.parametrize(
    "path",
    [
        ["Ready", "Building", "Checks"],
        ["Ready", "Building", "Checks", "Validation"],
    ],
)
def test_card_can_be_sent_back_to_building(path):
    created = client.post(
        "/api/v1/cards",
        json={"title": "Task", "goal": "Test returning work"},
    )
    card_id = created.json()["id"]

    for stage in path:
        response = client.patch(
            f"/api/v1/cards/{card_id}/stage",
            json={"stage": stage},
        )
        assert response.status_code == 200

    response = client.patch(
        f"/api/v1/cards/{card_id}/stage",
        json={"stage": "Building"},
    )

    assert response.status_code == 200

    saved = client.get(f"/api/v1/cards/{card_id}")
    assert saved.json()["stage"] == "Building"


def test_done_card_cannot_return_to_building():
    created = client.post(
        "/api/v1/cards",
        json={"title": "Task", "goal": "Test terminal stage"},
    )
    card_id = created.json()["id"]

    for stage in ["Ready", "Building", "Checks", "Validation", "Done"]:
        response = client.patch(
            f"/api/v1/cards/{card_id}/stage",
            json={"stage": stage},
        )
        assert response.status_code == 200

    response = client.patch(
        f"/api/v1/cards/{card_id}/stage",
        json={"stage": "Building"},
    )

    assert response.status_code == 409

    saved = client.get(f"/api/v1/cards/{card_id}")
    assert saved.json()["stage"] == "Done"

def test_add_and_list_card_comments():
    created = client.post(
        "/api/v1/cards",
        json={
            "title": "Comment test",
            "goal": "Discuss a card",
        },
    )
    card_id = created.json()["id"]
    comments_url = f"/api/v1/cards/{card_id}/comments"

    empty = client.get(comments_url)
    assert empty.status_code == 200
    assert empty.json() == []

    added = client.post(
        comments_url,
        json={
        "text": "  This is ready for review.  ",
        },
    )

    assert added.status_code == 201
    comment = added.json()
    assert isinstance(comment["id"], int)
    assert comment["card_id"] == card_id
    assert comment["author"] == "Test Owner"
    assert comment["text"] == "This is ready for review."

    listed = client.get(comments_url)
    assert listed.status_code == 200
    assert listed.json() == [comment]

@pytest.mark.parametrize("title", ["\u200b", "\u200c"])
def test_invisible_only_card_title_is_rejected(title):
    response = client.post(
        "/api/v1/cards",
        json={"title": title, "goal": "Test validation"},
    )

    assert response.status_code == 422
    assert client.get("/api/v1/cards").json() == []

@pytest.mark.parametrize("text", ["\u200b", "\u200c"])
def test_invisible_only_comment_is_rejected(text):
    created = client.post(
        "/api/v1/cards",
        json={"title": "Task", "goal": "Test comments"},
    )
    assert created.status_code == 201

    url = f"/api/v1/cards/{created.json()['id']}/comments"
    response = client.post(url, json={"text": text})

    assert response.status_code == 422
    assert client.get(url).json() == []


@pytest.mark.parametrize("name", ["\u200b", "\u200c"])
def test_invisible_only_person_name_is_rejected(name):
    before = client.get("/api/v1/people").json()

    response = client.post("/api/v1/people", json={"name": name})

    assert response.status_code == 422
    assert client.get("/api/v1/people").json() == before


# -------------------------------------------------------------- deadlines

def test_create_card_with_due_date():
    response = client.post("/api/v1/cards",
        json={"title": "Ship it", "goal": "Deadline test", "due_date": "2026-12-12"})
    assert response.status_code == 201, response.text
    assert response.json()["due_date"] == "2026-12-12"


def test_create_card_due_date_defaults_none():
    response = client.post("/api/v1/cards", json={"title": "No deadline", "goal": "G"})
    assert response.status_code == 201
    assert response.json()["due_date"] is None


def test_update_and_clear_due_date():
    client.post("/api/v1/cards", json={"title": "Card", "goal": "G"})
    assert client.patch("/api/v1/cards/1", json={"due_date": "2026-12-12T09:00"}).json()["due_date"] == "2026-12-12T09:00"
    # clearing sends null explicitly and is allowed
    assert client.patch("/api/v1/cards/1", json={"due_date": None}).json()["due_date"] is None


def test_invalid_due_date_is_422():
    response = client.post("/api/v1/cards",
        json={"title": "Card", "goal": "G", "due_date": "not-a-date"})
    assert response.status_code == 422
    assert "Deadline" in response.text


def test_due_date_is_persisted_and_listed():
    client.post("/api/v1/cards", json={"title": "Card", "goal": "G", "due_date": "2026-12-12"})
    listed = client.get("/api/v1/cards").json()
    assert listed[0]["due_date"] == "2026-12-12"


# ------------------------------------------------------------ dependencies

def _two_cards():
    client.post("/api/v1/cards", json={"title": "First", "goal": "G"})
    client.post("/api/v1/cards", json={"title": "Second", "goal": "G"})


def test_add_and_remove_prerequisites():
    _two_cards()
    response = client.patch("/api/v1/cards/2/dependencies", json={"depends_on": [1]})
    assert response.status_code == 200, response.text
    assert response.json()["depends_on"] == [1]
    assert client.get("/api/v1/cards/2").json()["depends_on"] == [1]
    cleared = client.patch("/api/v1/cards/2/dependencies", json={"depends_on": []})
    assert cleared.json()["depends_on"] == []


def test_dependency_rejects_self_and_duplicates():
    _two_cards()
    assert client.patch("/api/v1/cards/2/dependencies", json={"depends_on": [2]}).status_code == 422
    assert client.patch("/api/v1/cards/2/dependencies", json={"depends_on": [1, 1]}).status_code == 422


def test_dependency_rejects_unknown_card():
    _two_cards()
    assert client.patch("/api/v1/cards/2/dependencies", json={"depends_on": [999]}).status_code == 404


def test_dependency_rejects_cycle():
    _two_cards()
    assert client.patch("/api/v1/cards/2/dependencies", json={"depends_on": [1]}).status_code == 200
    response = client.patch("/api/v1/cards/1/dependencies", json={"depends_on": [2]})
    assert response.status_code == 409
    assert "cycle" in response.text.lower()


def test_dependency_missing_card_404():
    assert client.patch("/api/v1/cards/999/dependencies", json={"depends_on": []}).status_code == 404