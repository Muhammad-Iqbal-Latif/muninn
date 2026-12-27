from __future__ import annotations

import httpx

from job_hunter.models import JobPosting
from job_hunter.sources.base import JobSource, html_to_text

ARBEITNOW_API_URL = "https://www.arbeitnow.com/api/job-board-api"


class ArbeitnowSource(JobSource):
    """Fetches jobs from the public Arbeitnow Job Board API."""

    name = "arbeitnow"

    async def fetch(self, client: httpx.AsyncClient) -> list[JobPosting]:
        postings: list[JobPosting] = []
        seen_slugs: set[str] = set()

        for page in (1, 2):
            resp = await client.get(ARBEITNOW_API_URL, params={"page": page})
            resp.raise_for_status()
            payload = resp.json()

            items = payload.get("data", [])
            if not items:
                break

            for item in items:
                slug = str(item.get("slug", ""))
                url = str(item.get("url", "")).strip()
                if not slug or not url or slug in seen_slugs:
                    continue
                seen_slugs.add(slug)

                is_remote = bool(item.get("remote", False))
                raw_location = str(item.get("location") or "").strip()
                location = (
                    f"Remote ({raw_location})"
                    if is_remote and raw_location
                    else ("Remote" if is_remote else raw_location or "Unknown")
                )

                postings.append(
                    JobPosting(
                        source=self.name,
                        external_id=slug,
                        title=str(item.get("title", "")).strip(),
                        company=str(item.get("company_name", "Unknown")).strip(),
                        location=location,
                        url=url,
                        description=html_to_text(str(item.get("description", ""))),
                        tags=[str(t) for t in (item.get("tags") or []) if t],
                        is_remote=is_remote,
                        published_at=str(item.get("created_at", "")) or None,
                    )
                )

        return postings
