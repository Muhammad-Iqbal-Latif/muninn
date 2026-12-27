from __future__ import annotations

import asyncio
import logging

import httpx

from job_hunter.models import JobPosting
from job_hunter.prefilter import is_cyber_title
from job_hunter.sources.base import JobSource, html_to_text

logger = logging.getLogger(__name__)
LEVER_API_BASE = "https://api.lever.co/v0/postings"


class LeverSource(JobSource):
    """Fetches direct official job postings from Lever public company boards."""

    name = "lever"

    def __init__(self, board_slugs: list[str]) -> None:
        self.board_slugs = board_slugs

    async def _fetch_board(self, client: httpx.AsyncClient, slug: str) -> list[JobPosting]:
        url = f"{LEVER_API_BASE}/{slug}"
        try:
            resp = await client.get(url, params={"mode": "json"})
            resp.raise_for_status()
            items = resp.json()
            if not isinstance(items, list):
                return []
        except Exception as exc:
            logger.warning("Lever board '%s' failed: %s", slug, exc)
            return []

        postings: list[JobPosting] = []
        company = slug.replace("-", " ").title()

        for item in items:
            title = str(item.get("text", "")).strip()
            job_url = str(item.get("hostedUrl") or item.get("applyUrl") or "").strip()
            if not title or not job_url or not is_cyber_title(title):
                continue

            cats = item.get("categories") or {}
            location = str(cats.get("location") or "Remote").strip()
            workplace = str(item.get("workplaceType") or "").lower()
            is_remote = workplace == "remote" or "remote" in location.lower()
            if is_remote and "remote" not in location.lower():
                location = f"Remote ({location})"

            desc_parts = [str(item.get("descriptionPlain") or item.get("description") or "")]
            for lst in item.get("lists") or []:
                desc_parts.append(str(lst.get("text", "")))
                desc_parts.append(str(lst.get("content", "")))
            description = html_to_text("\n".join(desc_parts))

            tags = [str(v) for v in (cats.get("team"), cats.get("department"), "lever", slug) if v]
            postings.append(
                JobPosting(
                    source=f"lever:{slug}",
                    external_id=str(item.get("id") or job_url),
                    title=title,
                    company=company,
                    location=location,
                    url=job_url,
                    description=description,
                    tags=tags,
                    is_remote=is_remote,
                    published_at=str(item.get("createdAt", "")) or None,
                )
            )

        return postings

    async def fetch(self, client: httpx.AsyncClient) -> list[JobPosting]:
        if not self.board_slugs:
            return []
        batches = await asyncio.gather(*(self._fetch_board(client, s) for s in self.board_slugs))
        return [job for batch in batches for job in batch]
