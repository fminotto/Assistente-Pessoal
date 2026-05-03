import re
from datetime import datetime

_DATE_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')


def fmt_date(iso_date: str) -> str:
    try:
        return datetime.strptime(iso_date, '%Y-%m-%d').strftime('%d/%m/%Y')
    except (ValueError, TypeError):
        return iso_date


def fmt_currency(value) -> str:
    try:
        formatted = f"{float(value):,.2f}"
        return formatted.replace(',', 'X').replace('.', ',').replace('X', '.')
    except (ValueError, TypeError):
        return str(value)


def valid_date(value: str | None, fallback: str) -> str:
    if value and _DATE_RE.match(value):
        try:
            datetime.strptime(value, '%Y-%m-%d')
            return value
        except ValueError:
            pass
    return fallback


def strip_json_markdown(raw: str) -> str:
    return raw.strip().removeprefix('```json').removeprefix('```').removesuffix('```').strip()
