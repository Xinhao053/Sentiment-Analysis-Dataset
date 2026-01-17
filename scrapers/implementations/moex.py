import logging
from pathlib import Path
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from scrapers.base import ScrapeItem, ScrapeResult
from scrapers.static_bs4 import StaticBS4Scraper
from utils.date_parse import parse_date
from utils.text_clean import clean_text, soup_to_text
from utils.http import get_with_retries


class MoexScraper(StaticBS4Scraper):
    def list_pages(self, max_pages: int):
        list_url = self.site_config["list_url"]
        if "{page}" in list_url:
            for page in range(1, max_pages + 1):
                yield list_url.format(page=page)
        else:
            yield list_url

    def fetch_list_soup(self, url: str) -> BeautifulSoup | None:
        soup = self.fetch_soup(url)
        if soup is None:
            return None
        debug_path = Path("logs") / "moex_list_debug.html"
        try:
            snippet = str(soup)[:2000]
            debug_path.parent.mkdir(parents=True, exist_ok=True)
            debug_path.write_text(snippet, encoding="utf-8")
            logging.info("MOEX list debug saved to %s", debug_path)
        except Exception:
            logging.exception("Failed to write MOEX debug snippet")
        return soup

    def parse_list(self, soup: BeautifulSoup) -> list[ScrapeItem]:
        items: list[ScrapeItem] = []
        for item in soup.select(".news-list__item"):
            link = item.find("a", href=True)
            if not link:
                continue
            date_el = item.find("span", class_="news-list__date") or item.find("time")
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
            logging.warning("No items parsed for MOEX list page")
            rss_items = self.parse_rss()
            if rss_items:
                items.extend(rss_items)
        return items

    def parse_rss(self) -> list[ScrapeItem]:
        rss_url = self.site_config.get("rss_url")
        if not rss_url:
            return []
        if self.robots and not self.robots.can_fetch(rss_url):
            logging.warning("Blocked by robots.txt for RSS: %s", rss_url)
            return []
        response = get_with_retries(rss_url, self.session, self.rate_limiter, self.user_agent, self.timeout)
        if response is None or response.status_code != 200:
            logging.warning("Failed to fetch MOEX RSS: %s", rss_url)
            return []
        soup = BeautifulSoup(response.text, "xml")
        items: list[ScrapeItem] = []
        for entry in soup.find_all("item"):
            link_el = entry.find("link")
            date_el = entry.find("pubDate")
            title_el = entry.find("title")
            desc_el = entry.find("description")
            if not link_el:
                continue
            url = link_el.get_text(strip=True)
            date_value = parse_date(date_el.get_text(strip=True)) if date_el else None
            items.append(
                ScrapeItem(
                    url=url,
                    published_at=date_value,
                    title=title_el.get_text(strip=True) if title_el else "",
                    description=desc_el.get_text(strip=True) if desc_el else "",
                )
            )
        if items:
            logging.info("MOEX RSS fallback produced %s items", len(items))
        return items

    def parse_detail(self, soup: BeautifulSoup, url: str) -> ScrapeResult | None:
        title_el = soup.find("h1")
        title = clean_text(title_el.get_text(" ", strip=True)) if title_el else ""
        date_el = soup.find("time") or soup.find("span", class_="news-detail__date")
        published_at = parse_date(date_el.get_text(" ", strip=True)) if date_el else None
        snippet_el = soup.find("div", class_="news-detail__lead")
        snippet = soup_to_text(snippet_el)
        body_el = soup.find("div", class_="news-detail__content") or soup.find("article")
        text = soup_to_text(body_el)
        if not title and not text:
            logging.warning("Empty detail page for %s", url)
            return None
        return ScrapeResult(title=title, published_at=published_at, snippet=snippet, text=text)
