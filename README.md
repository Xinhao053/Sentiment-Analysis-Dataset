# Russia Bank News & Announcement Crawler (MVP)

Minimal MVP crawler for collecting Sberbank-related news and announcements from static sites.

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Run

```bash
python main.py --sites moex,cbr,banki --start 2024-01-10 --end 2024-01-11 --bank sberbank --out data/output.csv
```

### CBR historical coverage

When a longer date range is requested and `search_url` is configured for CBR, the scraper uses the CBR site search to fetch historical results and then pulls each detail page. This is intended for coverage beyond RSS limits and can be invoked as:

```bash
python main.py --sites cbr --start 2020-01-01 --end 2025-01-01 --bank cbr_policy --out data/cbr_policy_2020_2025.csv
```

### Dry run (only list URLs)

```bash
python main.py --sites moex,cbr --start 2024-01-10 --end 2024-01-11 --bank sberbank --dry-run
```

## Configuration

All settings live in `config/`.

- `config/banks.toml` defines bank keywords.
- `config/sites.toml` defines site URLs.
- `config/crawler.toml` defines default date range, output file, and crawler behavior.

### Expand date range
Update `start_date` and `end_date` in `config/crawler.toml`, or override via CLI:

```bash
python main.py --start 2024-01-01 --end 2024-01-31
```

### Switch bank
Add a bank entry to `config/banks.toml` and use `--bank <bank_id>`:

```bash
python main.py --bank sberbank
```
