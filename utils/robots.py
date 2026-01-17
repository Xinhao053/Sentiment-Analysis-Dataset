import logging
import time
from urllib import robotparser
from urllib.parse import urlparse

import requests


class RobotsCache:
    def __init__(self, user_agent: str, timeout: int = 10):
        self.user_agent = user_agent
        self.timeout = timeout
        self._parsers: dict[str, robotparser.RobotFileParser] = {}

    def can_fetch(self, url: str) -> bool:
        parsed = urlparse(url)
        base = f"{parsed.scheme}://{parsed.netloc}"
        parser = self._parsers.get(base)
        if parser is None:
            parser = robotparser.RobotFileParser()
            parser.set_url(f"{base}/robots.txt")
            try:
                response = requests.get(parser.url, headers={"User-Agent": self.user_agent}, timeout=self.timeout)
                if response.status_code == 200:
                    parser.parse(response.text.splitlines())
                else:
                    parser.allow_all = True
            except requests.RequestException as exc:
                logging.warning("Failed to fetch robots.txt for %s: %s", base, exc)
                parser.allow_all = True
            self._parsers[base] = parser
            time.sleep(0.5)
        return parser.can_fetch(self.user_agent, url)
