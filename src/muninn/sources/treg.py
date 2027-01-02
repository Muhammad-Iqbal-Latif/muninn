from __future__ import annotations

import logging
from typing import Any

import httpx

from muninn.models import JobPosting
from muninn.sources.base import JobSource, html_to_text

logger = logging.getLogger(__name__)

TREG_CALL_BASE = "https://treg.to/call"
TREG_LINKEDIN_TOOL = "crawl4ai.linkedin.search.jobs:free"
TREG_GLASSDOOR_TOOL = "crawl4ai.glassdoor.search.jobs:free"
TREG_INDEED_TOOL = "crawl4ai.indeed.search.jobs:free"

# Default query plan: 10 free calls per refresh (24 refreshes/day @ 60m cooldown = 240/350 daily free calls)
DEFAULT_LINKEDIN_QUERIES: tuple[dict[str, Any], ...] = (
    {"query": "cyber security", "location": "Islamabad", "posted": "week", "limit": 25},
    {"query": "SOC analyst", "location": "Islamabad", "posted": "week", "limit": 25},
    {"query": "penetration tester", "location": "Pakistan", "posted": "week", "limit": 25},
    {"query": "cybersecurity intern", "location": "Pakistan", "posted": "month", "limit": 25},
    {"query": "junior cybersecurity", "location": "Remote", "posted": "week", "limit": 25},
    {"query": "application security intern", "location": "Remote", "posted": "week", "limit": 25},
)

DEFAULT_GLASSDOOR_QUERIES: tuple[dict[str, Any], ...] = (
    {"query": "cybersecurity", "remote": True, "limit": 25},
    {"query": "penetration tester", "remote": True, "limit": 25},
)

DEFAULT_INDEED_QUERIES: tuple[dict[str, Any], ...] = (
    {"query": "junior cybersecurity", "location": "Remote", "limit": 25},
    {"query": "SOC analyst", "location": "Remote", "limit": 25},
)


def _normalize_row(tool_name: str, row: dict[str, Any], default_remote: bool) -> JobPosting | None:
    title = str(row.get("title") or "").strip()
    url = str(row.get("url") or row.get("link") or "").strip()
    if not title or not url:
        return None

    company = str(row.get("company") or row.get("employer") or "Unknown").strip()
    location = str(row.get("location") or ("Remote" if default_remote else "Unknown")).strip()

    is_remote_raw = row.get("remote")
    is_remote = bool(is_remote_raw) if is_remote_raw is not None else (
        default_remote or "remote" in location.lower() or "remote" in title.lower()
    )

    desc_raw = str(row.get("description") or row.get("snippet") or "")
    extra_meta: list[str] = []
    if row.get("seniority"):
        extra_meta.append(f"Seniority: {row['seniority']}")
    if row.get("employment_type"):
        extra_meta.append(f"Type: {row['employment_type']}")
    if row.get("industries"):
        extra_meta.append(f"Industry: {row['industries']}")
    if extra_meta:
        desc_raw = " | ".join(extra_meta) + "\n\n" + desc_raw

    salary = str(row.get("salary") or "").strip() or None
    ext_id = str(row.get("job_id") or row.get("jobkey") or url)
    published = str(row.get("posted_on") or row.get("published") or row.get("posted") or "") or None

    tags = ["treg", tool_name]
    if row.get("seniority"):
        tags.append(str(row["seniority"]))

    return JobPosting(
        source=f"treg:{tool_name}",
        external_id=ext_id,
        title=title,
        company=company,
        location=location,
        url=url,
        description=html_to_text(desc_raw),
        salary=salary,
        tags=tags,
        is_remote=is_remote,
        published_at=published,
    )


class TregSource(JobSource):
    """Fetches LinkedIn (Islamabad/Pakistan + Remote), Glassdoor, and Indeed via Treg :free API."""

    name = "treg"

    def __init__(
        self,
        token: str,
        *,
        linkedin_queries: tuple[dict[str, Any], ...] = DEFAULT_LINKEDIN_QUERIES,
        glassdoor_queries: tuple[dict[str, Any], ...] = DEFAULT_GLASSDOOR_QUERIES,
        indeed_queries: tuple[dict[str, Any], ...] = DEFAULT_INDEED_QUERIES,
    ) -> None:
        self.token = token
        self.linkedin_queries = linkedin_queries
        self.glassdoor_queries = glassdoor_queries
        self.indeed_queries = indeed_queries

    async def _call_tool(
        self,
        client: httpx.AsyncClient,
        tool_id: str,
        short_name: str,
        body: dict[str, Any],
        default_remote: bool,
    ) -> list[JobPosting]:
        if not tool_id.endswith(":free"):
            raise ValueError(f"Refusing non-free Treg endpoint '{tool_id}' to protect credit balance.")

        headers = {
            "X-Treg-Token": self.token,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        resp = await client.post(f"{TREG_CALL_BASE}/{tool_id}", headers=headers, json=body)
        if resp.status_code == 429:
            logger.warning("Treg free quota/rate limit hit on %s; skipping remaining queries.", tool_id)
            return []
        resp.raise_for_status()
        payload = resp.json()
        rows = payload.get("rows") or payload.get("data", {}).get("rows") or []
        postings: list[JobPosting] = []
        for row in rows:
            if isinstance(row, dict):
                job = _normalize_row(short_name, row, default_remote=default_remote)
                if job is not None:
                    postings.append(job)
        return postings

    async def fetch(self, client: httpx.AsyncClient) -> list[JobPosting]:
        if not self.token:
            return []

        calls: list[tuple[str, str, dict[str, Any], bool]] = []
        for q in self.linkedin_queries:
            calls.append((TREG_LINKEDIN_TOOL, "linkedin", q, "remote" in str(q.get("location", "")).lower()))
        for q in self.glassdoor_queries:
            calls.append((TREG_GLASSDOOR_TOOL, "glassdoor", q, bool(q.get("remote", True))))
        for q in self.indeed_queries:
            calls.append((TREG_INDEED_TOOL, "indeed", q, "remote" in str(q.get("location", "")).lower()))

        postings: list[JobPosting] = []
        seen_urls: set[str] = set()
        for tool_id, short_name, body, default_remote in calls:
            try:
                batch = await self._call_tool(client, tool_id, short_name, body, default_remote)
            except Exception as exc:
                logger.warning("Treg %s query %s failed: %s", short_name, body.get("query"), exc)
                continue
            for job in batch:
                if job.canonical_url not in seen_urls:
                    seen_urls.add(job.canonical_url)
                    postings.append(job)

        return postings
