# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from datetime import timedelta


def days_360(start_date, end_date):
    """Colombian commercial day count (30-day months), both ends included."""
    if not start_date or not end_date or end_date < start_date:
        return 0
    d1 = min(start_date.day, 30)
    is_last_feb = end_date.month == 2 and (end_date + timedelta(days=1)).month == 3
    d2 = 30 if (end_date.day == 31 or is_last_feb) else end_date.day
    days = (
        (end_date.year - start_date.year) * 360
        + (end_date.month - start_date.month) * 30
        + (d2 - d1)
        + 1
    )
    return max(days, 1)
