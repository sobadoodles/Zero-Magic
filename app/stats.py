"""Team stats for dashboards: per-stage counts, per-person load, validation queue,
recent activity. All read-only, all scoped to the workspace (board scoping lands
in P2-P3; this endpoint is written so it can take a board_id later)."""
from fastapi import APIRouter, Depends

from app import storage
from app.auth import require_user

router = APIRouter(prefix="/api/v1/stats", tags=["Stats"], dependencies=[Depends(require_user)])
STAGES = ["Spec", "Ready", "Building", "Checks", "Validation", "Done"]


@router.get("")
def workspace_stats():
    cards = list(storage.cards.values())
    people = list(storage.people.values())
    comments = list(storage.comments.values())
    now = __import__("time").time()
    recent_cutoff = now - 7 * 86400

    by_stage = {stage: 0 for stage in STAGES}
    for card in cards:
        stage = card.get("stage")
        if stage in by_stage:
            by_stage[stage] += 1

    per_person = []
    for person in people:
        assigned = [card for card in cards if card.get("assignee")
                    and str(card["assignee"].get("identifier")) == str(person["id"])]
        per_person.append({
            "person_id": person["id"],
            "name": person["name"],
            "avatar_color": person.get("avatar_color", ""),
            "open_cards": len(assigned),
            "by_stage": {stage: sum(1 for c in assigned if c.get("stage") == stage) for stage in STAGES},
            "done": sum(1 for c in assigned if c.get("stage") == "Done"),
        })

    recent_comments = sum(1 for c in comments if c.get("created_at", "") >=
                          __import__("datetime").datetime.fromtimestamp(recent_cutoff, __import__("datetime").timezone.utc).isoformat())

    return {
        "total_cards": len(cards),
        "by_stage": by_stage,
        "validation_queue": by_stage["Validation"],
        "completed": by_stage["Done"],
        "per_person": sorted(per_person, key=lambda p: -p["open_cards"]),
        "recent_comments_7d": recent_comments,
    }
