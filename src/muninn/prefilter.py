from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime

from muninn.models import JobPosting, is_valid_http_url

# High-signal cybersecurity keywords (title, tags, or description)
STRONG_CYBER_KEYWORDS: tuple[str, ...] = (
    "cybersecurity",
    "cyber security",
    "infosec",
    "information security",
    "penetration test",
    "pentest",
    "vapt",
    "red team",
    "blue team",
    "purple team",
    "offensive security",
    "defensive security",
    "application security",
    "appsec",
    "devsecops",
    "secops",
    "soc analyst",
    "security operations",
    "incident response",
    "threat intelligence",
    "threat hunting",
    "threat research",
    "malware analyst",
    "malware analysis",
    "reverse engineer",
    "vulnerability assessment",
    "vulnerability management",
    "vulnerability research",
    "detection engineer",
    "security automation",
    "soar",
    "siem",
    "wazuh",
    "splunk",
    "burp suite",
    "owasp",
    "active directory",
    "binary exploitation",
    "dfir",
    "digital forensics",
    "mobile security",
    "android security",
    "api security",
    "supply chain security",
    "cloud security",
    "product security",
    "security engineer",
    "security analyst",
    "security researcher",
    "security intern",
    "security specialist",
    "security consultant",
    "bug bounty",
    "osint",
)

# Titles that clearly require senior/executive experience beyond a 2027 graduate
TOO_SENIOR_TITLE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bciso\b", re.IGNORECASE),
    re.compile(r"\bchief\s+information\b", re.IGNORECASE),
    re.compile(r"\bvice\s+president\b|\bvp\b", re.IGNORECASE),
    re.compile(r"\bdirector\b", re.IGNORECASE),
    re.compile(r"\bhead\s+of\b", re.IGNORECASE),
    re.compile(r"\bprincipal\b", re.IGNORECASE),
    re.compile(r"\bdistinguished\b", re.IGNORECASE),
    re.compile(r"\bstaff\s+(security|appsec|infosec|cyber|product\s+security|detection)", re.IGNORECASE),
    re.compile(r"\bsecurity\s+architect\b", re.IGNORECASE),
    re.compile(r"\bsecurity\s+manager\b", re.IGNORECASE),
    re.compile(r"\bsenior\s+manager\b", re.IGNORECASE),
)

# Phrases that strongly signal non-cybersecurity uses of "security"
FALSE_POSITIVE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bsecurity\s+guard\b", re.IGNORECASE),
    re.compile(r"\barmed\s+security\b", re.IGNORECASE),
    re.compile(r"\bphysical\s+security\s+officer\b", re.IGNORECASE),
    re.compile(r"\bsocial\s+security\b", re.IGNORECASE),
    re.compile(r"\bfood\s+security\b", re.IGNORECASE),
)

# Onsite/Hybrid is strictly allowed ONLY in Islamabad & Rawalpindi (Twin Cities)
ISLAMABAD_RAWALPINDI_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bislamabad\b", re.IGNORECASE),
    re.compile(r"\bisl[aā]m[aā]b[aā]d\b", re.IGNORECASE),
    re.compile(r"\brawalpindi\b", re.IGNORECASE),
    re.compile(r"\btwin\s+cities\b", re.IGNORECASE),
    re.compile(r"\bnstp\b", re.IGNORECASE),
)

# Explicit Islamabad/Rawalpindi office mention inside description (for multi-office companies)
ISLAMABAD_OFFICE_IN_DESC_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(office|offices|branch|hub|campus|headquarters|hq|based|located)\b.{0,40}\b(islamabad|rawalpindi)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(islamabad|rawalpindi)\s+(office|branch|hub|campus|location)\b",
        re.IGNORECASE,
    ),
)

# Non-Islamabad Pakistani cities (must be 100% REMOTE unless Islamabad office also offered!)
OTHER_PAKISTAN_CITIES: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bkarachi\b|\bkar[aā]chi\b", re.IGNORECASE),
    re.compile(r"\blahore\b", re.IGNORECASE),
    re.compile(r"\bfaisalabad\b", re.IGNORECASE),
    re.compile(r"\bmultan\b", re.IGNORECASE),
    re.compile(r"\bpeshawar\b", re.IGNORECASE),
    re.compile(r"\bquetta\b", re.IGNORECASE),
    re.compile(r"\bsindh\b", re.IGNORECASE),
)

# Signals that a non-Islamabad listing is genuinely remote
REMOTE_TITLE_OR_LOC_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bremote\b", re.IGNORECASE),
    re.compile(r"\bwork\s+from\s+home\b|\bwfh\b", re.IGNORECASE),
)
REMOTE_LOCATION_ONLY_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bworldwide\b", re.IGNORECASE),
    re.compile(r"\banywhere\b", re.IGNORECASE),
    re.compile(r"\bglobal\b", re.IGNORECASE),
    re.compile(r"\bdistributed\b", re.IGNORECASE),
)

# Foreign single-country/region locks in location field when not accompanied by Worldwide/Anywhere/Pakistan
COUNTRY_LOCKED_LOCATIONS: tuple[str, ...] = (
    "us - remote",
    "remote - us",
    "remote in the us",
    "remote, us",
    "remote (united states",
    "united states | canada",
    "texas - remote",
    "california - remote",
    "new york - remote",
    "remote - uk",
    "uk - remote",
    "remote (uk)",
    "remote, united kingdom",
    "remote (canada",
    "remote, canada",
    "remote (australia",
    "remote - europe",
    "eu remote",
    "all france",
    "remote, france",
    "remote, germany",
    "remote, israel",
    "remote, poland",
    "remote, spain",
    "remote, netherlands",
)
EXACT_LOCKED_COUNTRY_LOCS = frozenset(
    {
        "usa",
        "us",
        "united states",
        "uk",
        "united kingdom",
        "canada",
        "mexico",
        "brazil",
        "australia",
        "france",
        "germany",
        "spain",
        "poland",
        "ireland",
        "japan",
        "india",
        "singapore",
        "netherlands",
    }
)

# Onsite/hybrid dealbreakers when outside Islamabad/Rawalpindi
NON_ISB_ONSITE_HYBRID_LOCATION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bhybrid\b", re.IGNORECASE),
    re.compile(r"\bon[- ]?site\b", re.IGNORECASE),
    re.compile(r"\bin[- ]?office\b", re.IGNORECASE),
)

NON_ISB_ONSITE_HYBRID_DESC_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bhybrid\s+(work|role|position|schedule|model|environment)\b", re.IGNORECASE),
    re.compile(r"\bthis\s+(is\s+a|role\s+is)\s+hybrid\b", re.IGNORECASE),
    re.compile(r"\b[1-5]\s+days?\s+(a|per)\s+week\s+in\s+(the\s+|our\s+)?office\b", re.IGNORECASE),
    re.compile(r"\bin[- ]office\s+[1-5]\s+days?\b", re.IGNORECASE),
    re.compile(r"\brelocation\s+(is\s+)?required\b", re.IGNORECASE),
    re.compile(r"\bmust\s+be\s+able\s+to\s+commute\b", re.IGNORECASE),
)

# Always-block citizenship, clearance, or hard country-residency locks (outside Pakistan)
FOREIGN_GEO_LOCK_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bu\.?s\.?\s+citizens?\s+only\b", re.IGNORECASE),
    re.compile(r"\bu\.?s\.?\s+citizenship\s+(is\s+)?required\b", re.IGNORECASE),
    re.compile(r"\bactive\s+(secret|top\s+secret|ts/sci)\s+clearance\b", re.IGNORECASE),
    re.compile(r"\bsecurity\s+clearance\s+(is\s+)?required\b", re.IGNORECASE),
    re.compile(r"\bts/sci\b", re.IGNORECASE),
    re.compile(r"\bsc\s+cleared\b|\bdv\s+cleared\b|\bsecurity\s+check\s+\(sc\)\s+clearance\b", re.IGNORECASE),
    re.compile(r"\bmust\s+(be\s+located|reside|live|be\s+based)\s+in\s+(the\s+)?(u\.?s\.?|united\s+states|uk|united\s+kingdom|canada|australia|eu|europe)\b", re.IGNORECASE),
    re.compile(r"\b(u\.?s\.?|usa|united\s+states|uk|united\s+kingdom|canada|australia|eu|europe|americas|north\s+america|latam)\s+only\b", re.IGNORECASE),
    re.compile(r"\b(u\.?s\.?|united\s+states|uk|united\s+kingdom)\s+work\s+authorization\s+(is\s+)?required\b", re.IGNORECASE),
    re.compile(r"\bwithout\s+(the\s+need\s+for\s+)?(visa\s+)?sponsorship\b", re.IGNORECASE),
    re.compile(r"\bwill\s+not\s+sponsor\b|\bno\s+visa\s+sponsorship\b", re.IGNORECASE),
)

RELATIVE_AGE_RE = re.compile(
    r"\b(\d+)\s*(minute|min|hour|hr|day|week|month|year)s?\s+ago\b",
    re.IGNORECASE,
)

# Priority boosts for Stage-1 ranking before LLM evaluation
JUNIOR_BOOST_TERMS: tuple[str, ...] = (
    "intern",
    "internship",
    "junior",
    "jr",
    "entry level",
    "entry-level",
    "associate",
    "graduate",
    "trainee",
    "tier 1",
    "l1",
    "early career",
)

CORE_SKILL_BOOST_TERMS: tuple[str, ...] = (
    "pentest",
    "penetration",
    "vapt",
    "red team",
    "soc",
    "wazuh",
    "elk",
    "splunk",
    "siem",
    "soar",
    "n8n",
    "android",
    "mobile",
    "owasp",
    "appsec",
    "active directory",
    "malware",
    "threat intel",
    "incident response",
    "api security",
    "supply chain",
    "npm",
    "ghidra",
    "burp",
)


@dataclass(frozen=True)
class PrefilterResult:
    passed: bool
    reason: str
    priority: int = 0


def estimate_age_hours(published_at: str | None, fallback_text: str = "") -> float | None:
    """Estimate posting age in hours from ISO dates, epoch timestamps, or relative strings."""
    candidates = [published_at or "", fallback_text[:500]]
    now = datetime.now(UTC)

    for raw in candidates:
        s = raw.strip()
        if not s:
            continue

        # Relative text ("6 hours ago", "2 days ago", "5 months ago")
        m = RELATIVE_AGE_RE.search(s)
        if m:
            qty = int(m.group(1))
            unit = m.group(2).lower()
            if unit.startswith("min"):
                return qty / 60.0
            if unit.startswith(("hour", "hr")):
                return float(qty)
            if unit.startswith("day"):
                return qty * 24.0
            if unit.startswith("week"):
                return qty * 24.0 * 7.0
            if unit.startswith("month"):
                return qty * 24.0 * 30.0
            if unit.startswith("year"):
                return qty * 24.0 * 365.0

        if "just now" in s.lower() or "today" in s.lower():
            return 1.0

        # Numeric Unix timestamp (seconds or ms)
        if s.isdigit() and len(s) in (10, 13):
            ts = int(s) / (1000.0 if len(s) == 13 else 1.0)
            dt = datetime.fromtimestamp(ts, tz=UTC)
            return max(0.0, (now - dt).total_seconds() / 3600.0)

        # ISO-8601 date/datetime
        try:
            iso = s.replace("Z", "+00:00")
            if len(iso) == 10 and iso[4] == "-" and iso[7] == "-":
                dt = datetime.fromisoformat(iso).replace(tzinfo=UTC)
            else:
                dt = datetime.fromisoformat(iso)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=UTC)
            return max(0.0, (now - dt).total_seconds() / 3600.0)
        except ValueError:
            pass

    return None


def is_cyber_title(title: str) -> bool:
    """Quick title-only helper used by large ATS adapters before fetching full job descriptions."""
    title_l = title.lower()
    if any(p.search(title_l) for p in FALSE_POSITIVE_PATTERNS):
        return False
    if any(p.search(title_l) for p in TOO_SENIOR_TITLE_PATTERNS):
        return False
    return any(kw in title_l for kw in STRONG_CYBER_KEYWORDS) or (
        "security" in title_l
        and not any(
            non_cyber in title_l
            for non_cyber in ("sales", "account executive", "recruiter", "marketing", "legal", "counsel")
        )
    )


def evaluate_prefilter(
    job: JobPosting,
    geo_mode: str = "islamabad_hybrid_else_remote",
    *,
    max_job_age_hours: int = 72,
    prefer_fresh_hours: int = 24,
    max_applicants: int = 60,
) -> PrefilterResult:
    """Stage-1 filter enforcing Islamabad/Rawalpindi-only hybrid, freshness (<24h boost), & low applicants."""
    if not is_valid_http_url(job.url):
        return PrefilterResult(False, "invalid job URL")

    title_l = job.title.lower()
    location_l = job.location.lower()
    tags_l = " ".join(job.tags).lower()
    desc_l = job.description.lower()
    combined = f"{title_l} {tags_l} {desc_l[:6000]}"

    # 1. Reject non-tech false positives
    for pattern in FALSE_POSITIVE_PATTERNS:
        if pattern.search(title_l):
            return PrefilterResult(False, f"non-tech security role ({pattern.pattern})")

    # 2. Must match cybersecurity domain
    matched_keywords = [kw for kw in STRONG_CYBER_KEYWORDS if kw in combined]
    if not matched_keywords:
        return PrefilterResult(False, "not cybersecurity-related")

    # 3. Reject executive / ultra-senior titles
    for pattern in TOO_SENIOR_TITLE_PATTERNS:
        if pattern.search(title_l):
            return PrefilterResult(False, f"too senior for target level ({job.title})")

    # 4. Low-applicant quality filter (skip overcrowded postings when applicant count is known)
    if job.applicants_count is not None and job.applicants_count > max_applicants:
        return PrefilterResult(
            False,
            f"too many applicants ({job.applicants_count} > {max_applicants})",
        )

    # 5. Freshness filter (reject stale postings when posting age is known)
    age_hours = estimate_age_hours(job.published_at, job.description)
    is_islamabad_or_rwp = any(p.search(location_l) for p in ISLAMABAD_RAWALPINDI_PATTERNS) or any(
        p.search(desc_l) for p in ISLAMABAD_OFFICE_IN_DESC_PATTERNS
    )
    # Give local Islamabad/Rawalpindi roles slightly more age grace (up to 7 days), strict cutoff elsewhere
    effective_max_age = max(max_job_age_hours, 168) if is_islamabad_or_rwp else max_job_age_hours
    if age_hours is not None and age_hours > effective_max_age:
        return PrefilterResult(
            False,
            f"stale posting ({age_hours / 24.0:.1f}d old > {effective_max_age / 24.0:.1f}d)",
        )

    # 6. Strict geographic & work-arrangement filtering
    #    Onsite/Hybrid ONLY in Islamabad/Rawalpindi (or companies with an Islamabad office);
    #    Karachi, Lahore, other Pakistani cities, and ALL foreign roles MUST be strictly 100% REMOTE!
    if not is_islamabad_or_rwp:
        loc_and_title = f"{location_l} {title_l}"
        for pattern in NON_ISB_ONSITE_HYBRID_LOCATION_PATTERNS:
            if pattern.search(loc_and_title):
                return PrefilterResult(False, f"non-Islamabad hybrid/onsite role ({job.location})")

        is_other_pk_city = any(p.search(location_l) for p in OTHER_PAKISTAN_CITIES)
        has_explicit_remote_text = any(p.search(loc_and_title) for p in REMOTE_TITLE_OR_LOC_PATTERNS) or any(
            p.search(location_l) for p in REMOTE_LOCATION_ONLY_PATTERNS
        )
        has_remote_signal = has_explicit_remote_text if is_other_pk_city else (job.is_remote or has_explicit_remote_text)
        if not has_remote_signal:
            return PrefilterResult(False, f"non-Islamabad non-remote role ({job.location})")

        for pattern in NON_ISB_ONSITE_HYBRID_DESC_PATTERNS:
            if pattern.search(desc_l):
                return PrefilterResult(False, "non-Islamabad description requires hybrid/onsite office attendance")

        # Outside Pakistan: check citizenship/clearance & single-country remote locks
        is_pakistan_remote = "pakistan" in location_l or is_other_pk_city
        if not is_pakistan_remote:
            full_geo_text = f"{location_l}\n{title_l}\n{desc_l}"
            for pattern in FOREIGN_GEO_LOCK_PATTERNS:
                if pattern.search(full_geo_text):
                    return PrefilterResult(False, "foreign geo-lock / citizenship / clearance restriction")

            is_open_international = any(
                open_geo in location_l
                for open_geo in (
                    "worldwide",
                    "anywhere",
                    "global",
                    "international",
                    "apac",
                    "emea",
                    "pakistan",
                    "asia",
                )
            )
            if not is_open_international and (
                location_l.strip() in EXACT_LOCKED_COUNTRY_LOCS
                or any(locked in location_l for locked in COUNTRY_LOCKED_LOCATIONS)
                or geo_mode == "pakistan_and_worldwide_only"
            ):
                return PrefilterResult(False, f"foreign country-locked remote ({job.location})")

    # 7. Compute priority score so freshest, lowest-applicant, Islamabad/Worldwide junior roles go FIRST!
    priority = len(matched_keywords) * 2
    if any(kw in title_l for kw in STRONG_CYBER_KEYWORDS):
        priority += 6
    if any(term in title_l for term in JUNIOR_BOOST_TERMS):
        priority += 10
    elif "senior" in title_l or "sr." in title_l or "sr " in title_l:
        priority -= 5
    if is_islamabad_or_rwp:
        priority += 18
    elif any(term in location_l for term in ("worldwide", "anywhere", "global")):
        priority += 9
    elif "remote" in location_l:
        priority += 5

    # Freshness boost (<24h gets massive priority!)
    if age_hours is not None:
        if age_hours <= prefer_fresh_hours:
            priority += 15
        elif age_hours <= 48:
            priority += 7

    # Low-applicant boost (Early Applicant!)
    if job.applicants_count is not None:
        if job.applicants_count <= 25:
            priority += 14
        elif job.applicants_count <= 45:
            priority += 7
    elif "be among the first 25 applicants" in desc_l:
        priority += 14

    priority += sum(2 for term in CORE_SKILL_BOOST_TERMS if term in combined)
    return PrefilterResult(True, "passed", priority=priority)
