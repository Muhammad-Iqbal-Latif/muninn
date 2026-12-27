from __future__ import annotations

import asyncio
import logging

import httpx

from job_hunter.models import JobPosting
from job_hunter.prefilter import is_cyber_title
from job_hunter.sources.base import JobSource, html_to_text

logger = logging.getLogger(__name__)
SMARTRECRUITERS_API_BASE = "https://api.smartrecruiters.com/v1/companies"


class SmartRecruitersSource(JobSource):
    """Fetches direct official postings from UK/Global SmartRecruiters company boards."""

    name = "smartrecruiters"

    def __init__(self, company_slugs: list[str], max_detail_fetches: int = 15) -> None:
        self.company_slugs = company_slugs
        self.max_detail_fetches = max_detail_fetches

    async def _fetch_company(self, client: httpx.AsyncClient, slug: str) -> list[JobPosting]:
        try:
            resp = await client.get(
                f"{SMARTRECRUITERS_API_BASE}/{slug}/postings",
                params={"limit": 100},
            )
            resp.raise_for_status()
            items = resp.json().get("content", [])
        except Exception as exc:
            logger.warning("SmartRecruiters company '%s' failed: %s", slug, exc)
            return []

        cyber_items = [it for it in items if is_cyber_title(str(it.get("name", "")))]
        sem = asyncio.Semaphore(5)

        async def _build_posting(item: dict) -> JobPosting | None:
            job_id = str(item.get("id", "")).strip()
            title = str(item.get("name", "")).strip()
            if not job_id or not title:
                return None

            posting_url = f"https://jobs.smartrecruiters.com/{slug}/{job_id}"
            loc = item.get("location") or {}
            loc_parts = [str(p) for p in (loc.get("city"), loc.get("country")) if p]
            is_remote = bool(loc.get("remote", False))
            location = ", ".join(loc_parts) if loc_parts else ("Remote" if is_remote else "Unknown")
            if is_remote and "remote" not in location.lower():
                location = f"Remote ({location})"

            description = ""
            async with sem:
                try:
                    dresp = await client.get(f"{SMARTRECRUITERS_API_BASE}/{slug}/postings/{job_id}")
                    if dresp.status_code == 200:
                        detail = dresp.json()
                        posting_url = str(detail.get("postingUrl") or posting_url).strip()
                        sections = (detail.get("jobAd") or {}).get("sections") or {}
                        parts = [
                            str(sec.get("text", ""))
                            for sec in sections.values()
                            if isinstance(sec, dict) and sec.get("text")
                        ]
                        description = html_to_text("\n".join(parts))
                except Exception:
                    pass

            dept = str((item.get("department") or {}).get("label") or "")
            return JobPosting(
                source=f"smartrecruiters:{slug}",
                external_id=job_id,
                title=title,
                company=str((item.get("company") or {}).get("name") or slug),
                location=location,
                url=posting_url,
                description=description,
                tags=[t for t in (dept, "smartrecruiters", slug) if t],
                is_remote=is_remote,
                published_at=item.get("releasedDate"),
            )

        results = await asyncio.gather(
            *(_build_posting(it) for it in cyber_items[: self.max_detail_fetches])
        )
        return [job for job in results if job is not None]

    async def fetch(self, client: httpx.AsyncClient) -> list[JobPosting]:
        if not self.company_slugs:
            return []
        batches = await asyncio.gather(*(self._fetch_company(client, s) for s in self.company_slugs))
        return [job for batch in batches for job in batch]
