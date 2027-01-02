from __future__ import annotations

import hashlib
import re
from datetime import UTC, datetime
from typing import Literal
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from pydantic import BaseModel, Field

# Only strip pure analytics params — never strip routing params like gh_jid, id, jk, ref, or source
TRACKING_QUERY_PARAMS = frozenset(
    {
        "utm_source",
        "utm_medium",
        "utm_campaign",
        "utm_term",
        "utm_content",
        "trk",
        "fbclid",
        "gclid",
        "mc_cid",
        "mc_eid",
    }
)


def canonicalize_url(url: str) -> str:
    """Normalize a job URL while preserving all functional routing query parameters."""
    cleaned = url.strip()
    parsed = urlparse(cleaned)
    if not parsed.scheme or not parsed.netloc:
        return cleaned

    seen_pairs: set[tuple[str, str]] = set()
    filtered_query: list[tuple[str, str]] = []
    for k, v in parse_qsl(parsed.query, keep_blank_values=False):
        if k.lower() in TRACKING_QUERY_PARAMS:
            continue
        pair = (k, v)
        if pair not in seen_pairs:
            seen_pairs.add(pair)
            filtered_query.append(pair)

    clean_path = parsed.path.rstrip("/") or "/"
    return urlunparse(
        (
            parsed.scheme.lower(),
            parsed.netloc.lower(),
            clean_path,
            "",
            urlencode(sorted(filtered_query)),
            "",
        )
    )


def is_valid_http_url(url: str) -> bool:
    parsed = urlparse(url.strip())
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def _normalize_text(value: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", " ", value.lower())).strip()


class JobPosting(BaseModel):
    """Normalized job listing produced by any source adapter."""

    source: str
    external_id: str
    title: str
    company: str
    location: str = "Remote"
    url: str
    description: str = ""
    salary: str | None = None
    tags: list[str] = Field(default_factory=list)
    is_remote: bool = True
    published_at: str | None = None
    applicants_count: int | None = None

    @property
    def canonical_url(self) -> str:
        return canonicalize_url(self.url)

    @property
    def url_hash(self) -> str:
        return hashlib.sha256(self.canonical_url.encode("utf-8")).hexdigest()[:32]

    @property
    def content_hash(self) -> str:
        """Secondary deduplication key to catch the same role across different boards."""
        key = f"{_normalize_text(self.company)}::{_normalize_text(self.title)}"
        return hashlib.sha256(key.encode("utf-8")).hexdigest()[:32]


class JobEvaluation(BaseModel):
    """Strict structured output returned by the LLM matcher."""

    score: int = Field(ge=1, le=10, description="Overall CV fit score from 1 (poor) to 10 (ideal).")
    recommended_role_track: str = Field(
        description=(
            "Best-matching role category, e.g. 'VAPT / Pentesting', 'SOC / Incident Response', "
            "'AppSec', 'Red Team', 'Security Automation / Detection', 'Malware / Threat Intel', "
            "or 'General Cybersecurity'."
        )
    )
    work_arrangement: Literal[
        "islamabad_onsite_hybrid",
        "remote_eligible",
        "pakistan_onsite_hybrid",
        "pakistan_remote",
        "foreign_remote_eligible",
        "ineligible_non_isb_onsite_hybrid",
        "ineligible_foreign_onsite_hybrid",
        "ineligible_geo_locked",
    ] = Field(
        default="remote_eligible",
        description=(
            "Exact work arrangement verified from the full job description: "
            "'islamabad_onsite_hybrid' (onsite/hybrid in Islamabad or Rawalpindi, or company has an Islamabad office for this role), "
            "'remote_eligible' (strictly 100% remote open to a candidate working from Islamabad, Pakistan — whether Pakistani or international), "
            "'ineligible_non_isb_onsite_hybrid' (onsite/hybrid in Karachi, Lahore, other Pakistani cities without Islamabad office, or abroad), "
            "or 'ineligible_geo_locked' (remote but restricted to US/UK/EU/CA/AU residents, citizens, or security clearances)."
        ),
    )
    location_eligible: bool = Field(
        description=(
            "True ONLY if work_arrangement is pakistan_onsite_hybrid, pakistan_remote, or foreign_remote_eligible. "
            "Must be False for any hybrid/onsite role outside Pakistan or any geo-locked/clearance role."
        )
    )
    location_reason: str = Field(
        description="Brief 1-sentence justification citing exact location/remote facts from the job description."
    )
    seniority_fit: Literal["great", "stretch", "too_senior"] = Field(
        description="Whether seniority fits an undergraduate / junior candidate with internship & CRTA experience."
    )
    matching_skills: list[str] = Field(
        default_factory=list,
        max_length=8,
        description="Up to 6 concrete skills/tools from the CV that match this job.",
    )
    missing_skills: list[str] = Field(
        default_factory=list,
        max_length=8,
        description="Up to 5 notable requirements missing from the CV.",
    )
    summary: str = Field(
        description="2 concise sentences explaining why this role is or is not a strong fit."
    )
    tailored_pitch: str = Field(
        description=(
            "A short, casual, human-sounding 3-4 sentence note written specifically for this job "
            "and company — no corporate clichés or AI-sounding buzzwords."
        )
    )


class RunStats(BaseModel):
    """Telemetry captured for a single pipeline execution."""

    started_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    finished_at: str | None = None
    sources_queried: list[str] = Field(default_factory=list)
    source_errors: dict[str, str] = Field(default_factory=dict)
    total_fetched: int = 0
    duplicates_skipped: int = 0
    prefilter_rejected: int = 0
    queued_for_llm: int = 0
    evaluated_by_llm: int = 0
    llm_errors: int = 0
    notified_count: int = 0
    high_priority_count: int = 0
    pending_queue_remaining: int = 0
