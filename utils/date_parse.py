import datetime as dt
import re
from dateutil import parser


RUS_MONTHS = {
    "января": "01",
    "февраля": "02",
    "марта": "03",
    "апреля": "04",
    "мая": "05",
    "июня": "06",
    "июля": "07",
    "августа": "08",
    "сентября": "09",
    "октября": "10",
    "ноября": "11",
    "декабря": "12",
}

DATE_RE_DOT = re.compile(r"(\d{1,2})[\./](\d{1,2})[\./](\d{4})")


def normalize_russian_months(text: str) -> str:
    lowered = text.lower()
    for rus, num in RUS_MONTHS.items():
        lowered = lowered.replace(rus, num)
    return lowered


def parse_date(text: str) -> dt.datetime | None:
    if not text:
        return None
    cleaned = text.strip()
    cleaned = normalize_russian_months(cleaned)
    match = DATE_RE_DOT.search(cleaned)
    if match:
        day, month, year = match.groups()
        try:
            return dt.datetime(int(year), int(month), int(day))
        except ValueError:
            return None
    try:
        return parser.parse(cleaned, dayfirst=True, fuzzy=True)
    except (ValueError, TypeError):
        return None


def to_iso(dt_value: dt.datetime | None) -> str:
    if not dt_value:
        return ""
    return dt_value.replace(tzinfo=None).isoformat(timespec="seconds")


def in_date_range(dt_value: dt.datetime | None, start: dt.date, end: dt.date) -> bool:
    if not dt_value:
        return False
    date_value = dt_value.date()
    return start <= date_value <= end
