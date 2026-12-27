from __future__ import annotations

import logging

import httpx

from job_hunter.models import JobPosting
from job_hunter.sources.base import JobSource, html_to_text

logger = logging.getLogger(__name__)
REED_API_URL = "https://www.reed.co.uk/api/1.0/search"


class ReedSource(JobSource):
    """Fetches live UK IT & Cybersecurity listings via the official Reed.co.uk Jobseeker API."""

    name = "reed"

    def __init__(self, api_key: str, queries: list[str]) -> None:
        self.api_key = api_key
        self.queries = queries

    async def fetch(self, client: httpx.AsyncClient) -> list[JobPosting]:
        if not self.api_key:
            return []

        seen_ids: set[str] = set()
        postings: list[JobPosting] = []

        for query in self.queries:
            try:
                resp = await client.get(
                    REED_API_URL,
                    auth=(self.api_key, ""),
                    params={"keywords": query, "resultsToTake": 25},
                )
                resp.raise_for_status()
                results = resp.json().get("results", [])
            except Exception as exc:
                logger.warning("Reed UK query '%s' failed: %s", query, exc)
                continue

            for item in results:
                job_id = str(item.get("jobId", ""))
                job_url = str(item.get("jobUrl", "")).strip()
                title = str(item.get("jobTitle", "")).strip()
                if not job_id or not job_url or not title or job_id in seen_ids:
                    continue
                seen_ids.add(job_id)

                salary: str | None = None
                s_min = item.get("minimumSalary")
                s_max = item.get("maximumSalary")
                currency = item.get("currency") or "GBP"
                if s_min or s_max:
                    salary = f"{s_min or '?'} - {s_max or '?'} {currency}"

                loc = str(item.get("locationName") or "United Kingdom").strip()
                postings.append(
                    JobPosting(
                        source=self.name,
                        external_id=job_id,
                        title=title,
                        company=str(item.get("employerName") or "Unknown").strip(),
                        location=f"{loc}, UK" if "uk" not in loc.lower() else loc,
                        url=job_url,
                        description=html_to_text(str(item.get("jobDescription", ""))),
                        salary=salary,
                        tags=[query, "uk", "reed"],
                        is_remote="remote" in f"{title} {loc}".lower(),
                        published_at=item.get("date"),
                    )
                )

        return postings
