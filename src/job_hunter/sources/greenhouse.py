from __future__ import annotations

import asyncio
import logging

import httpx

from job_hunter.models import JobPosting
from job_hunter.prefilter import is_cyber_title
from job_hunter.sources.base import JobSource, html_to_text

logger = logging.getLogger(__name__)
GREENHOUSE_API_BASE = "https://boards-api.greenhouse.io/v1/boards"

# Compact cybersecurity-only firms where fetching ?content=true directly is fast
COMPACT_SECURITY_BOARDS = frozenset(
    {
        "bishopfox",
        "bugcrowd",
        "synack",
        "huntress",
        "tines",
        "recordedfuture",
        "veracode",
        "bitwarden",
        "fireblocks",
        "fastly",
        "tailscale",
        "monzo",
    }
)


class GreenhouseSource(JobSource):
    """Fetches direct official job postings from US/UK/Global Greenhouse ATS boards."""

    name = "greenhouse"

    def __init__(self, board_tokens: list[str], max_detail_fetches_per_board: int = 20) -> None:
        self.board_tokens = board_tokens
        self.max_detail_fetches_per_board = max_detail_fetches_per_board

    async def _fetch_board(self, client: httpx.AsyncClient, slug: str) -> list[JobPosting]:
        use_inline_content = slug.lower() in COMPACT_SECURITY_BOARDS
        url = f"{GREENHOUSE_API_BASE}/{slug}/jobs"
        params = {"content": "true"} if use_inline_content else {}

        try:
            resp = await client.get(url, params=params)
            resp.raise_for_status()
            jobs = resp.json().get("jobs", [])
        except Exception as exc:
            logger.warning("Greenhouse board '%s' failed: %s", slug, exc)
            return []

        postings: list[JobPosting] = []
        detail_needed: list[dict] = []

        for item in jobs:
            title = str(item.get("title", "")).strip()
            job_url = str(item.get("absolute_url", "")).strip()
            if not title or not job_url:
                continue

            if not use_inline_content:
                if not is_cyber_title(title):
                    continue
                detail_needed.append(item)
            else:
                postings.append(self._to_posting(slug, item))

        # For large boards (Cloudflare, Stripe, Datadog, etc.), fetch full description only for cyber titles
        if detail_needed:
            sem = asyncio.Semaphore(5)

            async def _fetch_detail(raw_item: dict) -> JobPosting:
                job_id = raw_item.get("id")
                async with sem:
                    try:
                        dresp = await client.get(f"{GREENHOUSE_API_BASE}/{slug}/jobs/{job_id}")
                        if dresp.status_code == 200:
                            merged = {**raw_item, **dresp.json()}
                            return self._to_posting(slug, merged)
                    except Exception:
                        pass
                return self._to_posting(slug, raw_item)

            fetched = await asyncio.gather(
                *(_fetch_detail(it) for it in detail_needed[: self.max_detail_fetches_per_board])
            )
            postings.extend(fetched)

        return postings

    def _to_posting(self, slug: str, item: dict) -> JobPosting:
        location = str((item.get("location") or {}).get("name") or "Remote").strip()
        depts = [str(d.get("name", "")) for d in (item.get("departments") or []) if d.get("name")]
        company = str(item.get("company_name") or slug.replace("-", " ").title()).strip()
        return JobPosting(
            source=f"greenhouse:{slug}",
            external_id=str(item.get("id") or item.get("absolute_url")),
            title=str(item.get("title", "")).strip(),
            company=company,
            location=location,
            url=str(item.get("absolute_url", "")).strip(),
            description=html_to_text(str(item.get("content", ""))),
            tags=depts + ["greenhouse", slug],
            is_remote="remote" in location.lower() or "anywhere" in location.lower(),
            published_at=item.get("updated_at"),
        )

    async def fetch(self, client: httpx.AsyncClient) -> list[JobPosting]:
        if not self.board_tokens:
            return []
        sem = asyncio.Semaphore(6)

        async def _guarded(slug: str) -> list[JobPosting]:
            async with sem:
                return await self._fetch_board(client, slug)

        batches = await asyncio.gather(*(_guarded(s) for s in self.board_tokens))
        return [job for batch in batches for job in batch]
