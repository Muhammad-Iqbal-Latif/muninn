from __future__ import annotations

import httpx

from job_hunter.models import JobPosting
from job_hunter.sources.base import JobSource, html_to_text

HIMALAYAS_API_URL = "https://himalayas.app/jobs/api"


class HimalayasSource(JobSource):
    """Fetches remote jobs with explicit location restrictions from Himalayas API."""

    name = "himalayas"

    async def fetch(self, client: httpx.AsyncClient) -> list[JobPosting]:
        postings: list[JobPosting] = []
        seen_guids: set[str] = set()

        for offset in (0, 50):
            resp = await client.get(HIMALAYAS_API_URL, params={"limit": 50, "offset": offset})
            resp.raise_for_status()
            payload = resp.json()

            jobs = payload.get("jobs", [])
            if not jobs:
                break

            for item in jobs:
                guid = str(item.get("guid") or item.get("applicationLink") or "")
                url = str(item.get("applicationLink") or item.get("guid") or "").strip()
                if not guid or not url or guid in seen_guids:
                    continue
                seen_guids.add(guid)

                restrictions = [str(r) for r in (item.get("locationRestrictions") or []) if r]
                location = ", ".join(restrictions) if restrictions else "Worldwide"

                salary: str | None = None
                sal_min = item.get("minSalary")
                sal_max = item.get("maxSalary")
                currency = item.get("currency") or "USD"
                if sal_min or sal_max:
                    salary = f"{sal_min or '?'} - {sal_max or '?'} {currency}"

                raw_desc = str(item.get("description") or item.get("excerpt") or "")
                categories = [str(c) for c in (item.get("categories") or []) if c]

                postings.append(
                    JobPosting(
                        source=self.name,
                        external_id=guid,
                        title=str(item.get("title", "")).strip(),
                        company=str(item.get("companyName", "Unknown")).strip(),
                        location=location,
                        url=url,
                        description=html_to_text(raw_desc),
                        salary=salary,
                        tags=categories,
                        is_remote=True,
                        published_at=str(item.get("pubDate", "")) or None,
                    )
                )

        return postings
