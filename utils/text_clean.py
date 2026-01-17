import re
from bs4 import BeautifulSoup


WHITESPACE_RE = re.compile(r"\s+")


def clean_text(text: str) -> str:
    if not text:
        return ""
    return WHITESPACE_RE.sub(" ", text).strip()


def soup_to_text(soup: BeautifulSoup) -> str:
    if soup is None:
        return ""
    return clean_text(soup.get_text(" ", strip=True))
