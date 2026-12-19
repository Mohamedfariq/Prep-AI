import asyncio
import logging
from typing import Any
import httpx

from app.services.collection.cleaner import TextCleaner
from app.services.collection.collectors.base import BaseCollector, CollectedPayload
from app.services.collection.robots_guard import RobotsGuard

logger = logging.getLogger("uvicorn")


class WebScraperCollector(BaseCollector):
    """
    Polite web collector for permitted recruitment and placement interview guides.
    Enforces robots.txt compliance and rate limiting.
    """

    def __init__(self, source_id: str = "web_interview_guides", urls: list[str] | None = None):
        self._source_id = source_id
        self.default_urls = urls or [
            "https://raw.githubusercontent.com/jwasham/coding-interview-university/main/README.md"
        ]
        self.robots_guard = RobotsGuard()

    @property
    def source_id(self) -> str:
        return self._source_id

    async def collect(self, source_config: dict[str, Any] | None = None) -> list[CollectedPayload]:
        config = source_config or {}
        urls = config.get("urls") or self.default_urls
        results: list[CollectedPayload] = []

        headers = {
            "User-Agent": self.robots_guard.user_agent,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        }

        async with httpx.AsyncClient(timeout=10.0, follow_redirects=True) as client:
            for url in urls:
                # 1. Robots.txt check
                allowed = await self.robots_guard.can_fetch(url)
                if not allowed:
                    logger.warning(f"Robots.txt prohibits scraping {url}. Skipping.")
                    continue

                try:
                    # 2. Polite fetch with small delay
                    await asyncio.sleep(1.0)
                    resp = await client.get(url, headers=headers)
                    if resp.status_code == 200:
                        raw_html = resp.text
                        clean_text = TextCleaner.extract_clean_text(raw_html)

                        results.append(
                            CollectedPayload(
                                url=url,
                                raw_text=clean_text,
                                raw_html=raw_html[:10000],  # truncated snapshot for audit
                                http_status=200,
                                licence_note="Permitted Public Placement Content",
                            )
                        )
                    else:
                        logger.warning(f"HTTP {resp.status_code} when fetching {url}")
                except Exception as e:
                    logger.error(f"Error scraping {url}: {e}")

        return results
