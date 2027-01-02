from muninn.models import JobPosting, canonicalize_url
from muninn.prefilter import estimate_age_hours, evaluate_prefilter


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
        "published_at": "6 hours ago",
    }
    base.update(overrides)
    return JobPosting(**base)


def test_canonicalize_url_preserves_gh_jid_and_strips_utm() -> None:
    raw = "https://jobs.elastic.co/jobs?gh_jid=8429707&gh_jid=8429707&utm_source=remotive"
    assert canonicalize_url(raw) == "https://jobs.elastic.co/jobs?gh_jid=8429707"


def test_passes_worldwide_junior_cyber_job() -> None:
    res = evaluate_prefilter(_make_job())
    assert res.passed is True
    assert res.priority > 25


def test_islamabad_rawalpindi_and_islamabad_office_allowed_for_onsite_hybrid() -> None:
    isb_hybrid = evaluate_prefilter(
        _make_job(
            title="SOC Analyst Intern",
            location="Hybrid - Islamabad, Pakistan",
            is_remote=False,
            description="Monitor Wazuh and ELK SIEM alerts, 3 days a week in office in Islamabad.",
        )
    )
    rwp_onsite = evaluate_prefilter(
        _make_job(
            title="Junior VAPT Analyst",
            location="Rawalpindi, Pakistan",
            is_remote=False,
            description="Onsite web and mobile penetration testing.",
        )
    )
    multi_office = evaluate_prefilter(
        _make_job(
            title="Junior Security Analyst",
            location="Lahore, Pakistan",
            is_remote=False,
            description="Hybrid cybersecurity role. We have offices in Lahore and Islamabad.",
        )
    )
    assert isb_hybrid.passed is True
    assert rwp_onsite.passed is True
    assert multi_office.passed is True


def test_rejects_karachi_and_lahore_onsite_hybrid_but_allows_karachi_remote() -> None:
    karachi_onsite = _make_job(
        title="SOC Analyst L1",
        location="Karachi Division, Sindh, Pakistan",
        is_remote=False,
        description="Monitor SIEM alerts onsite at our Karachi SOC.",
    )
    lahore_hybrid = _make_job(
        title="Junior AppSec Engineer",
        location="Hybrid - Lahore, Punjab, Pakistan",
        is_remote=False,
        description="3 days in office in Gulberg Lahore.",
    )
    karachi_remote = _make_job(
        title="SOC Analyst L1 (Remote)",
        location="Karachi, Pakistan (Remote)",
        is_remote=True,
        description="100% remote SOC role open across Pakistan.",
    )

    assert evaluate_prefilter(karachi_onsite).passed is False
    assert evaluate_prefilter(lahore_hybrid).passed is False
    assert evaluate_prefilter(karachi_remote).passed is True


def test_rejects_stale_and_overcrowded_postings_and_boosts_fresh_early_applicants() -> None:
    stale = _make_job(published_at="5 months ago")
    overcrowded = _make_job(applicants_count=95)
    fresh_early = _make_job(published_at="4 hours ago", applicants_count=12)
    older_crowded = _make_job(published_at="2 days ago", applicants_count=55)

    assert evaluate_prefilter(stale, max_job_age_hours=72).passed is False
    assert evaluate_prefilter(overcrowded, max_applicants=60).passed is False

    r_fresh = evaluate_prefilter(fresh_early)
    r_older = evaluate_prefilter(older_crowded)
    assert r_fresh.passed and r_older.passed
    assert r_fresh.priority > r_older.priority + 15
    assert estimate_age_hours("6 hours ago") == 6.0


def test_rejects_foreign_hybrid_onsite_and_geo_locked_roles() -> None:
    nyc_hybrid = _make_job(
        title="Security Engineer Intern",
        location="Hybrid - New York, NY",
        is_remote=False,
        description="Work on AppSec and threat detection.",
    )
    london_onsite = _make_job(
        title="Associate Threat Intelligence Analyst",
        location="London, United Kingdom",
        is_remote=False,
        description="Investigate threat actors and malware.",
    )
    hidden_hybrid = _make_job(
        title="Junior AppSec Engineer",
        location="Remote",
        is_remote=True,
        description="Great role! Note: requires 2 days per week in the office in Austin.",
    )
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
    uk_sc = _make_job(
        location="Remote",
        is_remote=True,
        description="Must hold active SC cleared status for this security analyst role.",
    )

    for job in (nyc_hybrid, london_onsite, hidden_hybrid, tokyo_global, france_remote, us_locked, uk_sc):
        assert evaluate_prefilter(job).passed is False


def test_passes_genuine_foreign_100_percent_remote_role() -> None:
    job = _make_job(
        title="Junior Cybersecurity Analyst",
        location="Europe, APAC, Middle East, Worldwide",
        is_remote=True,
        description="100% remote SOC & vulnerability assessment role open internationally.",
    )
    assert evaluate_prefilter(job).passed is True


def test_rejects_non_cyber_and_ultra_senior_and_invalid_urls() -> None:
    assert evaluate_prefilter(
        _make_job(title="Frontend React Developer", description="React and CSS.", tags=["frontend"])
    ).passed is False
    assert evaluate_prefilter(
        _make_job(title="Armed Security Guard", description="Patrol perimeter.", tags=["security"])
    ).passed is False
    assert evaluate_prefilter(_make_job(title="Chief Information Security Officer (CISO)")).passed is False
    assert evaluate_prefilter(_make_job(url="/relative/path")).passed is False
