import httpx
import respx

from muninn.config import Settings
from muninn.models import JobEvaluation, JobPosting, RunStats
from muninn.notifier import (
    COLOR_DREAM_MATCH,
    COLOR_GOOD_MATCH,
    COLOR_LOGS_WARN,
    DiscordNotifier,
    build_job_webhook_payload,
    build_summary_webhook_payload,
)


def _sample_job() -> JobPosting:
    return JobPosting(
        source="remotive",
        external_id="42",
        title="Junior Red Team Analyst",
        company="OffensiveCorp",
        location="Worldwide Remote",
        url="https://example.com/redteam",
        salary="$2,000/mo",
    )


def _sample_eval(score: int) -> JobEvaluation:
    return JobEvaluation(
        score=score,
        recommended_role_track="Red Team",
        location_eligible=True,
        location_reason="Open worldwide.",
        seniority_fit="great",
        matching_skills=["CRTA", "Active Directory", "Burp Suite"],
        missing_skills=["Go"],
        summary="Excellent match for your CRTA and AD-RTS red team track.",
        tailored_pitch="Hello — I hold the CRTA certification and rank Top 1% on TryHackMe.",
    )


def test_high_score_pings_user_and_uses_green_embed() -> None:
    settings = Settings(
        _env_file=None,
        discord_user_id="1234567890",
        discord_ping_min_score=8,
    )
    payload = build_job_webhook_payload(_sample_job(), _sample_eval(9), settings)
    assert "<@1234567890>" in payload["content"]
    assert payload["allowed_mentions"] == {"users": ["1234567890"]}
    assert payload["embeds"][0]["color"] == COLOR_DREAM_MATCH
    assert payload["avatar_url"].endswith("/assets/logo.png")
    assert payload["embeds"][0]["url"] == "https://example.com/redteam"
    assert "https://example.com/redteam" in payload["embeds"][0]["description"]
    direct_fields = [f for f in payload["embeds"][0]["fields"] if f["name"] == "Direct Job Posting"]
    assert len(direct_fields) == 1
    assert "https://example.com/redteam" in direct_fields[0]["value"]


def test_moderate_score_omits_ping() -> None:
    settings = Settings(
        _env_file=None,
        discord_user_id="1234567890",
        discord_ping_min_score=8,
    )
    payload = build_job_webhook_payload(_sample_job(), _sample_eval(7), settings)
    assert "<@1234567890>" not in payload["content"]
    assert "allowed_mentions" not in payload
    assert payload["embeds"][0]["color"] == COLOR_GOOD_MATCH


@respx.mock
async def test_discord_notifier_retries_on_429() -> None:
    webhook_url = "https://discord.com/api/webhooks/111/secret"
    settings = Settings(_env_file=None, discord_webhook_url=webhook_url)
    notifier = DiscordNotifier(settings)

    route = respx.post(webhook_url).mock(
        side_effect=[
            httpx.Response(429, json={"retry_after": 0.01}),
            httpx.Response(204),
        ]
    )

    async with httpx.AsyncClient() as client:
        sent = await notifier.notify_match(client, _sample_job(), _sample_eval(9))

    assert sent is True
    assert route.call_count == 2


def test_summary_payload_marks_warnings_orange() -> None:
    stats = RunStats(
        sources_queried=["remotive", "remoteok"],
        source_errors={"remoteok": "timeout"},
        total_fetched=20,
        notified_count=2,
    )
    payload = build_summary_webhook_payload(stats)
    assert payload["embeds"][0]["color"] == COLOR_LOGS_WARN
    assert "warnings" in payload["embeds"][0]["title"]
