from __future__ import annotations

import re
from dataclasses import dataclass

from job_hunter.models import JobPosting, is_valid_http_url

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

# Locations inside Pakistan (onsite, hybrid, AND remote are all eligible!)
PAKISTAN_LOCATION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bislamabad\b", re.IGNORECASE),
    re.compile(r"\brawalpindi\b", re.IGNORECASE),
    re.compile(r"\bpakistan\b", re.IGNORECASE),
    re.compile(r"\blahore\b", re.IGNORECASE),
    re.compile(r"\bkarachi\b", re.IGNORECASE),
)

# Signals that a foreign listing is genuinely remote (required when outside Pakistan)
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

# Foreign onsite/hybrid dealbreakers (strictly rejected when NOT in Pakistan!)
FOREIGN_ONSITE_HYBRID_LOCATION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bhybrid\b", re.IGNORECASE),
    re.compile(r"\bon[- ]?site\b", re.IGNORECASE),
    re.compile(r"\bin[- ]?office\b", re.IGNORECASE),
)

FOREIGN_ONSITE_HYBRID_DESC_PATTERNS: tuple[re.Pattern[str], ...] = (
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
    geo_mode: str = "pakistan_hybrid_foreign_remote",
) -> PrefilterResult:
    """Fast deterministic Stage-1 filter enforcing strict Pakistan-hybrid / Foreign-100%-Remote rules."""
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

    # 4. Strict geographic & work-arrangement filtering
    is_in_pakistan = any(p.search(location_l) for p in PAKISTAN_LOCATION_PATTERNS)

    if not is_in_pakistan:
        # Outside Pakistan: MUST be strictly remote — NEVER hybrid, onsite, or in-office!
        loc_and_title = f"{location_l} {title_l}"
        for pattern in FOREIGN_ONSITE_HYBRID_LOCATION_PATTERNS:
            if pattern.search(loc_and_title):
                return PrefilterResult(False, f"foreign hybrid/onsite role ({job.location})")

        has_remote_signal = (
            job.is_remote
            or any(p.search(loc_and_title) for p in REMOTE_TITLE_OR_LOC_PATTERNS)
            or any(p.search(location_l) for p in REMOTE_LOCATION_ONLY_PATTERNS)
        )
        if not has_remote_signal:
            return PrefilterResult(False, f"foreign non-remote role ({job.location})")

        for pattern in FOREIGN_ONSITE_HYBRID_DESC_PATTERNS:
            if pattern.search(desc_l):
                return PrefilterResult(False, "foreign description requires hybrid/onsite office attendance")

        # Check full description + location for clearance, citizenship, or country-residency locks
        full_geo_text = f"{location_l}\n{title_l}\n{desc_l}"
        for pattern in FOREIGN_GEO_LOCK_PATTERNS:
            if pattern.search(full_geo_text):
                return PrefilterResult(False, "foreign geo-lock / citizenship / clearance restriction")

        # Reject single-country locked remote strings unless Worldwide/Anywhere/Global/Pakistan/APAC/EMEA also present
        is_open_international = any(
            open_geo in location_l
            for open_geo in ("worldwide", "anywhere", "global", "international", "apac", "emea", "pakistan", "asia")
        )
        if not is_open_international and (
            location_l.strip() in EXACT_LOCKED_COUNTRY_LOCS
            or any(locked in location_l for locked in COUNTRY_LOCKED_LOCATIONS)
            or geo_mode == "pakistan_and_worldwide_only"
        ):
            return PrefilterResult(False, f"foreign country-locked remote ({job.location})")

    # 5. Compute priority score so the best fits are evaluated first
    priority = len(matched_keywords) * 2
    if any(kw in title_l for kw in STRONG_CYBER_KEYWORDS):
        priority += 6
    if any(term in title_l for term in JUNIOR_BOOST_TERMS):
        priority += 10
    elif "senior" in title_l or "sr." in title_l or "sr " in title_l:
        priority -= 5
    if is_in_pakistan:
        priority += 15
    elif any(term in location_l for term in ("worldwide", "anywhere", "global")):
        priority += 8
    elif "remote" in location_l:
        priority += 4
    priority += sum(2 for term in CORE_SKILL_BOOST_TERMS if term in combined)

    return PrefilterResult(True, "passed", priority=priority)
