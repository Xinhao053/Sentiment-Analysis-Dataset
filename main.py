import argparse
import datetime as dt
import logging
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path
import re

import requests

from scrapers.base import ScrapeResult
from scrapers.registry import get_scraper
from utils.csv_writer import append_records, load_existing
from utils.date_parse import in_date_range, to_iso
from utils.hashing import content_hash
from utils.http import RateLimiter
from utils.robots import RobotsCache
from utils.state import append_state_records, load_state


def load_toml(path: Path) -> dict:
    try:
        import tomllib
    except ModuleNotFoundError:  # pragma: no cover
        import tomli as tomllib
    with path.open("rb") as handle:
        return tomllib.load(handle)


def setup_logging(log_dir: Path) -> None:
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / "crawler.log"
    handler = TimedRotatingFileHandler(log_path, when="midnight", backupCount=14, encoding="utf-8")
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
    handler.setFormatter(formatter)
    console = logging.StreamHandler()
    console.setFormatter(formatter)
    logging.basicConfig(level=logging.INFO, handlers=[handler, console])


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Russia bank news crawler (MVP)")
    parser.add_argument("--sites", help="Comma-separated site IDs", default="")
    parser.add_argument("--start", help="Start date YYYY-MM-DD")
    parser.add_argument("--end", help="End date YYYY-MM-DD")
    parser.add_argument("--bank", help="Bank or policy ID in banks.toml")
    parser.add_argument("--out", help="Output CSV path")
    parser.add_argument("--max-pages", type=int, help="Max pages per site")
    parser.add_argument("--dry-run", action="store_true", help="Print URLs only")
    return parser.parse_args()


def build_variant_matcher(variants: list[str]) -> list[tuple[str, re.Pattern]]:
    patterns = []
    for variant in variants:
        pattern = re.compile(re.escape(variant), re.IGNORECASE)
        patterns.append((variant, pattern))
    return patterns


def find_variants(text: str, patterns: list[tuple[str, re.Pattern]]) -> list[str]:
    if not text:
        return []
    hits = []
    for variant, pattern in patterns:
        if pattern.search(text):
            hits.append(variant)
    return hits


def match_keywords_lower(text: str, variants: list[str]) -> list[str]:
    text_lower = text.lower()
    hits = []
    for variant in variants:
        variant_lower = variant.lower()
        if variant_lower in text_lower:
            hits.append(variant)
    return hits


def main() -> None:
    args = parse_args()
    repo_root = Path(__file__).resolve().parent
    setup_logging(repo_root / "logs")

    banks_config = load_toml(repo_root / "config" / "banks.toml")
    sites_config = load_toml(repo_root / "config" / "sites.toml")
    crawler_config = load_toml(repo_root / "config" / "crawler.toml")["crawler"]

    bank_id = args.bank
    bank = None
    if bank_id:
        bank = banks_config["banks"].get(bank_id)
        if not bank:
            raise KeyError(f"Bank not found: {bank_id}")

    start_date = dt.datetime.strptime(args.start or crawler_config["start_date"], "%Y-%m-%d").date()
    end_date = dt.datetime.strptime(args.end or crawler_config["end_date"], "%Y-%m-%d").date()
    output_csv = Path(args.out or crawler_config["output_csv"])
    max_pages = args.max_pages or crawler_config["max_pages"]
    user_agent = crawler_config.get("user_agent", "SberbankNewsCrawler/0.1")
    rate_limit = crawler_config.get("rate_limit_rps", 1)
    timeout = crawler_config.get("request_timeout", 20)
    respect_robots = crawler_config.get("respect_robots", True)

    selected_sites = [s.strip() for s in args.sites.split(",") if s.strip()] if args.sites else [s["id"] for s in sites_config["sites"]]
    site_map = {site["id"]: site for site in sites_config["sites"]}

    seen_urls, seen_hashes = load_existing(output_csv)
    state_urls, state_hashes = load_state(repo_root / "data" / "cbr_state.jsonl")
    seen_urls |= state_urls
    seen_hashes |= state_hashes
    rate_limiter = RateLimiter(rate_limit)
    robots_cache = RobotsCache(user_agent, timeout=timeout) if respect_robots else None

    variant_patterns = build_variant_matcher(bank["variants"]) if bank else []
    session = requests.Session()

    all_records = []
    for site_id in selected_sites:
        site_conf = site_map.get(site_id)
        if not site_conf:
            logging.warning("Unknown site ID: %s", site_id)
            continue
        scraper_cls = get_scraper(site_id)
        scraper = scraper_cls(site_conf, session, rate_limiter, robots_cache, user_agent, timeout)
        if site_id == "cbr" and hasattr(scraper, "set_date_range"):
            scraper.set_date_range(start_date, end_date)
        if site_id == "cbr" and bank and hasattr(scraper, "set_search_terms"):
            scraper.set_search_terms(bank["variants"])
        site_counts = {"listed": 0, "filtered": 0, "written": 0, "failed": 0}
        logging.info("Starting site %s", site_id)
        filter_patterns: list[tuple[str, re.Pattern]] | None = None
        filter_label = ""
        if bank_id:
            if site_id == "cbr":
                if bank_id == "cbr_policy":
                    filter_patterns = variant_patterns
                    filter_label = bank["canonical"]
                else:
                    logging.warning("CBR site detected with bank=%s; skipping bank-name filtering.", bank_id)
            else:
                filter_patterns = variant_patterns
                filter_label = bank["canonical"]

        state_updates = []
        for list_url in scraper.list_pages(max_pages):
            try:
                soup = scraper.fetch_list_soup(list_url)
                if soup is None:
                    site_counts["failed"] += 1
                    continue
                items = scraper.parse_list(soup)
                cbr_list_total = len(items) if site_id == "cbr" and bank_id == "cbr_policy" else 0
                site_counts["listed"] += len(items)
                cbr_matched_samples = []
                cbr_matched_count = 0
                for item in items:
                    if item.published_at and not in_date_range(item.published_at, start_date, end_date):
                        site_counts["filtered"] += 1
                        continue
                    pre_detail_hits = []
                    match_in = ""
                    if site_id == "cbr" and bank_id == "cbr_policy":
                        pre_text = f"{item.title} {item.description}".strip()
                        pre_detail_hits = match_keywords_lower(pre_text, bank["variants"])
                        if not pre_detail_hits:
                            site_counts["filtered"] += 1
                            continue
                        cbr_matched_count += 1
                        if len(cbr_matched_samples) < 20:
                            cbr_matched_samples.append((item.title, item.url, pre_detail_hits))
                        match_in = "title_desc"
                    elif filter_patterns:
                        pre_text = " ".join([item.title, item.description])
                        pre_detail_hits = find_variants(pre_text, filter_patterns)
                        if not pre_detail_hits:
                            site_counts["filtered"] += 1
                            logging.debug("Filtered out by list match (no hit): %s", item.url)
                            continue
                        match_in = "title" if item.title else ""
                        if item.description:
                            match_in = "multi" if match_in else "desc"
                    if args.dry_run:
                        print(item.url)
                        continue
                    try:
                        detail_soup = scraper.fetch_soup(item.url)
                        if detail_soup is None:
                            site_counts["failed"] += 1
                            continue
                        detail = scraper.parse_detail(detail_soup, item.url)
                        if not detail:
                            if site_id == "cbr":
                                detail = ScrapeResult(
                                    title=item.title,
                                    published_at=item.published_at,
                                    snippet="",
                                    text="",
                                )
                            else:
                                site_counts["failed"] += 1
                                if site_id == "cbr":
                                    logging.info("CBR item result: url=%s action=skipped reason=parse_failed", item.url)
                                continue
                        published_at = detail.published_at or item.published_at
                        if not published_at:
                            site_counts["filtered"] += 1
                            if site_id == "cbr":
                                logging.info("CBR item result: url=%s action=skipped reason=missing_date", item.url)
                            continue
                        if not in_date_range(published_at, start_date, end_date):
                            site_counts["filtered"] += 1
                            continue
                        combined_text = " ".join([detail.title, detail.snippet, detail.text])
                        matched = pre_detail_hits
                        if site_id == "cbr" and bank_id == "cbr_policy":
                            matched = list({*pre_detail_hits, *match_keywords_lower(combined_text, bank["variants"])})
                        elif filter_patterns:
                            matched = list({*pre_detail_hits, *find_variants(combined_text, filter_patterns)})
                            if not matched:
                                site_counts["filtered"] += 1
                                continue
                            if match_in and "text" not in match_in and find_variants(detail.text, filter_patterns):
                                match_in = "multi"
                            elif not match_in:
                                match_in = "text"
                        relevance_score = 0
                        if filter_patterns:
                            for variant, pattern in filter_patterns:
                                relevance_score += len(pattern.findall(combined_text))
                            logging.debug("Matched keywords for %s: %s", item.url, matched)
                        elif site_id == "cbr" and bank_id == "cbr_policy":
                            relevance_score = len(matched)
                        url = item.url
                        content = detail.text or detail.title
                        hash_value = content_hash(content)
                        if url in seen_urls or hash_value in seen_hashes:
                            site_counts["filtered"] += 1
                            if site_id == "cbr":
                                dup_key = url if url in seen_urls else hash_value
                                logging.info("CBR item result: url=%s action=skipped reason=dup key=%s", url, dup_key)
                            continue
                        record = {
                            "source_id": site_id,
                            "source_name": scraper.site_name,
                            "bank_id": bank_id or "",
                            "site": site_id,
                            "keyword": item.description if item.description else "",
                            "url": url,
                            "title": detail.title,
                            "published_at": to_iso(published_at),
                            "snippet": detail.snippet,
                            "text": detail.text,
                            "matched_bank": filter_label,
                            "matched_variant": "|".join(matched),
                            "matched_keywords": ",".join(matched),
                            "match_in": match_in,
                            "relevance_score": relevance_score,
                            "crawl_time": dt.datetime.utcnow().isoformat(timespec="seconds"),
                            "scraped_at": dt.datetime.utcnow().isoformat(timespec="seconds"),
                            "content_hash": hash_value,
                            "url_hash": content_hash(url),
                        }
                        all_records.append(record)
                        seen_urls.add(url)
                        seen_hashes.add(hash_value)
                        if site_id == "cbr":
                            logging.info("CBR item result: url=%s action=written reason=ok", url)
                            state_updates.append({"url": url, "content_hash": hash_value})
                        site_counts["written"] += 1
                    except Exception:
                        logging.exception("Failed to parse detail for %s", item.url)
                        site_counts["failed"] += 1
                        if site_id == "cbr":
                            logging.info("CBR item result: url=%s action=skipped reason=parse_failed", item.url)
                if site_id == "cbr" and bank_id == "cbr_policy":
                    if getattr(scraper, "source_type", "") == "xml":
                        logging.info("CBR XML matched %s items", cbr_matched_count)
                    logging.info("CBR list matched %s of %s items", cbr_matched_count, cbr_list_total)
                    for title, url, keywords in cbr_matched_samples[:20]:
                        logging.debug("CBR match sample: %s | %s | %s", title, url, ",".join(keywords))
            except Exception:
                logging.exception("Failed to parse list page %s", list_url)
                site_counts["failed"] += 1
        logging.info("Site %s summary: %s", site_id, site_counts)
        if state_updates and not args.dry_run:
            append_state_records(repo_root / "data" / "cbr_state.jsonl", state_updates)

    if not args.dry_run and all_records:
        append_records(output_csv, all_records)
        logging.info("Written %s records to %s", len(all_records), output_csv)
    elif args.dry_run:
        logging.info("Dry run completed")
    else:
        logging.info("No records to write")


if __name__ == "__main__":
    main()
