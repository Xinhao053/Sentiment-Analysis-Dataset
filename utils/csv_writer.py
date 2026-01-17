import csv
from pathlib import Path
from typing import Iterable


FIELDS = [
    "source_id",
    "source_name",
    "bank_id",
    "site",
    "keyword",
    "url",
    "title",
    "published_at",
    "snippet",
    "text",
    "matched_bank",
    "matched_variant",
    "matched_keywords",
    "match_in",
    "relevance_score",
    "crawl_time",
    "scraped_at",
    "content_hash",
    "url_hash",
]


def load_existing(path: Path) -> tuple[set[str], set[str]]:
    seen_urls: set[str] = set()
    seen_hashes: set[str] = set()
    if not path.exists():
        return seen_urls, seen_hashes
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            url = row.get("url")
            content_hash = row.get("content_hash")
            if url:
                seen_urls.add(url)
            if content_hash:
                seen_hashes.add(content_hash)
    return seen_urls, seen_hashes


def append_records(path: Path, records: Iterable[dict]) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    is_new = not path.exists()
    with path.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        if is_new:
            writer.writeheader()
        count = 0
        for record in records:
            writer.writerow(record)
            count += 1
    return count
