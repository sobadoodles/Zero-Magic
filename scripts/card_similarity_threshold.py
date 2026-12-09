"""Pick the near-duplicate threshold from real example pairs (Day 12).

Runs the real multilingual embedding model on pairs a team would call
duplicates vs. clearly distinct, prints every cosine similarity, and suggests
the threshold that separates the two groups. The model is local after its
first load; no provider key is needed.

Usage:
    python scripts/card_similarity_threshold.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.card_similarity import _vectors, get_model  # noqa: E402
from app.semantic_search import cosine_similarity  # noqa: E402

# Pairs a small team would call the same work, worded differently.
DUPLICATES = [
    ("Login page", "Sign-in screen"),
    ("Fix login bug", "Login fails on Safari"),
    ("Add CSV export", "Export projects to CSV"),
    ("Persian translations", "Translate the UI into Farsi"),
    ("Upload avatar", "Let users add a profile picture"),
    ("Reviewer agent", "Automated code review"),
]

# Pairs that share a domain but are different work.
DISTINCT = [
    ("Login page", "Payment retry"),
    ("Add CSV export", "Persian translations"),
    ("Upload avatar", "Board invites"),
    ("Fix login bug", "Design the KPI report"),
    ("Reviewer agent", "Agent runner"),
    ("Login page", "Login page fails on Safari"),  # related but a different card
]


def scored(model, pairs):
    rows = []
    for first, second in pairs:
        first_vec, second_vec = _vectors(model, [first, second])
        rows.append((cosine_similarity(first_vec, second_vec), first, second))
    return rows


def main() -> int:
    model = get_model()
    duplicates, distinct = scored(model, DUPLICATES), scored(model, DISTINCT)

    print("would call these the same work:")
    for score, first, second in sorted(duplicates):
        print(f"  {score:.3f}  {first!r} ~ {second!r}")
    print("clearly different work:")
    for score, first, second in sorted(distinct, reverse=True):
        print(f"  {score:.3f}  {first!r} ~ {second!r}")

    # Choose the threshold by F1 over the labelled pairs: a "duplicate" pair
    # above it is a true positive, a "distinct" pair above it a false positive.
    print("\nthreshold   precision  recall  f1")
    best = None
    for threshold in (0.30, 0.35, 0.40, 0.45, 0.50, 0.55, 0.60):
        true_positive = sum(1 for score, _, _ in duplicates if score >= threshold)
        false_positive = sum(1 for score, _, _ in distinct if score >= threshold)
        precision = true_positive / (true_positive + false_positive) if true_positive + false_positive else 0.0
        recall = true_positive / len(duplicates)
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        print(f"  {threshold:.2f}      {precision:.2f}       {recall:.2f}    {f1:.2f}")
        if best is None or f1 > best[1]:
            best = (threshold, f1)
    print(f"\nsuggested threshold: {best[0]:.2f} (best F1 {best[1]:.2f} on these "
          f"{len(duplicates) + len(distinct)} labelled pairs)")
    print("It finds paraphrases and closely related work, not every conceptual "
          "duplicate - so it stays advisory, never a block.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
