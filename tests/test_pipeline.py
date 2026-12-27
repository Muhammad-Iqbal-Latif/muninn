import json
from pathlib import Path

import httpx
import respx

from job_hunter.config import Settings
from job_hunter.matcher import GEMINI_API_BASE
from job_hunter.models import JobPosting
from job_hunter.pipeline import run_pipeline
from job_hunter.sources.base import JobSource


class FakeWorkingSource(JobSource):
    name = "fake_good"

    async def fetch(self, client: httpx.AsyncClient) -> list[JobPosting]:
        return [
            JobPosting(
                source=self.name,
                external_id="1",
                title="Junior Penetration Tester",
                company="BlueSerpent Sec",
                location="Islamabad, Pakistan",
                url="https://example.com/jobs/vapt-isb",
                description="Android, Web, and API VAPT using Burp Suite and OWASP MASVS.",
            ),
            JobPosting(
                source=self.name,
                external_id="2",
                title="AppSec Intern (Supply Chain)",
                company="SocketSec",
                location="Worldwide Remote",
                url="https://jobs.ashbyhq.com/socket/abc-123",
                description="Analyze malicious npm packages and static/dynamic security.",
            ),
            JobPosting(
                source=self.name,
                external_id="3",
                title="Marketing Coordinator",
                company="OtherCo",
                location="Remote",
                url="https://example.com/jobs/marketing",
                description="Run social media campaigns.",
            ),
        ]


class FakeBrokenSource(JobSource):
    name = "fake_broken"

    async def fetch(self, client: httpx.AsyncClient) -> list[JobPosting]:
        raise RuntimeError("Upstream 503 outage")


@respx.mock
async def test_end_to_end_pipeline_queue_drip_and_deduplication(tmp_path: Path) -> None:
    webhook_url = "https://discord.com/api/webhooks/222/token"
    logs_url = "https://discord.com/api/webhooks/222/logs"

    settings = Settings(
        _env_file=None,
        llm_provider="gemini",
        gemini_api_key="test-gemini-key",
        gemini_model="gemini-3.1-flash-lite",
        gemini_fallback_models="",
        discord_webhook_url=webhook_url,
        discord_logs_webhook_url=logs_url,
        discord_user_id="999888777",
        cv_text="Muhammad Iqbal Latif — B.S. Cyber Security, CRTA, VAPT & SOC Intern",
        db_path=tmp_path / "jobs.db",
        llm_request_delay_seconds=0.0,
        max_llm_evaluations_per_run=2,
        max_notifications_per_run=1,
    )

    eval_json = {
        "score": 9,
        "recommended_role_track": "VAPT / Pentesting",
        "work_arrangement": "foreign_remote_eligible",
        "location_eligible": True,
        "location_reason": "Strictly 100% remote and open internationally.",
        "seniority_fit": "great",
        "matching_skills": ["Android VAPT", "Burp Suite", "OWASP MASVS"],
        "missing_skills": ["iOS"],
        "summary": "Direct fit for your Watchium Android/API VAPT internship.",
        "tailored_pitch": "Hey team, saw the posting and I've been doing Android and API VAPT with Burp Suite and OWASP MASVS. Would love to connect if this looks like a fit.",
    }

    gemini_route = respx.post(f"{GEMINI_API_BASE}/gemini-3.1-flash-lite:generateContent").mock(
        return_value=httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": json.dumps(eval_json)}]}}]},
        )
    )
    discord_route = respx.post(webhook_url).mock(return_value=httpx.Response(204))
    logs_route = respx.post(logs_url).mock(return_value=httpx.Response(204))

    sources: list[JobSource] = [FakeWorkingSource(), FakeBrokenSource()]

    # Run 1: evaluates both cyber jobs, drips 1 alert now and leaves 1 pending_notify for next 12-min cycle
    stats1 = await run_pipeline(settings, sources_override=sources)
    assert stats1.total_fetched == 3
    assert stats1.prefilter_rejected == 1
    assert stats1.evaluated_by_llm == 2
    assert stats1.notified_count == 1
    assert stats1.pending_queue_remaining == 1
    assert "fake_broken" in stats1.source_errors
    assert gemini_route.call_count == 2
    assert discord_route.call_count == 1
    assert logs_route.call_count == 1

    # Run 2: deduplicates all 3 fetched listings, 0 new LLM calls, drips the 2nd pending match to Discord!
    stats2 = await run_pipeline(settings, sources_override=sources)
    assert stats2.duplicates_skipped == 3
    assert stats2.evaluated_by_llm == 0
    assert stats2.notified_count == 1
    assert stats2.pending_queue_remaining == 0
    assert gemini_route.call_count == 2
    assert discord_route.call_count == 2

    # Run 3: queue drained -> 0 LLM calls, 0 duplicate Discord alerts
    stats3 = await run_pipeline(settings, sources_override=sources)
    assert stats3.notified_count == 0
    assert discord_route.call_count == 2


@respx.mock
async def test_pipeline_blocks_foreign_hybrid_even_if_llm_gives_high_score(tmp_path: Path) -> None:
    webhook_url = "https://discord.com/api/webhooks/333/token"
    settings = Settings(
        _env_file=None,
        llm_provider="gemini",
        gemini_api_key="test-key",
        gemini_model="gemini-3.1-flash-lite",
        gemini_fallback_models="",
        discord_webhook_url=webhook_url,
        cv_text="Cyber Security CV",
        db_path=tmp_path / "hybrid_guard.db",
        llm_request_delay_seconds=0.0,
    )

    class SingleRemoteLabeledSource(JobSource):
        name = "test"

        async def fetch(self, client: httpx.AsyncClient) -> list[JobPosting]:
            return [
                JobPosting(
                    source=self.name,
                    external_id="h1",
                    title="Junior Security Analyst",
                    company="OverseasCo",
                    location="Remote",
                    is_remote=True,
                    url="https://example.com/jobs/h1",
                    description="SOC analyst role with quarterly office visits required in London.",
                )
            ]

    bad_arrangement = {
        "score": 9,
        "recommended_role_track": "SOC / Incident Response",
        "work_arrangement": "ineligible_foreign_onsite_hybrid",
        "location_eligible": True,  # Even if LLM contradicted itself, pipeline rejects!
        "location_reason": "Requires office visits in London.",
        "seniority_fit": "great",
        "matching_skills": ["SOC"],
        "missing_skills": [],
        "summary": "Requires UK travel.",
        "tailored_pitch": "Hey team, looks cool.",
    }

    respx.post(f"{GEMINI_API_BASE}/gemini-3.1-flash-lite:generateContent").mock(
        return_value=httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": json.dumps(bad_arrangement)}]}}]},
        )
    )
    discord_route = respx.post(webhook_url).mock(return_value=httpx.Response(204))

    stats = await run_pipeline(settings, sources_override=[SingleRemoteLabeledSource()])
    assert stats.evaluated_by_llm == 1
    assert stats.notified_count == 0
    assert discord_route.call_count == 0
