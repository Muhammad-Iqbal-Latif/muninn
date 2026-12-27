from __future__ import annotations

import httpx

from job_hunter.models import JobPosting
from job_hunter.sources.base import JobSource, html_to_text

WORKINGNOMADS_API_URL = "https://www.workingnomads.com/api/exposed_jobs/"


class WorkingNomadsSource(JobSource):
    """Fetches US, UK, EMEA, and global remote IT/security jobs from Working Nomads."""

    name = "workingnomads"

    async def fetch(self, client: httpx.AsyncClient) -> list[JobPosting]:
        resp = await client.get(WORKINGNOMADS_API_URL)
        resp.raise_for_status()
        payload = resp.json()
        if not isinstance(payload, list):
            return []

        postings: list[JobPosting] = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            url = str(item.get("url", "")).strip()
            title = str(item.get("title", "")).strip()
            if not url or not title:
                continue

            raw_tags = item.get("tags") or ""
            tags = [t.strip() for t in raw_tags.split(",") if t.strip()] if isinstance(raw_tags, str) else []
            category = str(item.get("category_name") or "").strip()
            if category:
                tags.append(category)

            postings.append(
                JobPosting(
                    source=self.name,
                    external_id=url,
                    title=title,
                    company=str(item.get("company_name") or "Unknown").strip(),
                    location=str(item.get("location") or "Worldwide Remote").strip(),
                    url=url,
                    description=html_to_text(str(item.get("description", ""))),
                    tags=tags,
                    is_remote=True,
                    published_at=str(item.get("pub_date", "")) or None,
                )
            )

        return postings
