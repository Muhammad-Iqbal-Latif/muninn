from __future__ import annotations

import logging

import httpx

from job_hunter.models import JobPosting
from job_hunter.sources.base import JobSource, html_to_text

logger = logging.getLogger(__name__)
ADZUNA_API_BASE = "https://api.adzuna.com/v1/api/jobs"


class AdzunaSource(JobSource):
    """Fetches UK (gb) and US (us) IT/Cybersecurity jobs via the official Adzuna REST API."""

    name = "adzuna"

    def __init__(
        self,
        app_id: str,
        app_key: str,
        countries: list[str],
        queries: list[str],
    ) -> None:
        self.app_id = app_id
        self.app_key = app_key
        self.countries = countries
        self.queries = queries

    async def fetch(self, client: httpx.AsyncClient) -> list[JobPosting]:
        if not self.app_id or not self.app_key:
            return []

        seen_ids: set[str] = set()
        postings: list[JobPosting] = []

        for country in self.countries:
            for query in self.queries:
                url = f"{ADZUNA_API_BASE}/{country.lower()}/search/1"
                try:
                    resp = await client.get(
                        url,
                        params={
                            "app_id": self.app_id,
                            "app_key": self.app_key,
                            "what": query,
                            "results_per_page": 25,
                            "max_days_old": 7,
                            "sort_by": "date",
                        },
                    )
                    resp.raise_for_status()
                    results = resp.json().get("results", [])
                except Exception as exc:
                    logger.warning("Adzuna (%s, '%s') failed: %s", country, query, exc)
                    continue

                for item in results:
                    ext_id = f"{country}:{item.get('id', '')}"
                    job_url = str(item.get("redirect_url", "")).strip()
                    title = str(item.get("title", "")).strip()
                    if not title or not job_url or ext_id in seen_ids:
                        continue
                    seen_ids.add(ext_id)

                    loc = str((item.get("location") or {}).get("display_name") or country.upper())
                    company = str((item.get("company") or {}).get("display_name") or "Unknown")

                    salary: str | None = None
                    s_min = item.get("salary_min")
                    s_max = item.get("salary_max")
                    currency = "GBP" if country.lower() == "gb" else "USD"
                    if s_min or s_max:
                        salary = f"{int(s_min) if s_min else '?'} - {int(s_max) if s_max else '?'} {currency}"

                    postings.append(
                        JobPosting(
                            source=f"adzuna:{country.lower()}",
                            external_id=ext_id,
                            title=html_to_text(title, max_chars=200),
                            company=company,
                            location=loc,
                            url=job_url,
                            description=html_to_text(str(item.get("description", ""))),
                            salary=salary,
                            tags=[query, f"adzuna-{country.lower()}"],
                            is_remote="remote" in f"{title} {loc}".lower(),
                            published_at=item.get("created"),
                        )
                    )

        return postings
