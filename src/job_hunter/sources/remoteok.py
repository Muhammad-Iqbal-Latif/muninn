from __future__ import annotations

import httpx

from job_hunter.models import JobPosting
from job_hunter.sources.base import JobSource, html_to_text

REMOTEOK_API_URL = "https://remoteok.com/api"


class RemoteOKSource(JobSource):
    """Fetches remote tech & security jobs from RemoteOK's public JSON feed."""

    name = "remoteok"

    async def fetch(self, client: httpx.AsyncClient) -> list[JobPosting]:
        resp = await client.get(
            REMOTEOK_API_URL,
            headers={"Accept": "application/json"},
        )
        resp.raise_for_status()
        payload = resp.json()
        if not isinstance(payload, list):
            return []

        postings: list[JobPosting] = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            position = str(item.get("position", "")).strip()
            url = str(item.get("url") or item.get("apply_url") or "").strip()
            if not position or not url:
                continue

            salary: str | None = None
            sal_min = item.get("salary_min")
            sal_max = item.get("salary_max")
            if sal_min or sal_max:
                salary = f"${sal_min or '?'} - ${sal_max or '?'}"

            postings.append(
                JobPosting(
                    source=self.name,
                    external_id=str(item.get("id") or item.get("slug") or url),
                    title=position,
                    company=str(item.get("company", "Unknown")).strip(),
                    location=str(item.get("location") or "Worldwide").strip(),
                    url=url,
                    description=html_to_text(str(item.get("description", ""))),
                    salary=salary,
                    tags=[str(t) for t in (item.get("tags") or []) if t],
                    is_remote=True,
                    published_at=item.get("date"),
                )
            )

        return postings
