import json
from pathlib import Path
from typing import Iterable


def load_state(path: Path) -> tuple[set[str], set[str]]:
    urls: set[str] = set()
    hashes: set[str] = set()
    if not path.exists():
        return urls, hashes
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                continue
            url = payload.get("url")
            content_hash = payload.get("content_hash")
            if url:
                urls.add(url)
            if content_hash:
                hashes.add(content_hash)
    return urls, hashes


def append_state_records(path: Path, records: Iterable[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
