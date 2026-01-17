from scrapers.implementations.banki import BankiScraper
from scrapers.implementations.cbr import CbrScraper
from scrapers.implementations.moex import MoexScraper


SCRAPER_REGISTRY = {
    "moex": MoexScraper,
    "cbr": CbrScraper,
    "banki": BankiScraper,
}


def get_scraper(site_id: str):
    scraper_cls = SCRAPER_REGISTRY.get(site_id)
    if not scraper_cls:
        raise KeyError(f"No scraper registered for {site_id}")
    return scraper_cls
