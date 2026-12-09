"""Near-duplicate card search (feature 5) - offline, with a fake embedder.

The real model is only used by scripts/card_similarity_threshold.py; the suite
stays zero-network and deterministic by injecting vectors.
"""
import pytest
from fastapi.testclient import TestClient

from app import card_similarity
from app.main import app

PASS = "test-passphrase-12345"

# card_text() joins title, goal and criteria with newlines.
VECTORS = {
    "Login page\nWorks": [1.0, 0.0, 0.0],
    "Sign-in screen\nWorks": [0.95, 0.05, 0.0],
    "Payment retry\nWorks": [0.0, 1.0, 0.0],
    "Login page": [1.0, 0.0, 0.0],
    "Login page\nG": [1.0, 0.0, 0.0],
    "Payments\nG": [0.0, 1.0, 0.0],
}


class FakeModel:
    def __init__(self):
        self.calls = []

    def embed(self, texts):
        self.calls.append(list(texts))
        return [VECTORS.get(text, [0.0, 0.0, 1.0]) for text in texts]


@pytest.fixture(autouse=True)
def clean_cache():
    card_similarity._cache.clear()  # (card id, digest) keys restart with each test DB
    yield
    card_similarity._cache.clear()


def card(card_id, title, goal="Works"):
    return {"id": card_id, "title": title, "goal": goal, "stage": "Spec", "project_id": None}


def test_ranks_by_similarity_and_drops_what_is_below_the_threshold():
    results = card_similarity.similar_cards(
        "Login page", [card(1, "Login page"), card(2, "Sign-in screen"), card(3, "Payment retry")],
        model=FakeModel())
    assert [hit["card_id"] for hit in results] == [1, 2]  # payment is far below 0.35
    assert results[0]["similarity"] == 1.0
    assert results[1]["similarity"] < results[0]["similarity"]


def test_exclude_id_limit_and_threshold_are_honoured():
    cards = [card(1, "Login page"), card(2, "Sign-in screen"), card(3, "Payment retry")]
    assert [h["card_id"] for h in card_similarity.similar_cards(
        "Login page", cards, model=FakeModel(), exclude_id=1)] == [2]
    assert len(card_similarity.similar_cards("Login page", cards, model=FakeModel(), limit=1)) == 1
    assert [h["card_id"] for h in card_similarity.similar_cards(
        "Login page", cards, model=FakeModel(), threshold=0.999)] == [1]  # only the exact vector


def test_a_card_is_embedded_once_until_its_text_changes():
    model = FakeModel()
    cards = [card(1, "Login page")]
    card_similarity.similar_cards("Login page", cards, model=model)
    embedded_first = [text for call in model.calls for text in call]
    assert "Login page\nWorks" in embedded_first

    model.calls.clear()
    card_similarity.similar_cards("Login page", cards, model=model)
    assert model.calls == [["Login page"]]  # only the query - the card vector was cached

    cards[0]["title"] = "Sign-in screen"
    model.calls.clear()
    card_similarity.similar_cards("Login page", cards, model=model)
    assert "Sign-in screen\nWorks" in [text for call in model.calls for text in call]


def test_empty_text_or_no_cards_returns_nothing():
    assert card_similarity.similar_cards("   ", [card(1, "Login page")], model=FakeModel()) == []
    assert card_similarity.similar_cards("Login page", [], model=FakeModel()) == []


# --- the route ---------------------------------------------------------------------

def owner():
    client = TestClient(app)
    assert client.post("/api/v1/auth/setup",
                       json={"username": "owner", "password": PASS, "name": "Saba"}).status_code == 201
    return client


def new_card(client, title):
    response = client.post("/api/v1/cards", json={"title": title, "goal": "G"})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_route_returns_similar_cards_from_the_callers_board(monkeypatch):
    monkeypatch.setattr(card_similarity, "get_model", lambda: FakeModel())
    client = owner()
    login = new_card(client, "Login page")
    new_card(client, "Payments")

    response = client.post("/api/v1/cards/similar", json={"title": "Login page"})
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["threshold"] == card_similarity.DEFAULT_THRESHOLD
    assert [hit["card_id"] for hit in data["results"]] == [login]
    assert data["results"][0]["stage"] == "Spec"


def test_route_validates_input_and_requires_a_session(monkeypatch):
    monkeypatch.setattr(card_similarity, "get_model", lambda: FakeModel())
    client = owner()
    assert client.post("/api/v1/cards/similar", json={"title": ""}).status_code == 422
    assert client.post("/api/v1/cards/similar",
                       json={"title": "x", "unexpected": 1}).status_code == 422
    anonymous = TestClient(app)
    assert anonymous.post("/api/v1/cards/similar", json={"title": "x"}).status_code == 401


def test_route_reports_an_unavailable_model_as_503(monkeypatch):
    from fastapi import HTTPException

    def unavailable():
        raise HTTPException(503, "Semantic search needs the fastembed package installed in .venv.")

    monkeypatch.setattr(card_similarity, "get_model", unavailable)
    client = owner()
    new_card(client, "Login page")
    response = client.post("/api/v1/cards/similar", json={"title": "Login page"})
    assert response.status_code == 503
    assert "fastembed" in response.json()["detail"]
