from app.schemas.recommendation import SalaryRange


def intersect_ranges(market: SalaryRange, minimum, maximum) -> SalaryRange | None:
    lower = max(market.minimum, minimum)
    upper = min(market.maximum, maximum)
    return SalaryRange(minimum=lower, maximum=upper) if lower <= upper else None
