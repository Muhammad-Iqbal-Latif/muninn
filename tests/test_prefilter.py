from job_hunter.models import JobPosting, canonicalize_url
from job_hunter.prefilter import evaluate_prefilter


def _make_job(**overrides: object) -> JobPosting:
    base = {
        "source": "remotive",
        "external_id": "1",
        "title": "Junior Penetration Tester",
        "company": "Acme Cyber",
        "location": "Worldwide",
        "url": "https://example.com/jobs/1",
        "description": "Perform web, API, and Android VAPT using Burp Suite and OWASP MASVS.",
        "tags": ["cybersecurity", "pentest"],
        "is_remote": True,
    }
    base.update(overrides)
    return JobPosting(**base)


def test_canonicalize_url_preserves_gh_jid_and_strips_utm() -> None:
    raw = "https://jobs.elastic.co/jobs?gh_jid=8429707&gh_jid=8429707&utm_source=remotive"
    assert canonicalize_url(raw) == "https://jobs.elastic.co/jobs?gh_jid=8429707"


def test_passes_worldwide_junior_cyber_job() -> None:
    res = evaluate_prefilter(_make_job())
    assert res.passed is True
    assert res.priority > 15


def test_pakistan_onsite_and_hybrid_allowed_with_highest_priority() -> None:
    isb_hybrid = evaluate_prefilter(
        _make_job(
            title="SOC Analyst Intern",
            location="Hybrid - Islamabad, Pakistan",
            is_remote=False,
            description="Monitor Wazuh and ELK SIEM alerts, 3 days a week in office in Islamabad.",
        )
    )
    generic_remote = evaluate_prefilter(
        _make_job(
            title="Security Engineer",
            location="Remote",
            description="General cybersecurity engineering role.",
            tags=["security"],
        )
    )
    assert isb_hybrid.passed is True
    assert generic_remote.passed is True
    assert isb_hybrid.priority > generic_remote.priority


def test_rejects_foreign_hybrid_onsite_and_geo_locked_roles() -> None:
    # Foreign hybrid (location)
    nyc_hybrid = _make_job(
        title="Security Engineer Intern",
        location="Hybrid - New York, NY",
        is_remote=False,
        description="Work on AppSec and threat detection.",
    )
    # Foreign onsite (not remote)
    london_onsite = _make_job(
        title="Associate Threat Intelligence Analyst",
        location="London, United Kingdom",
        is_remote=False,
        description="Investigate threat actors and malware.",
    )
    # Foreign hidden hybrid in description
    hidden_hybrid = _make_job(
        title="Junior AppSec Engineer",
        location="Remote",
        is_remote=True,
        description="Great role! Note: requires 2 days per week in the office in Austin.",
    )
    # Foreign country-locked remote & "Global" in title shouldn't bypass Tokyo location
    tokyo_global = _make_job(
        title="Associate Threat Intelligence Analyst (Global Response)",
        location="Tokyo, Japan",
        is_remote=False,
        description="Threat intelligence role in Tokyo.",
    )
    france_remote = _make_job(
        title="Junior AppSec Engineer",
        location="All France (remote)",
        is_remote=True,
        description="Remote application security role in France.",
    )
    us_locked = _make_job(
        title="Junior SOC Analyst",
        location="Remote in the US",
        is_remote=True,
        description="Remote SOC analyst role.",
    )
    # UK clearance
    uk_sc = _make_job(
        location="Remote",
        is_remote=True,
        description="Must hold active SC cleared status for this security analyst role.",
    )

    assert evaluate_prefilter(nyc_hybrid).passed is False
    assert evaluate_prefilter(london_onsite).passed is False
    assert evaluate_prefilter(hidden_hybrid).passed is False
    assert evaluate_prefilter(tokyo_global).passed is False
    assert evaluate_prefilter(france_remote).passed is False
    assert evaluate_prefilter(us_locked).passed is False
    assert evaluate_prefilter(uk_sc).passed is False


def test_passes_genuine_foreign_100_percent_remote_role() -> None:
    job = _make_job(
        title="Junior Cybersecurity Analyst",
        location="Europe, APAC, Middle East, Worldwide",
        is_remote=True,
        description="100% remote SOC & vulnerability assessment role open internationally.",
    )
    assert evaluate_prefilter(job).passed is True


def test_rejects_non_cyber_roles() -> None:
    res = evaluate_prefilter(
        _make_job(
            title="Frontend React Developer",
            description="Build marketing landing pages with React and Tailwind CSS.",
            tags=["frontend", "react"],
        )
    )
    assert res.passed is False
    assert "not cybersecurity" in res.reason


def test_rejects_physical_security_false_positive() -> None:
    res = evaluate_prefilter(
        _make_job(
            title="Armed Security Guard",
            description="Patrol building perimeter and check visitor badges.",
            tags=["security"],
        )
    )
    assert res.passed is False


def test_rejects_executive_and_ultra_senior_titles() -> None:
    for title in (
        "Chief Information Security Officer (CISO)",
        "VP of Security Engineering",
        "Director of Cybersecurity",
        "Principal Security Engineer",
        "Security Architect",
    ):
        res = evaluate_prefilter(_make_job(title=title))
        assert res.passed is False, f"Expected '{title}' to be rejected"


def test_rejects_invalid_url() -> None:
    res = evaluate_prefilter(_make_job(url="/relative/path"))
    assert res.passed is False
    assert "invalid job URL" in res.reason
