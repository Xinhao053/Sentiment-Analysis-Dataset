import logging
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from scrapers.base import ScrapeItem, ScrapeResult
from scrapers.static_bs4 import StaticBS4Scraper
from utils.date_parse import parse_date
from utils.text_clean import clean_text, soup_to_text


class BankiScraper(StaticBS4Scraper):
    def list_pages(self, max_pages: int):
        for page in range(1, max_pages + 1):
            yield self.site_config["list_url"].format(page=page)

    def parse_list(self, soup: BeautifulSoup) -> list[ScrapeItem]:
        items: list[ScrapeItem] = []
        for item in soup.select(".news-item, .news-list__item, article"):
            link = item.find("a", href=True)
            if not link:
                continue
            date_el = item.find("time") or item.find("span", class_="news-item__date")
            date_value = parse_date(date_el.get_text(" ", strip=True)) if date_el else None
            title = link.get_text(" ", strip=True)
            items.append(
                ScrapeItem(
                    url=urljoin(self.site_config["base_url"], link["href"]),
                    published_at=date_value,
                    title=title,
                )
            )
        if not items:
            logging.warning("No items parsed for Banki list page")
        return items

    def parse_detail(self, soup: BeautifulSoup, url: str) -> ScrapeResult | None:
        title_el = soup.find("h1")
        title = clean_text(title_el.get_text(" ", strip=True)) if title_el else ""
        date_el = soup.find("time") or soup.find("span", class_="news-item__date")
        published_at = parse_date(date_el.get_text(" ", strip=True)) if date_el else None
        snippet_el = soup.find("div", class_="news-item__lead")
        snippet = soup_to_text(snippet_el)
        body_el = soup.find("div", class_="news-item__text") or soup.find("article")
        text = soup_to_text(body_el)
        if not title and not text:
            logging.warning("Empty detail page for %s", url)
            return None
        return ScrapeResult(title=title, published_at=published_at, snippet=snippet, text=text)
