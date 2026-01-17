import logging
import time
from dataclasses import dataclass
from urllib.parse import urlparse

import requests


RETRY_STATUSES = {403, 429, 500, 502, 503, 504}


@dataclass
class RateLimiter:
    rps: float

    def __post_init__(self) -> None:
        self._last_request: dict[str, float] = {}

    def wait(self, url: str) -> None:
        if self.rps <= 0:
            return
        parsed = urlparse(url)
        key = parsed.netloc
        now = time.time()
        last = self._last_request.get(key)
        min_interval = 1.0 / self.rps
        if last is not None:
            elapsed = now - last
            if elapsed < min_interval:
                time.sleep(min_interval - elapsed)
        self._last_request[key] = time.time()


def get_with_retries(url: str, session: requests.Session, rate_limiter: RateLimiter, user_agent: str, timeout: int) -> requests.Response | None:
    backoff = 1.0
    for attempt in range(1, 4):
        rate_limiter.wait(url)
        try:
            response = session.get(url, headers={"User-Agent": user_agent}, timeout=timeout)
        except requests.RequestException as exc:
            logging.warning("Request failed for %s (attempt %s): %s", url, attempt, exc)
            time.sleep(backoff)
            backoff *= 2
            continue
        if response.status_code in RETRY_STATUSES:
            logging.warning("Retrying %s due to status %s (attempt %s)", url, response.status_code, attempt)
            time.sleep(backoff)
            backoff *= 2
            continue
        return response
    logging.error("Failed to fetch %s after retries", url)
    return None
