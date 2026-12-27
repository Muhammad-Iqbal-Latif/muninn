from __future__ import annotations

import logging

import httpx

from job_hunter.models import JobPosting
from job_hunter.sources.base import JobSource, html_to_text

logger = logging.getLogger(__name__)
JOBICY_API_URL = "https://jobicy.com/api/jobs"

# Covers Worldwide cybersecurity + dedicated UK and US IT/Security feeds
JOBICY_QUERIES: tuple[dict[str, str | int], ...] = (
    {"count": 50, "tag": "security"},
    {"count": 50, "tag": "cybersecurity"},
    {"count": 50, "geo": "uk"},
    {"count": 50, "geo": "usa", "tag": "security"},
)


class JobicySource(JobSource):
    """Fetches worldwide, UK, and US remote security/IT jobs from Jobicy's unified API."""

    name = "jobicy"

    async def fetch(self, client: httpx.AsyncClient) -> list[JobPosting]:
        seen_ids: set[str] = set()
        postings: list[JobPosting] = []

        for params in JOBICY_QUERIES:
            try:
                resp = await client.get(JOBICY_API_URL, params=params)
                resp.raise_for_status()
                payload = resp.json()
            except Exception as exc:
                logger.warning("Jobicy query %s failed: %s", params, exc)
                continue

            for item in payload.get("jobs", []):
                ext_id = str(item.get("id", ""))
                url = str(item.get("url", "")).strip()
                if not ext_id or not url or ext_id in seen_ids:
                    continue
                seen_ids.add(ext_id)

                salary: str | None = None
                sal_min = item.get("annualSalaryMin") or item.get("salaryMin")
                sal_max = item.get("annualSalaryMax") or item.get("salaryMax")
                currency = item.get("salaryCurrency") or "USD"
                if sal_min or sal_max:
                    salary = f"{sal_min or '?'} - {sal_max or '?'} {currency}"

                raw_desc = str(item.get("jobDescription") or item.get("jobExcerpt") or "")
                industries = item.get("jobIndustry") or []
                if isinstance(industries, str):
                    industries = [industries]
                tag_val = str(params.get("tag") or params.get("geo") or "")

                postings.append(
                    JobPosting(
                        source=self.name,
                        external_id=ext_id,
                        title=html_to_text(str(item.get("jobTitle", "")), max_chars=200),
                        company=html_to_text(
                            str(item.get("companyName", "Unknown")), max_chars=150
                        ),
                        location=str(item.get("jobGeo") or "Anywhere").strip(),
                        url=url,
                        description=html_to_text(raw_desc),
                        salary=salary,
                        tags=[str(i) for i in industries if i] + ([tag_val] if tag_val else []),
                        is_remote=True,
                        published_at=item.get("pubDate"),
                    )
                )

        return postings
