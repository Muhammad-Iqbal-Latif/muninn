from __future__ import annotations

import logging

import httpx

from job_hunter.models import JobPosting
from job_hunter.sources.base import JobSource, html_to_text

logger = logging.getLogger(__name__)
JSEARCH_API_URL = "https://jsearch.p.rapidapi.com/search"


class JSearchSource(JobSource):
    """Fetches Islamabad + Remote jobs via RapidAPI JSearch (Google Jobs aggregator)."""

    name = "jsearch"

    def __init__(self, api_key: str, queries: list[str]) -> None:
        self.api_key = api_key
        self.queries = queries

    async def fetch(self, client: httpx.AsyncClient) -> list[JobPosting]:
        if not self.api_key:
            return []

        headers = {
            "X-RapidAPI-Key": self.api_key,
            "X-RapidAPI-Host": "jsearch.p.rapidapi.com",
        }
        seen_ids: set[str] = set()
        postings: list[JobPosting] = []

        for query in self.queries:
            try:
                resp = await client.get(
                    JSEARCH_API_URL,
                    headers=headers,
                    params={
                        "query": query,
                        "page": "1",
                        "num_pages": "1",
                        "date_posted": "3days",
                    },
                )
                resp.raise_for_status()
                payload = resp.json()
            except Exception as exc:
                logger.warning("JSearch query '%s' failed: %s", query, exc)
                continue

            for item in payload.get("data", []):
                job_id = str(item.get("job_id", ""))
                url = str(item.get("job_apply_link") or item.get("job_google_link") or "").strip()
                if not job_id or not url or job_id in seen_ids:
                    continue
                seen_ids.add(job_id)

                city = item.get("job_city") or ""
                country = item.get("job_country") or ""
                is_remote = bool(item.get("job_is_remote", False))
                loc_parts = [p for p in (city, country) if p]
                location = ", ".join(loc_parts) if loc_parts else ("Remote" if is_remote else "Unknown")
                if is_remote and "remote" not in location.lower():
                    location = f"Remote ({location})"

                salary: str | None = None
                sal_min = item.get("job_min_salary")
                sal_max = item.get("job_max_salary")
                sal_curr = item.get("job_salary_currency") or ""
                if sal_min or sal_max:
                    salary = f"{sal_min or '?'} - {sal_max or '?'} {sal_curr}".strip()

                postings.append(
                    JobPosting(
                        source=self.name,
                        external_id=job_id,
                        title=str(item.get("job_title", "")).strip(),
                        company=str(item.get("employer_name", "Unknown")).strip(),
                        location=location,
                        url=url,
                        description=html_to_text(str(item.get("job_description", ""))),
                        salary=salary,
                        tags=[query],
                        is_remote=is_remote,
                        published_at=item.get("job_posted_at_datetime_utc"),
                    )
                )

        return postings
