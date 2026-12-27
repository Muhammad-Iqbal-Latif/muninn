from __future__ import annotations

import httpx

from job_hunter.models import JobPosting
from job_hunter.sources.base import JobSource, html_to_text

REMOTIVE_API_URL = "https://remotive.com/api/remote-jobs"
SEARCH_TERMS = ("security", "cybersecurity")


class RemotiveSource(JobSource):
    """Fetches remote security jobs from the public Remotive JSON API."""

    name = "remotive"

    async def fetch(self, client: httpx.AsyncClient) -> list[JobPosting]:
        seen_ids: set[str] = set()
        postings: list[JobPosting] = []

        for term in SEARCH_TERMS:
            resp = await client.get(REMOTIVE_API_URL, params={"search": term, "limit": 50})
            resp.raise_for_status()
            payload = resp.json()

            for item in payload.get("jobs", []):
                ext_id = str(item.get("id", ""))
                url = str(item.get("url", "")).strip()
                if not ext_id or not url or ext_id in seen_ids:
                    continue
                seen_ids.add(ext_id)

                location = str(item.get("candidate_required_location") or "Worldwide").strip()
                tags = [str(t) for t in (item.get("tags") or []) if t]
                if item.get("category"):
                    tags.append(str(item["category"]))

                postings.append(
                    JobPosting(
                        source=self.name,
                        external_id=ext_id,
                        title=str(item.get("title", "")).strip(),
                        company=str(item.get("company_name", "Unknown")).strip(),
                        location=location,
                        url=url,
                        description=html_to_text(str(item.get("description", ""))),
                        salary=(str(item.get("salary", "")).strip() or None),
                        tags=tags,
                        is_remote=True,
                        published_at=item.get("publication_date"),
                    )
                )

        return postings
