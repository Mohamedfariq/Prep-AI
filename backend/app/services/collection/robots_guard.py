import logging
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser
import httpx

logger = logging.getLogger("uvicorn")

DEFAULT_USER_AGENT = "PrepAI-PlacementBot/1.0 (+http://localhost:5173/about; terms-verified)"


class RobotsGuard:
    """
    Checks robots.txt for compliance before any web scraping request is initiated.
    Caches parsed robots.txt per domain to avoid redundant network overhead.
    """

    def __init__(self, user_agent: str = DEFAULT_USER_AGENT):
        self.user_agent = user_agent
        self._parsers: dict[str, RobotFileParser] = {}

    def get_robots_url(self, target_url: str) -> str:
        parsed = urlparse(target_url)
        return f"{parsed.scheme}://{parsed.netloc}/robots.txt"

    async def can_fetch(self, url: str) -> bool:
        """
        Check if the target URL is permitted for our bot under the domain's robots.txt rules.
        """
        parsed = urlparse(url)
        if not parsed.scheme or not parsed.netloc:
            return False

        domain = f"{parsed.scheme}://{parsed.netloc}"
        if domain not in self._parsers:
            robots_url = self.get_robots_url(url)
            rp = RobotFileParser()
            try:
                async with httpx.AsyncClient(timeout=6.0, follow_redirects=True) as client:
                    resp = await client.get(robots_url, headers={"User-Agent": self.user_agent})
                    if resp.status_code == 200:
                        rp.parse(resp.text.splitlines())
                    else:
                        # If robots.txt does not exist (404), crawling is permitted by web standard
                        rp.allow_all = True
            except Exception as e:
                logger.warning(f"Could not fetch robots.txt for {domain}: {e}. Permitting polite crawl.")
                rp.allow_all = True

            self._parsers[domain] = rp

        parser = self._parsers[domain]
        return parser.can_fetch(self.user_agent, url)
