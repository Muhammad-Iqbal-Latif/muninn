import httpx
import respx

from muninn.sources.adzuna import ADZUNA_API_BASE, AdzunaSource
from muninn.sources.ashby import ASHBY_API_BASE, AshbySource
from muninn.sources.gmail_alerts import parse_alert_email
from muninn.sources.greenhouse import GREENHOUSE_API_BASE, GreenhouseSource
from muninn.sources.himalayas import HIMALAYAS_API_URL, HimalayasSource
from muninn.sources.lever import LEVER_API_BASE, LeverSource
from muninn.sources.reed import REED_API_URL, ReedSource
from muninn.sources.remoteok import REMOTEOK_API_URL, RemoteOKSource
from muninn.sources.remotive import REMOTIVE_API_URL, RemotiveSource
from muninn.sources.rss import RSSSource
from muninn.sources.smartrecruiters import SMARTRECRUITERS_API_BASE, SmartRecruitersSource
from muninn.sources.treg import (
    TREG_CALL_BASE,
    TREG_GLASSDOOR_TOOL,
    TREG_INDEED_TOOL,
    TREG_LINKEDIN_TOOL,
    TregSource,
)
from muninn.sources.treg_dorks import TREG_SERP_ENDPOINT, DorkQuery, TregDorkSource
from muninn.sources.workingnomads import WORKINGNOMADS_API_URL, WorkingNomadsSource


@respx.mock
async def test_remotive_source_deduplicates_across_search_terms() -> None:
    job_payload = {
        "jobs": [
            {
                "id": 999,
                "url": "https://remotive.com/remote-jobs/security/999",
                "title": "Junior Security Analyst",
                "company_name": "ShieldIO",
                "candidate_required_location": "Worldwide",
                "description": "<p>Monitor <b>SIEM</b> alerts.</p>",
                "tags": ["security"],
            }
        ]
    }
    respx.get(REMOTIVE_API_URL).mock(return_value=httpx.Response(200, json=job_payload))

    async with httpx.AsyncClient() as client:
        jobs = await RemotiveSource().fetch(client)

    assert len(jobs) == 1
    assert jobs[0].title == "Junior Security Analyst"
    assert "Monitor SIEM alerts." in jobs[0].description


@respx.mock
async def test_remoteok_prefers_direct_url_and_skips_legal_row() -> None:
    respx.get(REMOTEOK_API_URL).mock(
        return_value=httpx.Response(
            200,
            json=[
                {"legal": "RemoteOK API terms"},
                {
                    "id": "55",
                    "position": "AppSec Intern",
                    "company": "SecStartup",
                    "location": "Worldwide",
                    "url": "https://remoteok.com/remote-jobs/55",
                    "apply_url": "https://remoteok.com/l/55",
                    "description": "API and Android security testing.",
                    "tags": ["appsec"],
                    "salary_min": 15000,
                    "salary_max": 25000,
                },
            ],
        )
    )

    async with httpx.AsyncClient() as client:
        jobs = await RemoteOKSource().fetch(client)

    assert len(jobs) == 1
    assert jobs[0].url == "https://remoteok.com/remote-jobs/55"
    assert jobs[0].salary == "$15000 - $25000"


@respx.mock
async def test_himalayas_empty_restrictions_means_worldwide() -> None:
    respx.get(HIMALAYAS_API_URL).mock(
        side_effect=[
            httpx.Response(
                200,
                json={
                    "jobs": [
                        {
                            "guid": "h-1",
                            "title": "SOC Automation Engineer",
                            "companyName": "CloudSec",
                            "locationRestrictions": [],
                            "applicationLink": "https://himalayas.app/jobs/h-1",
                            "description": "Wazuh and SOAR.",
                        }
                    ]
                },
            ),
            httpx.Response(200, json={"jobs": []}),
        ]
    )

    async with httpx.AsyncClient() as client:
        jobs = await HimalayasSource().fetch(client)

    assert len(jobs) == 1
    assert jobs[0].location == "Worldwide"


@respx.mock
async def test_workingnomads_parses_remote_listings() -> None:
    respx.get(WORKINGNOMADS_API_URL).mock(
        return_value=httpx.Response(
            200,
            json=[
                {
                    "url": "https://www.workingnomads.com/job/go/2115893/",
                    "title": "Junior Cybersecurity Analyst",
                    "company_name": "NomadSec",
                    "location": "Europe, APAC, Middle East, USA",
                    "category_name": "System Administration",
                    "tags": "security,linux,siem",
                    "description": "<p>Remote SOC &amp; threat hunting.</p>",
                    "pub_date": "2026-12-27",
                }
            ],
        )
    )

    async with httpx.AsyncClient() as client:
        jobs = await WorkingNomadsSource().fetch(client)

    assert len(jobs) == 1
    assert jobs[0].company == "NomadSec"
    assert "security" in jobs[0].tags


@respx.mock
async def test_greenhouse_compact_board_returns_direct_url() -> None:
    respx.get(f"{GREENHOUSE_API_BASE}/bishopfox/jobs").mock(
        return_value=httpx.Response(
            200,
            json={
                "jobs": [
                    {
                        "id": 7623770,
                        "title": "Junior Penetration Tester",
                        "absolute_url": "https://www.bishopfox.com/jobs?gh_jid=7623770",
                        "location": {"name": "Remote - US / Global"},
                        "content": "<p>Web and API penetration testing.</p>",
                        "departments": [{"name": "Offensive Security"}],
                    }
                ]
            },
        )
    )

    async with httpx.AsyncClient() as client:
        jobs = await GreenhouseSource(["bishopfox"]).fetch(client)

    assert len(jobs) == 1
    assert jobs[0].canonical_url == "https://www.bishopfox.com/jobs?gh_jid=7623770"
    assert jobs[0].source == "greenhouse:bishopfox"


@respx.mock
async def test_ashby_board_extracts_direct_url_and_compensation() -> None:
    respx.get(f"{ASHBY_API_BASE}/socket").mock(
        return_value=httpx.Response(
            200,
            json={
                "jobs": [
                    {
                        "id": "abc-123",
                        "title": "Security Researcher (npm Supply Chain)",
                        "jobUrl": "https://jobs.ashbyhq.com/socket/abc-123",
                        "location": "Remote",
                        "isRemote": True,
                        "descriptionPlain": "Analyze malicious npm packages.",
                        "compensation": {"compensationTierSummary": "$120K - $150K"},
                        "department": "Security Research",
                    }
                ]
            },
        )
    )

    async with httpx.AsyncClient() as client:
        jobs = await AshbySource(["socket"]).fetch(client)

    assert len(jobs) == 1
    assert jobs[0].url == "https://jobs.ashbyhq.com/socket/abc-123"
    assert jobs[0].salary == "$120K - $150K"


@respx.mock
async def test_lever_and_smartrecruiters_filter_cyber_titles() -> None:
    respx.get(f"{LEVER_API_BASE}/palantir").mock(
        return_value=httpx.Response(
            200,
            json=[
                {
                    "id": "l-1",
                    "text": "Information Security Engineer - Intern",
                    "hostedUrl": "https://jobs.lever.co/palantir/l-1",
                    "categories": {"location": "London, UK", "team": "InfoSec"},
                    "descriptionPlain": "Offensive and defensive security.",
                },
                {
                    "id": "l-2",
                    "text": "Office Coordinator",
                    "hostedUrl": "https://jobs.lever.co/palantir/l-2",
                    "categories": {"location": "London, UK"},
                },
            ],
        )
    )
    respx.get(f"{SMARTRECRUITERS_API_BASE}/Wise/postings").mock(
        return_value=httpx.Response(
            200,
            json={
                "content": [
                    {
                        "id": "sr-1",
                        "name": "Junior SOC Analyst",
                        "company": {"name": "Wise"},
                        "location": {"city": "London", "country": "gb", "remote": False},
                    }
                ]
            },
        )
    )
    respx.get(f"{SMARTRECRUITERS_API_BASE}/Wise/postings/sr-1").mock(
        return_value=httpx.Response(
            200,
            json={
                "postingUrl": "https://jobs.smartrecruiters.com/Wise/sr-1",
                "jobAd": {"sections": {"jobDescription": {"text": "<p>SIEM &amp; IR.</p>"}}},
            },
        )
    )

    async with httpx.AsyncClient() as client:
        lever_jobs = await LeverSource(["palantir"]).fetch(client)
        sr_jobs = await SmartRecruitersSource(["Wise"]).fetch(client)

    assert len(lever_jobs) == 1
    assert lever_jobs[0].url == "https://jobs.lever.co/palantir/l-1"
    assert len(sr_jobs) == 1
    assert sr_jobs[0].url == "https://jobs.smartrecruiters.com/Wise/sr-1"


@respx.mock
async def test_adzuna_and_reed_uk_us_adapters() -> None:
    respx.get(f"{ADZUNA_API_BASE}/gb/search/1").mock(
        return_value=httpx.Response(
            200,
            json={
                "results": [
                    {
                        "id": "az1",
                        "title": "Junior Cyber Security Analyst",
                        "company": {"display_name": "UK Cyber Ltd"},
                        "location": {"display_name": "London, UK"},
                        "redirect_url": "https://www.adzuna.co.uk/jobs/details/az1",
                        "description": "SOC & SIEM monitoring.",
                        "salary_min": 35000,
                        "salary_max": 45000,
                    }
                ]
            },
        )
    )
    respx.get(REED_API_URL).mock(
        return_value=httpx.Response(
            200,
            json={
                "results": [
                    {
                        "jobId": 55501,
                        "jobTitle": "Junior Penetration Tester",
                        "employerName": "London VAPT",
                        "locationName": "London",
                        "jobUrl": "https://www.reed.co.uk/jobs/55501",
                        "jobDescription": "Web & API pentesting.",
                        "minimumSalary": 38000,
                        "maximumSalary": 48000,
                        "currency": "GBP",
                    }
                ]
            },
        )
    )

    async with httpx.AsyncClient() as client:
        az = await AdzunaSource("id", "key", ["gb"], ["cybersecurity"]).fetch(client)
        rd = await ReedSource("reed-key", ["penetration tester"]).fetch(client)

    assert len(az) == 1
    assert az[0].salary == "35000 - 45000 GBP"
    assert len(rd) == 1
    assert rd[0].url == "https://www.reed.co.uk/jobs/55501"


@respx.mock
async def test_rss_source_splits_wwr_company_and_title() -> None:
    feed_url = "https://example.com/jobs.rss"
    xml = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel>
      <item>
        <title>CyberSecCo: Junior Penetration Tester</title>
        <link>https://example.com/jobs/pentester</link>
        <description>&lt;p&gt;Web and mobile VAPT.&lt;/p&gt;</description>
        <region>Anywhere in the World</region>
      </item>
    </channel></rss>"""
    respx.get(feed_url).mock(return_value=httpx.Response(200, text=xml))

    async with httpx.AsyncClient() as client:
        jobs = await RSSSource([feed_url]).fetch(client)

    assert len(jobs) == 1
    assert jobs[0].company == "CyberSecCo"
    assert jobs[0].title == "Junior Penetration Tester"


def test_gmail_alert_parser_extracts_linkedin_and_ignores_unsubscribe() -> None:
    html = """
    <html><body>
      <div>
        <a href="https://www.linkedin.com/comm/jobs/view/1234567890">Junior SOC Analyst</a>
        <span>Islamabad, Pakistan</span>
      </div>
      <a href="https://www.linkedin.com/comm/jobs/view/999999">Unsubscribe</a>
    </body></html>
    """
    jobs = parse_alert_email(
        subject='New jobs for "cybersecurity" in Islamabad',
        sender="LinkedIn Job Alerts <jobalerts-noreply@linkedin.com>",
        html_body=html,
        text_body="Junior SOC Analyst Islamabad",
    )
    assert len(jobs) == 1
    assert jobs[0].title == "Junior SOC Analyst"
    assert jobs[0].location == "Islamabad, Pakistan"


@respx.mock
async def test_treg_source_fetches_free_linkedin_glassdoor_and_indeed() -> None:
    li_route = respx.post(f"{TREG_CALL_BASE}/{TREG_LINKEDIN_TOOL}").mock(
        return_value=httpx.Response(
            200,
            json={
                "rows": [
                    {
                        "job_id": "4506862626",
                        "title": "Junior SOC Analyst",
                        "company": "10Pearls",
                        "location": "Islamabad, Pakistan",
                        "description": "Monitor Wazuh & ELK alerts in Islamabad.",
                        "seniority": "Entry level",
                        "url": "https://pk.linkedin.com/jobs/view/4506862626",
                        "posted_on": "2027-01-01",
                    }
                ]
            },
        )
    )
    respx.post(f"{TREG_CALL_BASE}/{TREG_GLASSDOOR_TOOL}").mock(
        return_value=httpx.Response(
            200,
            json={
                "rows": [
                    {
                        "job_id": "gd1",
                        "title": "AppSec Intern",
                        "employer": "GlobalSec",
                        "location": "Remote",
                        "remote": True,
                        "salary": "USD 60,000",
                        "url": "https://www.glassdoor.com/job-listing/gd1",
                    }
                ]
            },
        )
    )
    respx.post(f"{TREG_CALL_BASE}/{TREG_INDEED_TOOL}").mock(
        return_value=httpx.Response(
            200,
            json={
                "rows": [
                    {
                        "jobkey": "in1",
                        "title": "Junior Penetration Tester",
                        "company": "RedOps",
                        "location": "Remote",
                        "remote": True,
                        "snippet": "Web & API pentesting.",
                        "url": "https://www.indeed.com/viewjob?jk=in1",
                    }
                ]
            },
        )
    )

    src = TregSource(
        token="treg-test-token",
        linkedin_queries=({"query": "SOC analyst", "location": "Islamabad", "limit": 5},),
        glassdoor_queries=({"query": "cybersecurity", "remote": True, "limit": 5},),
        indeed_queries=({"query": "pentester", "location": "Remote", "limit": 5},),
    )
    async with httpx.AsyncClient() as client:
        jobs = await src.fetch(client)

    assert li_route.calls[0].request.headers["X-Treg-Token"] == "treg-test-token"
    assert len(jobs) == 3
    assert jobs[0].source == "treg:linkedin"
    assert jobs[0].location == "Islamabad, Pakistan"
    assert jobs[1].source == "treg:glassdoor"
    assert jobs[2].source == "treg:indeed"


@respx.mock
async def test_treg_dork_source_parses_linkedin_and_filters_non_job_domains() -> None:
    serp_route = respx.get(TREG_SERP_ENDPOINT).mock(
        return_value=httpx.Response(
            200,
            json={
                "rows": [
                    {
                        "title": "CyberShield hiring Junior SOC Analyst in Islamabad | LinkedIn",
                        "url": "https://pk.linkedin.com/jobs/view/junior-soc-analyst-at-cybershield-999111",
                        "snippet": "Islamabad, Pakistan • 8 hours ago • Be among the first 25 applicants. Wazuh and ELK.",
                    },
                    {
                        "title": "Random Blog Post About Cybersecurity",
                        "url": "https://randomblog.example.com/cybersecurity-guide",
                        "snippet": "Not a real job board.",
                    },
                    {
                        "title": "SOC Analyst jobs in Islamabad",
                        "url": "https://pk.indeed.com/q-soc-analyst-l-islamabad-jobs.html",
                        "snippet": "Search aggregator page, not an individual job posting.",
                    },
                ]
            },
        )
    )

    dork = DorkQuery(
        label="linkedin-isb-24h",
        query='site:linkedin.com/jobs/view "SOC analyst" "Islamabad"',
        time_filter="day",
        country="pk",
        default_location="Islamabad, Pakistan",
        default_remote=False,
        allowed_path_hint="/jobs/view",
    )
    async with httpx.AsyncClient() as client:
        jobs = await TregDorkSource("treg-key", queries=(dork,)).fetch(client)

    assert serp_route.calls[0].request.headers["X-Treg-Token"] == "treg-key"
    assert len(jobs) == 1
    assert jobs[0].title == "Junior SOC Analyst"
    assert jobs[0].company == "CyberShield"
    assert jobs[0].applicants_count == 15
    assert jobs[0].source == "dork:linkedin-isb-24h"
