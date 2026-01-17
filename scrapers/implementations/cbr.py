import io
import logging
import xml.etree.ElementTree as ET
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from scrapers.base import ScrapeItem, ScrapeResult
from scrapers.static_bs4 import StaticBS4Scraper
from utils.date_parse import parse_date
from utils.http import get_with_retries
from utils.text_clean import clean_text, soup_to_text


class CbrScraper(StaticBS4Scraper):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.start_date = None
        self.end_date = None
        self.search_terms: list[str] = []
        self.source_type = "list"
        self.search_threshold_days = 120

    def set_date_range(self, start_date, end_date) -> None:
        self.start_date = start_date
        self.end_date = end_date

    def set_search_terms(self, terms: list[str]) -> None:
        self.search_terms = terms

    def should_use_search(self) -> bool:
        if not self.start_date or not self.end_date:
            return False
        delta_days = (self.end_date - self.start_date).days
        return bool(self.site_config.get("search_url") and self.search_terms and delta_days >= self.search_threshold_days)

    def list_pages(self, max_pages: int):
        if self.should_use_search():
            yield "__cbr_search__"
            return
        xml_url = self.site_config.get("xml_news_url")
        rss_urls = self.site_config.get("rss_urls") or []
        rss_url = self.site_config.get("rss_url")
        if rss_url and not rss_urls:
            rss_urls = [rss_url]
        if xml_url or rss_urls:
            yield "__cbr_source__"
            return
        list_url = self.site_config.get("list_url") or "https://www.cbr.ru/news/"
        if "{page}" in list_url:
            for page in range(1, max_pages + 1):
                yield list_url.format(page=page)
        else:
            yield list_url

    def fetch_list_soup(self, url: str) -> BeautifulSoup | None:
        if url in {"__cbr_source__", "__cbr_search__"}:
            return BeautifulSoup("", "html.parser")
        return super().fetch_list_soup(url)

    def parse_list(self, soup: BeautifulSoup) -> list[ScrapeItem]:
        if self.should_use_search():
            self.source_type = "search"
            return self.parse_search()
        xml_url = self.site_config.get("xml_news_url")
        if xml_url:
            self.source_type = "xml"
            items = self.parse_xml_news(xml_url)
            if items:
                return items
        rss_urls = self.site_config.get("rss_urls") or []
        rss_url = self.site_config.get("rss_url")
        if rss_url and not rss_urls:
            rss_urls = [rss_url]
        if rss_urls:
            self.source_type = "rss"
            logging.warning("CBR XML news unavailable; falling back to RSS (limited coverage).")
            return self.parse_rss(rss_urls)
        items: list[ScrapeItem] = []
        for item in soup.select(".news__item, .events__item, .press__item"):
            link = item.find("a", href=True)
            if not link:
                continue
            date_el = item.find("div", class_="news__date") or item.find("div", class_="press__date") or item.find("time")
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
            logging.warning("No items parsed for CBR list page")
        return items

    def parse_xml_news(self, xml_url: str) -> list[ScrapeItem]:
        logging.info("CBR using XML news source: %s", xml_url)
        if self.robots and not self.robots.can_fetch(xml_url):
            logging.warning("Blocked by robots.txt for XML news: %s", xml_url)
            return []
        response = get_with_retries(xml_url, self.session, self.rate_limiter, self.user_agent, self.timeout)
        if response is None or response.status_code != 200:
            logging.warning("Failed to fetch CBR XML news: %s", xml_url)
            return []
        items: list[ScrapeItem] = []
        previous_date = None
        sorted_desc = True
        try:
            for _, elem in ET.iterparse(io.BytesIO(response.content), events=("end",)):
                if elem.tag.lower() != "item":
                    continue
                data = {child.tag.lower(): (child.text or "").strip() for child in list(elem)}
                url_text = data.get("url", "")
                title = data.get("title", "")
                date_value = parse_date(data.get("date", ""))
                if url_text and not url_text.startswith("http"):
                    url_text = urljoin(self.site_config["base_url"], url_text)
                if date_value and self.start_date and date_value.date() < self.start_date:
                    if sorted_desc and previous_date and date_value <= previous_date:
                        elem.clear()
                        break
                if self.start_date and self.end_date and date_value:
                    if not (self.start_date <= date_value.date() <= self.end_date):
                        elem.clear()
                        previous_date = date_value
                        continue
                if previous_date and date_value and date_value > previous_date:
                    sorted_desc = False
                if url_text:
                    items.append(
                        ScrapeItem(
                            url=url_text,
                            published_at=date_value,
                            title=title,
                        )
                    )
                previous_date = date_value
                elem.clear()
        except ET.ParseError:
            logging.exception("Failed to parse CBR XML news")
            return []
        if items:
            logging.info("CBR XML listed %s items in date range", len(items))
        return items

    def parse_rss(self, rss_urls: list[str]) -> list[ScrapeItem]:
        logging.info("CBR using RSS source(s): %s", ", ".join(rss_urls))
        items: list[ScrapeItem] = []
        for rss_url in rss_urls:
            if self.robots and not self.robots.can_fetch(rss_url):
                logging.warning("Blocked by robots.txt for RSS: %s", rss_url)
                continue
            response = get_with_retries(rss_url, self.session, self.rate_limiter, self.user_agent, self.timeout)
            if response is None or response.status_code != 200:
                logging.warning("Failed to fetch CBR RSS: %s", rss_url)
                continue
            try:
                root = ET.fromstring(response.text)
            except ET.ParseError:
                logging.exception("Failed to parse CBR RSS XML: %s", rss_url)
                continue
            for entry in root.findall(".//item"):
                link_el = entry.find("link")
                date_el = entry.find("pubDate") or entry.find("date")
                title_el = entry.find("title")
                desc_el = entry.find("description")
                if link_el is None or not link_el.text:
                    continue
                url = link_el.text.strip()
                date_value = parse_date(date_el.text.strip()) if date_el is not None and date_el.text else None
                items.append(
                    ScrapeItem(
                        url=url,
                        published_at=date_value,
                        title=title_el.text.strip() if title_el is not None and title_el.text else "",
                        description=desc_el.text.strip() if desc_el is not None and desc_el.text else "",
                    )
                )
        if items:
            logging.info("CBR RSS produced %s items", len(items))
            logging.info("CBR RSS feeds are limited in size and may not cover full history.")
        return items

    def parse_search(self) -> list[ScrapeItem]:
        search_url = self.site_config.get("search_url")
        if not search_url:
            return []
        logging.info("CBR using search source: %s", search_url)
        items: list[ScrapeItem] = []
        for term in self.search_terms:
            page = 1
            while True:
                params = {
                    "text": term,
                    "from": self.start_date.isoformat() if self.start_date else "",
                    "to": self.end_date.isoformat() if self.end_date else "",
                    "page": page,
                }
                url_with_params = (
                    f"{search_url}?text={term}&from={params['from']}&to={params['to']}&page={page}"
                )
                response = get_with_retries(url_with_params, self.session, self.rate_limiter, self.user_agent, self.timeout)
                if response is None:
                    logging.warning("Search request failed for %s page %s", term, page)
                    break
                if response.status_code != 200:
                    logging.warning("Search request status %s for %s page %s", response.status_code, term, page)
                    break
                soup = BeautifulSoup(response.text, "html.parser")
                page_items = self.parse_search_results(soup)
                if not page_items:
                    break
                for item in page_items:
                    item.description = term
                    items.append(item)
                if not soup.select_one("a.pagination__next, a.pager__next"):
                    break
                page += 1
        logging.info("CBR search listed %s items in date range", len(items))
        return items

    def parse_search_results(self, soup: BeautifulSoup) -> list[ScrapeItem]:
        items: list[ScrapeItem] = []
        for result in soup.select(".search-results__item, .search-result, .search-result__item"):
            link = result.find("a", href=True)
            if not link:
                continue
            title = link.get_text(" ", strip=True)
            date_el = result.find("time") or result.find(class_="search-results__date") or result.find(class_="search-result__date")
            date_value = parse_date(date_el.get_text(" ", strip=True)) if date_el else None
            url = link["href"]
            if url and not url.startswith("http"):
                url = urljoin(self.site_config["base_url"], url)
            items.append(
                ScrapeItem(
                    url=url,
                    published_at=date_value,
                    title=title,
                    description="",
                )
            )
        return items

    def parse_detail(self, soup: BeautifulSoup, url: str) -> ScrapeResult | None:
        title_el = soup.find("h1")
        title = clean_text(title_el.get_text(" ", strip=True)) if title_el else ""
        date_el = soup.find("time") or soup.find("div", class_="news__date")
        published_at = parse_date(date_el.get_text(" ", strip=True)) if date_el else None
        snippet_el = soup.find("div", class_="news__lead")
        snippet = soup_to_text(snippet_el)
        body_el = soup.find("div", class_="news__text") or soup.find("div", class_="press__text") or soup.find("article")
        text = soup_to_text(body_el)
        if not title and not text:
            logging.warning("Empty detail page for %s", url)
            return None
        return ScrapeResult(title=title, published_at=published_at, snippet=snippet, text=text)
