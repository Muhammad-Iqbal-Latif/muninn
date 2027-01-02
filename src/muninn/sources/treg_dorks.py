from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from urllib.parse import urlparse

import httpx

from muninn.models import JobPosting
from muninn.sources.base import JobSource

logger = logging.getLogger(__name__)

TREG_SERP_ENDPOINT = "https://treg.to/call/crawl4ai.google.serp.organic:free"

ALLOWED_JOB_DOMAINS: tuple[str, ...] = (
    "linkedin.com",
    "jobs.ashbyhq.com",
    "boards.greenhouse.io",
    "job-boards.greenhouse.io",
    "jobs.lever.co",
    "rozee.pk",
    "mustakbil.com",
    "indeed.com",
)


@dataclass(frozen=True)
class DorkQuery:
    label: str
    query: str
    time_filter: str  # "day" (last 24h) or "week"
    country: str = "us"
    default_location: str = "Remote"
    default_remote: bool = True
    allowed_path_hint: str = ""


# 5 hand-tuned cybersecurity Google Dorks (<24h fresh, early applicants, negative senior filters)
DEFAULT_DORK_QUERIES: tuple[DorkQuery, ...] = (
    DorkQuery(
        label="linkedin-isb-24h",
        query=(
            'site:linkedin.com/jobs/view ("cyber security" OR "cybersecurity" OR "SOC analyst" '
            'OR "penetration tester" OR "VAPT" OR "AppSec" OR "information security") '
            '("Islamabad" OR "Rawalpindi") -senior -director -manager -architect -principal'
        ),
        time_filter="day",
        country="pk",
        default_location="Islamabad, Pakistan",
        default_remote=False,
        allowed_path_hint="/jobs/view",
    ),
    DorkQuery(
        label="linkedin-remote-24h",
        query=(
            'site:linkedin.com/jobs/view ("junior cybersecurity" OR "cybersecurity intern" '
            'OR "SOC analyst" OR "penetration tester" OR "application security") "remote" '
            '("worldwide" OR "anywhere" OR "Pakistan" OR "EMEA") '
            '-senior -director -manager -architect -"US only" -"clearance"'
        ),
        time_filter="day",
        country="us",
        default_location="Worldwide Remote",
        default_remote=True,
        allowed_path_hint="/jobs/view",
    ),
    DorkQuery(
        label="linkedin-early-applicants",
        query=(
            'site:linkedin.com/jobs/view ("cybersecurity" OR "SOC analyst" OR "penetration tester" '
            'OR "security analyst" OR "AppSec") ("Islamabad" OR "Rawalpindi" OR "worldwide") '
            '"Be among the first 25 applicants" -senior -director -manager'
        ),
        time_filter="week",
        country="pk",
        default_location="Islamabad / Remote",
        default_remote=True,
        allowed_path_hint="/jobs/view",
    ),
    DorkQuery(
        label="ats-hidden-remote-24h",
        query=(
            '(site:jobs.ashbyhq.com OR site:boards.greenhouse.io OR site:job-boards.greenhouse.io '
            'OR site:jobs.lever.co) ("junior security" OR "security intern" OR "penetration tester" '
            'OR "AppSec" OR "SOC analyst" OR "security researcher") "remote" '
            '-senior -staff -principal -director -manager'
        ),
        time_filter="day",
        country="us",
        default_location="Remote",
        default_remote=True,
    ),
    DorkQuery(
        label="pk-boards-isb",
        query=(
            '(site:rozee.pk/job OR site:mustakbil.com/jobs/ OR site:pk.indeed.com/viewjob) '
            '("cyber security" OR "cybersecurity" OR "SOC analyst" OR "penetration tester" '
            'OR "VAPT" OR "information security") ("Islamabad" OR "Rawalpindi") '
            '-senior -manager -director'
        ),
        time_filter="week",
        country="pk",
        default_location="Islamabad, Pakistan",
        default_remote=False,
    ),
)

APPLICANTS_RE = re.compile(r"(\d+)\s+applicant", re.IGNORECASE)
LINKEDIN_HIRING_RE = re.compile(r"^(.+?)\s+hiring\s+(.+?)(?:\s+in\s+(.+))?$", re.IGNORECASE)
AT_SPLIT_RE = re.compile(r"^(.+?)\s+at\s+(.+?)(?:\s+in\s+(.+))?$", re.IGNORECASE)


def _matches_allowed_domain(url: str, path_hint: str) -> bool:
    parsed = urlparse(url)
    host = parsed.netloc.lower()
    path = parsed.path.lower()
    if not any(host == dom or host.endswith(f".{dom}") for dom in ALLOWED_JOB_DOMAINS):
        return False
    # Reject generic search/category aggregator index pages (only allow individual job posting URLs)
    if host.endswith("indeed.com") and "/viewjob" not in path:
        return False
    if path.endswith("-jobs.html") or "/q-" in path:
        return False
    if host.endswith("rozee.pk") and "/job" not in path and not re.search(r"-\d{5,}", path):
        return False
    if path_hint and path_hint not in path:
        return False
    return True


def _extract_title_company_location(
    raw_title: str,
    snippet: str,
    dork: DorkQuery,
) -> tuple[str, str, str]:
    clean_title = re.sub(r"\s*\|\s*LinkedIn.*$", "", raw_title, flags=re.IGNORECASE).strip()
    clean_title = re.sub(r"\s*[-–|]\s*(Rozee\.pk|Mustakbil|Indeed).*$", "", clean_title, flags=re.IGNORECASE).strip()

    company = "Unknown"
    title = clean_title
    location = dork.default_location

    m_hire = LINKEDIN_HIRING_RE.match(clean_title)
    if m_hire:
        company = m_hire.group(1).strip()
        title = m_hire.group(2).strip()
        if m_hire.group(3):
            location = m_hire.group(3).strip()
    else:
        m_at = AT_SPLIT_RE.match(clean_title)
        if m_at:
            title = m_at.group(1).strip()
            company = m_at.group(2).strip()
            if m_at.group(3):
                location = m_at.group(3).strip()

    # Refine location if Islamabad or Rawalpindi clearly appears in snippet
    snip_l = snippet.lower()
    if "islamabad" in snip_l and "islamabad" not in location.lower():
        location = "Islamabad, Pakistan"
    elif "rawalpindi" in snip_l and "rawalpindi" not in location.lower():
        location = "Rawalpindi, Pakistan"

    return title, company, location


def _parse_snippet_applicants(snippet: str) -> int | None:
    snip_l = snippet.lower()
    if "be among the first 25" in snip_l:
        return 15
    m = APPLICANTS_RE.search(snippet)
    return int(m.group(1)) if m else None


class TregDorkSource(JobSource):
    """Runs fresh (<24h) Google Dork queries via Treg's :free SERP endpoint across LinkedIn, ATS & PK boards."""

    name = "treg_dorks"

    def __init__(
        self,
        token: str,
        queries: tuple[DorkQuery, ...] = DEFAULT_DORK_QUERIES,
    ) -> None:
        self.token = token
        self.queries = queries

    async def fetch(self, client: httpx.AsyncClient) -> list[JobPosting]:
        if not self.token:
            return []

        headers = {"X-Treg-Token": self.token, "Accept": "application/json"}
        postings: list[JobPosting] = []
        seen_urls: set[str] = set()

        for dork in self.queries:
            params = {
                "q": dork.query,
                "time": dork.time_filter,
                "country": dork.country,
                "num": 20,
            }
            try:
                resp = await client.get(TREG_SERP_ENDPOINT, headers=headers, params=params)
                if resp.status_code == 429:
                    logger.warning("Treg SERP free quota hit on %s; stopping dorks.", dork.label)
                    break
                resp.raise_for_status()
                rows = resp.json().get("rows") or []
            except Exception as exc:
                logger.warning("Treg dork '%s' failed: %s", dork.label, exc)
                continue

            for row in rows:
                if not isinstance(row, dict):
                    continue
                url = str(row.get("url") or "").strip()
                raw_title = str(row.get("title") or "").strip()
                snippet = str(row.get("snippet") or "").strip()
                if not url or not raw_title or url in seen_urls:
                    continue
                if not _matches_allowed_domain(url, dork.allowed_path_hint):
                    continue
                seen_urls.add(url)

                title, company, location = _extract_title_company_location(raw_title, snippet, dork)
                is_remote = dork.default_remote or "remote" in f"{title} {location} {snippet}".lower()
                published = "within 24 hours" if dork.time_filter == "day" else "within 7 days"

                postings.append(
                    JobPosting(
                        source=f"dork:{dork.label}",
                        external_id=url,
                        title=title,
                        company=company,
                        location=location,
                        url=url,
                        description=f"Google Dork Match ({dork.label}, posted {published})\n{snippet}",
                        tags=["google-dork", dork.label, f"fresh-{dork.time_filter}"],
                        is_remote=is_remote,
                        published_at="12 hours ago" if dork.time_filter == "day" else "3 days ago",
                        applicants_count=_parse_snippet_applicants(snippet),
                    )
                )

        return postings
