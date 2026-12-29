from decimal import Decimal

from app.schemas.employee import Criteria, ScorePart, ScoreResult


def calculate_score(scores: Criteria, weights: Criteria) -> ScoreResult:
    if sum(getattr(weights, name) for name in Criteria.model_fields) != Decimal("100"):
        raise ValueError("Weights must total exactly 100")
    parts = [
        ScorePart(
            criterion=name,
            score=getattr(scores, name),
            weight=getattr(weights, name),
            contribution=getattr(scores, name) * getattr(weights, name) / Decimal("100"),
        )
        for name in Criteria.model_fields
    ]
    return ScoreResult(score=sum(p.contribution for p in parts), breakdown=parts)
