from __future__ import annotations

import logging
import re
from typing import Any

import httpx

from muninn.models import JobPosting
from muninn.sources.base import JobSource, html_to_text

logger = logging.getLogger(__name__)

TREG_CALL_BASE = "https://treg.to/call"
TREG_LINKEDIN_TOOL = "crawl4ai.linkedin.search.jobs:free"
TREG_GLASSDOOR_TOOL = "crawl4ai.glassdoor.search.jobs:free"
TREG_INDEED_TOOL = "crawl4ai.indeed.search.jobs:free"

# 7 :free calls per refresh (combined with 5 dork calls = 12/hr -> ~288/350 free calls/day!)
# Prioritizes fresh (<24h "day") and Islamabad/Rawalpindi + Remote postings
DEFAULT_LINKEDIN_QUERIES: tuple[dict[str, Any], ...] = (
    {"query": "cyber security", "location": "Islamabad", "posted": "day", "limit": 25},
    {"query": "SOC analyst", "location": "Islamabad", "posted": "week", "limit": 25},
    {"query": "penetration tester", "location": "Islamabad", "posted": "week", "limit": 25},
    {"query": "cybersecurity intern", "location": "Islamabad", "posted": "week", "limit": 25},
    {"query": "junior cybersecurity", "location": "Remote", "posted": "day", "limit": 25},
)

DEFAULT_GLASSDOOR_QUERIES: tuple[dict[str, Any], ...] = (
    {"query": "cybersecurity", "remote": True, "limit": 25},
)

DEFAULT_INDEED_QUERIES: tuple[dict[str, Any], ...] = (
    {"query": "junior cybersecurity", "location": "Remote", "limit": 25},
)

APPLICANTS_TEXT_RE = re.compile(r"(\d+)\s+applicant", re.IGNORECASE)


def _parse_applicants_count(row: dict[str, Any]) -> int | None:
    raw_count = row.get("applicants_count")
    if isinstance(raw_count, int):
        return raw_count
    raw_text = str(row.get("applicants") or "")
    if "be among the first 25" in raw_text.lower():
        return 15
    m = APPLICANTS_TEXT_RE.search(raw_text)
    return int(m.group(1)) if m else None


def _normalize_row(tool_name: str, row: dict[str, Any], default_remote: bool) -> JobPosting | None:
    title = str(row.get("title") or "").strip()
    url = str(row.get("url") or row.get("link") or "").strip()
    if not title or not url:
        return None

    company = str(row.get("company") or row.get("employer") or "Unknown").strip()
    location = str(row.get("location") or ("Remote" if default_remote else "Unknown")).strip()

    desc_raw = str(row.get("description") or row.get("snippet") or "")
    is_remote_raw = row.get("remote")
    if is_remote_raw is not None:
        is_remote = bool(is_remote_raw)
    elif tool_name == "linkedin":
        # LinkedIn's location="Remote" query sometimes mixes in local onsite roles; verify text explicitly
        text_check = f"{location} {title} {desc_raw[:1200]}".lower()
        is_remote = any(kw in text_check for kw in ("remote", "worldwide", "anywhere", "work from home"))
    else:
        is_remote = default_remote or "remote" in location.lower() or "remote" in title.lower()
    extra_meta: list[str] = []
    if row.get("seniority"):
        extra_meta.append(f"Seniority: {row['seniority']}")
    if row.get("employment_type"):
        extra_meta.append(f"Type: {row['employment_type']}")
    if row.get("applicants"):
        extra_meta.append(f"Applicants: {row['applicants']}")
    if row.get("industries"):
        extra_meta.append(f"Industry: {row['industries']}")
    if extra_meta:
        desc_raw = " | ".join(extra_meta) + "\n\n" + desc_raw

    salary = str(row.get("salary") or "").strip() or None
    ext_id = str(row.get("job_id") or row.get("jobkey") or url)

    published: str | None = None
    if row.get("posted"):
        published = str(row["posted"]).strip()
    elif row.get("posted_days") is not None:
        days = int(row["posted_days"])
        published = "today" if days <= 0 else f"{days} days ago"
    elif row.get("published"):
        published = str(row["published"]).strip()
    elif row.get("posted_on"):
        published = str(row["posted_on"]).strip()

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
        applicants_count=_parse_applicants_count(row),
    )


class TregSource(JobSource):
    """Fetches fresh LinkedIn (Islamabad + Remote), Glassdoor, and Indeed jobs via Treg :free API."""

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
