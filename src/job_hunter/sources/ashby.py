from __future__ import annotations

import asyncio
import logging

import httpx

from job_hunter.models import JobPosting
from job_hunter.sources.base import JobSource, html_to_text

logger = logging.getLogger(__name__)
ASHBY_API_BASE = "https://api.ashbyhq.com/posting-api/job-board"


class AshbySource(JobSource):
    """Fetches direct official postings + salaries from modern US/UK cybersecurity Ashby boards."""

    name = "ashby"

    def __init__(self, board_slugs: list[str]) -> None:
        self.board_slugs = board_slugs

    async def _fetch_board(self, client: httpx.AsyncClient, slug: str) -> list[JobPosting]:
        url = f"{ASHBY_API_BASE}/{slug}"
        try:
            resp = await client.get(url, params={"includeCompensation": "true"})
            resp.raise_for_status()
            payload = resp.json()
        except Exception as exc:
            logger.warning("Ashby board '%s' failed: %s", slug, exc)
            return []

        postings: list[JobPosting] = []
        company = slug.replace("-", " ").title()

        for item in payload.get("jobs", []):
            title = str(item.get("title", "")).strip()
            job_url = str(item.get("jobUrl") or item.get("applyUrl") or "").strip()
            if not title or not job_url:
                continue

            location = str(item.get("location") or "").strip()
            is_remote = bool(item.get("isRemote", False))
            if is_remote and location and "remote" not in location.lower():
                location = f"Remote ({location})"
            elif not location:
                location = "Remote" if is_remote else "Unknown"

            salary: str | None = None
            comp = item.get("compensation") or {}
            if isinstance(comp, dict) and comp.get("compensationTierSummary"):
                salary = str(comp["compensationTierSummary"]).strip()

            raw_desc = str(item.get("descriptionPlain") or item.get("descriptionHtml") or "")
            tags = [t for t in (item.get("department"), item.get("team"), "ashby", slug) if t]

            postings.append(
                JobPosting(
                    source=f"ashby:{slug}",
                    external_id=str(item.get("id") or job_url),
                    title=title,
                    company=company,
                    location=location,
                    url=job_url,
                    description=html_to_text(raw_desc),
                    salary=salary,
                    tags=[str(t) for t in tags],
                    is_remote=is_remote or "remote" in location.lower(),
                    published_at=item.get("publishedAt"),
                )
            )

        return postings

    async def fetch(self, client: httpx.AsyncClient) -> list[JobPosting]:
        if not self.board_slugs:
            return []
        batches = await asyncio.gather(*(self._fetch_board(client, s) for s in self.board_slugs))
        return [job for batch in batches for job in batch]
