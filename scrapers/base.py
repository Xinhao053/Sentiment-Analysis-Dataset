import abc
import logging
from dataclasses import dataclass
from typing import Iterable

from bs4 import BeautifulSoup
import requests

import datetime as dt

from utils.date_parse import in_date_range


@dataclass
class ScrapeItem:
    url: str
    published_at: dt.datetime | None
    title: str = ""
    description: str = ""


@dataclass
class ScrapeResult:
    title: str
    published_at: dt.datetime | None
    snippet: str
    text: str


class BaseScraper(abc.ABC):
    def __init__(self, site_config: dict, session: requests.Session) -> None:
        self.site_config = site_config
        self.session = session

    @property
    def site_id(self) -> str:
        return self.site_config["id"]

    @property
    def site_name(self) -> str:
        return self.site_config["name"]

    @abc.abstractmethod
    def list_pages(self, max_pages: int) -> Iterable[str]:
        raise NotImplementedError

    @abc.abstractmethod
    def parse_list(self, soup: BeautifulSoup) -> list[ScrapeItem]:
        raise NotImplementedError

    @abc.abstractmethod
    def parse_detail(self, soup: BeautifulSoup, url: str) -> ScrapeResult | None:
        raise NotImplementedError

    def filter_items_by_date(self, items: list[ScrapeItem], start_date: dt.date, end_date: dt.date) -> list[ScrapeItem]:
        filtered: list[ScrapeItem] = []
        for item in items:
            try:
                if in_date_range(item.published_at, start_date, end_date):
                    filtered.append(item)
            except Exception:
                logging.exception("Failed to filter item by date: %s", item.url)
        return filtered
