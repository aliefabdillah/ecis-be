from collections import defaultdict
from datetime import date
from decimal import Decimal
from uuid import UUID

from app.schemas.master_data import BenchmarkOut
from app.schemas.recommendation import SalaryRange


def market_range(
    benchmarks: list[BenchmarkOut],
    *,
    industry: str,
    job_position_id: UUID,
    job_level_id: UUID,
    region_id: UUID,
    as_of: date,
    lower: Decimal,
    upper: Decimal,
) -> tuple[SalaryRange | None, list[BenchmarkOut], str | None]:
    groups = defaultdict(list)
    for row in benchmarks:
        if (
            row.industry == industry
            and row.job_position_id == job_position_id
            and row.job_level_id == job_level_id
            and row.region_id == region_id
            and row.basis == "MONTHLY_BASIC"
            and row.currency == "IDR"
            and row.verification_status == "VERIFIED"
            and not row.synthetic
            and row.effective_start <= as_of
            and (row.effective_end is None or row.effective_end >= as_of)
            and row.percentile in {lower, upper}
        ):
            groups[
                (
                    str(row.source),
                    row.source_version,
                    row.period,
                    row.effective_start,
                    row.effective_end,
                )
            ].append(row)
    candidates = []
    for rows in groups.values():
        low = [r for r in rows if r.percentile == lower]
        high = [r for r in rows if r.percentile == upper]
        if len(low) == len(high) == 1 and low[0].amount <= high[0].amount:
            candidates.append((low[0], high[0]))
    if not candidates:
        return None, [], "COMPARABLE_VERIFIED_BENCHMARK_MISSING"
    if len(candidates) != 1:
        return None, [], "BENCHMARK_SELECTION_AMBIGUOUS"
    lo, hi = candidates[0]
    return SalaryRange(minimum=lo.amount, maximum=hi.amount), [lo, hi], None
