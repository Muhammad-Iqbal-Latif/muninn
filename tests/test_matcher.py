import json

import httpx
import pytest
import respx

from muninn.config import Settings
from muninn.matcher import GEMINI_API_BASE, GROQ_API_URL, JobMatcher
from muninn.models import JobPosting

SAMPLE_EVAL_JSON = {
    "score": 9,
    "recommended_role_track": "SOC / Incident Response",
    "work_arrangement": "islamabad_onsite_hybrid",
    "location_eligible": True,
    "location_reason": "Hybrid in Islamabad, Pakistan.",
    "seniority_fit": "great",
    "matching_skills": ["Wazuh", "ELK", "n8n", "Incident Response"],
    "missing_skills": ["CrowdStrike"],
    "summary": "Direct match for your ITSOLERA SOC internship and Wazuh-n8n automation work.",
    "tailored_pitch": "Hey CyberPK team, saw the Junior SOC role and it lines up well with what I built during my internship at ITSOLERA using Wazuh, ELK, and n8n. Happy to chat if it looks like a fit.",
}


def _sample_job() -> JobPosting:
    return JobPosting(
        source="jsearch",
        external_id="j1",
        title="Junior SOC Analyst",
        company="CyberPK",
        location="Islamabad, Pakistan",
        url="https://example.com/soc",
        description="Monitor Wazuh and ELK alerts, investigate malware traffic.",
    )


@respx.mock
async def test_gemini_matcher_parses_structured_json_and_retries_429() -> None:
    settings = Settings(
        _env_file=None,
        llm_provider="gemini",
        gemini_api_key="test-key-123",
        gemini_model="gemini-3.1-flash-lite",
        gemini_fallback_models="",
    )
    matcher = JobMatcher(settings=settings, cv_text="Muhammad Iqbal Latif — B.S. Cyber Security")
    endpoint = f"{GEMINI_API_BASE}/gemini-3.1-flash-lite:generateContent"

    route = respx.post(endpoint).mock(
        side_effect=[
            httpx.Response(429, headers={"Retry-After": "0"}),
            httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {"text": "internal thinking...", "thought": True},
                                    {"text": json.dumps(SAMPLE_EVAL_JSON)},
                                ]
                            }
                        }
                    ]
                },
            ),
        ]
    )

    async with httpx.AsyncClient() as client:
        result = await matcher.evaluate(client, _sample_job())

    assert route.call_count == 2
    assert route.calls[0].request.headers["x-goog-api-key"] == "test-key-123"
    assert result.score == 9
    assert result.location_eligible is True
    assert "Wazuh" in result.matching_skills


@respx.mock
async def test_gemini_falls_back_on_404_model() -> None:
    settings = Settings(
        _env_file=None,
        llm_provider="gemini",
        gemini_api_key="test-key-123",
        gemini_model="gemini-deprecated",
        gemini_fallback_models="gemini-3.1-flash-lite",
    )
    matcher = JobMatcher(settings=settings, cv_text="CV")

    respx.post(f"{GEMINI_API_BASE}/gemini-deprecated:generateContent").mock(
        return_value=httpx.Response(404, json={"error": {"message": "retired"}})
    )
    fallback_route = respx.post(f"{GEMINI_API_BASE}/gemini-3.1-flash-lite:generateContent").mock(
        return_value=httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": json.dumps(SAMPLE_EVAL_JSON)}]}}]},
        )
    )

    async with httpx.AsyncClient() as client:
        result = await matcher.evaluate(client, _sample_job())

    assert fallback_route.call_count == 1
    assert result.score == 9


@respx.mock
async def test_groq_matcher_strips_markdown_json_fences() -> None:
    settings = Settings(
        _env_file=None,
        llm_provider="groq",
        groq_api_key="groq-test-key",
    )
    matcher = JobMatcher(settings=settings, cv_text="CV text")
    fenced = f"```json\n{json.dumps(SAMPLE_EVAL_JSON)}\n```"

    respx.post(GROQ_API_URL).mock(
        return_value=httpx.Response(
            200,
            json={"choices": [{"message": {"content": fenced}}]},
        )
    )

    async with httpx.AsyncClient() as client:
        result = await matcher.evaluate(client, _sample_job())

    assert result.score == 9
    assert result.seniority_fit == "great"


def test_missing_api_key_raises_clear_error() -> None:
    settings = Settings(_env_file=None, llm_provider="gemini", gemini_api_key="")
    matcher = JobMatcher(settings=settings, cv_text="CV")
    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        matcher.validate_credentials()


@respx.mock
async def test_multi_provider_failover_from_gemini_to_groq() -> None:
    settings = Settings(
        _env_file=None,
        llm_provider="gemini",
        gemini_api_key="gem-key",
        gemini_model="gemini-3.1-flash-lite",
        gemini_fallback_models="",
        groq_api_key="groq-backup-key",
    )
    matcher = JobMatcher(settings=settings, cv_text="CV")

    respx.post(f"{GEMINI_API_BASE}/gemini-3.1-flash-lite:generateContent").mock(
        return_value=httpx.Response(429, headers={"Retry-After": "0"})
    )
    groq_route = respx.post(GROQ_API_URL).mock(
        return_value=httpx.Response(
            200,
            json={"choices": [{"message": {"content": json.dumps(SAMPLE_EVAL_JSON)}}]},
        )
    )

    async with httpx.AsyncClient() as client:
        result = await matcher.evaluate(client, _sample_job(), max_retries=1)

    assert groq_route.call_count == 1
    assert result.score == 9
