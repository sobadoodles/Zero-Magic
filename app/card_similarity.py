"""Near-duplicate card search by embedding similarity (feature 5, Day 12).

Cards are compared by title + goal + acceptance criteria with the same
multilingual model as knowledge search, so "Login page" and "Sign-in screen"
land together while unrelated cards stay apart. The default threshold was
chosen from real example pairs - see `docs/card-similarity.md`.

Advisory only: it never blocks a create. The exact-title duplicate check in
`app/assistant.py::duplicate_titles` remains the hard rule for the PRD apply
path; this helps a human notice a near-duplicate before they write one.
"""
import hashlib

from app.semantic_search import cosine_similarity

DEFAULT_THRESHOLD = 0.35
MAX_CANDIDATES = 40

# In-process cache: (card id, text digest) -> vector. A card's vector is only
# recomputed when its text changes; the cache dies with the process (the
# embedding itself is cheap to redo, so no table is worth the schema).
_cache: dict[tuple, list[float]] = {}


def card_text(card: dict) -> str:
    parts = [card.get("title") or "", card.get("goal") or ""]
    parts += [str(item) for item in (card.get("acceptance_criteria") or [])]
    return "\n".join(part for part in parts if part).strip()[:4000]


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _vectors(model, texts: list[str]) -> list[list[float]]:
    return [[float(value) for value in vector] for vector in model.embed(texts)]


def get_model():
    """The shared multilingual embedder; 503 with a plain message when absent."""
    from app.knowledge import get_embed_model
    return get_embed_model()


def similar_cards(text: str, cards, *, model, exclude_id: int | None = None,
                  limit: int = 5, threshold: float = DEFAULT_THRESHOLD) -> list[dict]:
    """Rank board cards against free text, keeping only those over ``threshold``."""
    text = (text or "").strip()
    if not text or model is None:
        return []
    pool = [card for card in cards if card.get("id") != exclude_id][:MAX_CANDIDATES]
    if not pool:
        return []

    documents = [card_text(card) for card in pool]
    missing = []
    for card, document in zip(pool, documents):
        key = (card["id"], _digest(document))
        if key not in _cache:
            missing.append((key, document))
    if missing:
        for (key, _), vector in zip(missing, _vectors(model, [doc for _, doc in missing])):
            _cache[key] = vector

    query = _vectors(model, [text])[0]
    ranked = []
    for card, document in zip(pool, documents):
        vector = _cache[(card["id"], _digest(document))]
        if len(vector) != len(query):
            continue
        try:
            score = cosine_similarity(vector, query)
        except ValueError:
            continue
        if score < threshold:
            continue
        ranked.append({"card_id": card["id"], "title": card.get("title", ""),
                       "stage": card.get("stage"), "project_id": card.get("project_id"),
                       "similarity": round(score, 4)})
    ranked.sort(key=lambda hit: (-hit["similarity"], hit["card_id"]))
    return ranked[:limit]
