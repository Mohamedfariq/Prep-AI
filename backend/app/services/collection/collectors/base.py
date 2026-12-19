from abc import ABC, abstractmethod
from typing import Any
from pydantic import BaseModel


class CollectedPayload(BaseModel):
    url: str
    raw_text: str
    raw_html: str | None = None
    http_status: int = 200
    licence_note: str = "Permitted / Fair Use"
    metadata: dict[str, Any] = {}


class BaseCollector(ABC):
    """
    Standard interface for all data collectors.
    Each collector produces one or more CollectedPayload items.
    """

    @property
    @abstractmethod
    def source_id(self) -> str:
        """Unique identifier matching source_registry.id"""
        pass

    @abstractmethod
    async def collect(self, source_config: dict[str, Any] | None = None) -> list[CollectedPayload]:
        """Fetch and return collected raw payloads."""
        pass
