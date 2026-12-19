import csv
import io
from typing import Any

from app.services.collection.collectors.base import BaseCollector, CollectedPayload
from app.services.collection.pii_scrubber import scrub_pii


class CSVPlacementCollector(BaseCollector):
    """
    Collector for College Senior Placement Feedback (Google Forms / CSV exports).
    High reliability source (s_src = 1.0) with direct placement debriefs.
    """

    def __init__(self, source_id: str = "college_placement_drive_seniors"):
        self._source_id = source_id

    @property
    def source_id(self) -> str:
        return self._source_id

    async def collect(self, source_config: dict[str, Any] | None = None) -> list[CollectedPayload]:
        # Typically called with csv_content or file_path in source_config
        config = source_config or {}
        csv_text = config.get("csv_content", "")
        file_path = config.get("file_path")

        if file_path and not csv_text:
            try:
                with open(file_path, "r", encoding="utf-8", errors="replace") as f:
                    csv_text = f.read()
            except Exception:
                return []

        if not csv_text:
            return []

        return self.parse_csv_content(csv_text, filename=config.get("filename", "placement_feedback.csv"))

    def parse_csv_content(self, csv_text: str, filename: str = "placement_feedback.csv") -> list[CollectedPayload]:
        results: list[CollectedPayload] = []
        reader = csv.DictReader(io.StringIO(csv_text))

        for idx, row in enumerate(reader):
            # Combine row fields into structured text representation
            raw_lines = []
            for key, val in row.items():
                if val and val.strip():
                    raw_lines.append(f"{key.strip()}: {val.strip()}")

            entry_text = "\n".join(raw_lines)
            # Apply PII scrubbing
            sanitized_text = scrub_pii(entry_text)

            results.append(
                CollectedPayload(
                    url=f"internal://college-feedback/{filename}#row={idx+1}",
                    raw_text=sanitized_text,
                    raw_html=None,
                    http_status=200,
                    licence_note="Verified College Senior Placement Feedback",
                    metadata=dict(row),
                )
            )

        return results
