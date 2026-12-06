"""Optional SM-2 spaced-repetition interval calculator (user-invoked helper only)."""

from __future__ import annotations

from datetime import date, timedelta


def compute_sm2(
    *,
    quality: int,
    current_ef: float | None = None,
    current_interval: int | None = None,
    revision_count: int = 0,
    today_local: date | None = None,
) -> dict:
    """Compute suggested next interval using SuperMemo-2 without forcing adoption."""
    if quality < 0 or quality > 5:
        raise ValueError("quality must be an integer between 0 and 5.")

    ef = float(current_ef) if current_ef is not None else 2.5
    new_ef = ef + (0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02))
    new_ef = round(max(1.3, new_ef), 2)

    if quality < 3:
        next_interval = 1
    elif revision_count <= 0 or not current_interval:
        next_interval = 1
    elif revision_count == 1 or current_interval == 1:
        next_interval = 6
    else:
        next_interval = max(1, int(round(current_interval * new_ef)))

    ref_date = today_local or date.today()
    return {
        "quality": quality,
        "ease_factor": new_ef,
        "interval_days": next_interval,
        "suggested_next_date": (ref_date + timedelta(days=next_interval)).isoformat(),
    }
