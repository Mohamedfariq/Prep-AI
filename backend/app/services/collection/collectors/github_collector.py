import asyncio
import logging
import os
from typing import Any
import httpx

from app.services.collection.collectors.base import BaseCollector, CollectedPayload

logger = logging.getLogger("uvicorn")


class GitHubCollector(BaseCollector):
    """
    Collector for permitted GitHub repositories containing company-wise interview experiences,
    round breakdowns, and questions asked.
    Uses recursive Git Tree API and downloads markdown files directly.
    """

    def __init__(
        self,
        source_id: str = "github_interview_experiences",
        default_repo: str = "PRITI24/Interview-Experiences",
        default_branch: str = "master",
    ):
        self._source_id = source_id
        self.default_repo = default_repo
        self.default_branch = default_branch

    @property
    def source_id(self) -> str:
        return self._source_id

    async def collect(self, source_config: dict[str, Any] | None = None) -> list[CollectedPayload]:
        from app.config.settings import get_settings

        config = source_config or {}
        repo = config.get("repo") or self.default_repo
        branch = config.get("branch") or self.default_branch
        token = get_settings().github_token or os.getenv("GITHUB_TOKEN")

        headers = {
            "Accept": "application/vnd.github.v3+json",
            "User-Agent": "PrepAI-PlacementBot/1.0 (+http://localhost:5173/about)",
        }
        if token:
            headers["Authorization"] = f"token {token}"

        results: list[CollectedPayload] = []

        # 1. Fetch recursive file tree
        tree_url = f"https://api.github.com/repos/{repo}/git/trees/{branch}?recursive=1"
        async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
            try:
                resp = await client.get(tree_url, headers=headers)
                if resp.status_code == 200:
                    tree_data = resp.json().get("tree", [])
                    # Filter relevant interview experience and question markdown files
                    target_files = []
                    for item in tree_data:
                        path_str = item.get("path", "")
                        if not path_str.endswith(".md"):
                            continue
                        # Skip generic non-interview docs
                        if any(path_str.startswith(prefix) for prefix in [".", "CONTRIBUTING", "TEMPLATE", "LICENSE", "README"]):
                            continue

                        # If repo is specialized interview repository, accept all company markdown files
                        if "interview" in repo.lower() or "experiences" in repo.lower():
                            target_files.append(path_str)
                        # Otherwise check folder or path keywords
                        elif any(kw in path_str.lower() for kw in ["interview", "experience", "round", "question", "placement"]):
                            target_files.append(path_str)

                    logger.info(f"GitHubCollector found {len(target_files)} relevant files in {repo}")

                    # Download each file
                    for path in target_files:
                        parts = path.split("/")
                        company_hint = None
                        if "interview-experiences" in parts:
                            idx = parts.index("interview-experiences")
                            if idx + 1 < len(parts):
                                company_hint = parts[idx + 1]
                        elif "internship-experiences" in parts:
                            idx = parts.index("internship-experiences")
                            if idx + 1 < len(parts):
                                company_hint = parts[idx + 1]
                        elif "Placements" in parts:
                            idx = parts.index("Placements")
                            if idx + 1 < len(parts):
                                company_hint = parts[idx + 1]
                        elif "Experiences" in parts:
                            idx = parts.index("Experiences")
                            if idx + 1 < len(parts):
                                company_hint = parts[idx + 1].replace(".md", "").replace("-", " ")
                        elif len(parts) >= 2:
                            company_hint = parts[0]

                        # Detect role hint from filename
                        fname = parts[-1].lower()
                        if "swe" in fname or "sde" in fname or "software" in fname:
                            role_hint = "Software Development Engineer"
                        elif "research" in fname or "ml" in fname:
                            role_hint = "Research & Machine Learning Engineer"
                        elif "quant" in fname or "strat" in fname:
                            role_hint = "Quantitative Software Engineer"
                        elif "system" in fname or "hardware" in fname:
                            role_hint = "Systems & Hardware Engineer"
                        else:
                            role_hint = "Software Development Engineer"

                        raw_url = f"https://raw.githubusercontent.com/{repo}/{branch}/{path}"
                        try:
                            # Polite delay
                            await asyncio.sleep(0.12)
                            file_resp = await client.get(raw_url, headers=headers)
                            if file_resp.status_code == 200 and len(file_resp.text.strip()) > 30:
                                results.append(
                                    CollectedPayload(
                                        url=raw_url,
                                        raw_text=file_resp.text,
                                        raw_html=None,
                                        http_status=200,
                                        licence_note="Permitted Open-Source Interview Experience Repository",
                                        metadata={
                                            "repo": repo,
                                            "path": path,
                                            "company": company_hint,
                                            "role": role_hint,
                                        },
                                    )
                                )
                        except Exception as file_err:
                            logger.warning(f"Failed to fetch {raw_url}: {file_err}")

                elif resp.status_code == 403:
                    logger.warning(f"GitHub API rate limit exceeded or access denied for {repo}")
                else:
                    logger.warning(f"GitHub API returned {resp.status_code} for {tree_url}")
            except Exception as e:
                logger.error(f"GitHubCollector encountered error for {repo}: {e}")

        return results
