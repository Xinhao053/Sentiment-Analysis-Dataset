import logging
from bs4 import BeautifulSoup
import requests

from scrapers.base import BaseScraper
from utils.http import RateLimiter, get_with_retries
from utils.robots import RobotsCache


class StaticBS4Scraper(BaseScraper):
    def __init__(self, site_config: dict, session: requests.Session, rate_limiter: RateLimiter, robots: RobotsCache | None, user_agent: str, timeout: int) -> None:
        super().__init__(site_config, session)
        self.rate_limiter = rate_limiter
        self.robots = robots
        self.user_agent = user_agent
        self.timeout = timeout

    def fetch_soup(self, url: str) -> BeautifulSoup | None:
        if self.robots and not self.robots.can_fetch(url):
            logging.warning("Blocked by robots.txt: %s", url)
            return None
        response = get_with_retries(url, self.session, self.rate_limiter, self.user_agent, self.timeout)
        if response is None:
            return None
        if response.status_code != 200:
            logging.warning("Non-200 response for %s: %s", url, response.status_code)
            return None
        return BeautifulSoup(response.text, "html.parser")

    def fetch_list_soup(self, url: str) -> BeautifulSoup | None:
        return self.fetch_soup(url)
