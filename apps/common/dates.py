from datetime import date


def completed_months(start: date, end: date) -> int:
    months = (end.year - start.year) * 12 + (end.month - start.month)
    return months - 1 if end.day < start.day else months


def completed_years(start: date, end: date) -> int:
    return completed_months(start, end) // 12


def add_years(value: date, years: int) -> date:
    try:
        return value.replace(year=value.year + years)
    except ValueError:  # 29 Feb
        return value.replace(year=value.year + years, day=28)
