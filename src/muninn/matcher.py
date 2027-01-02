from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Any

import httpx

from muninn.config import Settings
from muninn.models import JobEvaluation, JobPosting

logger = logging.getLogger(__name__)

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"
OPENROUTER_API_URL = "https://openrouter.ai/api/v1/chat/completions"

GEMINI_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "score": {"type": "INTEGER"},
        "recommended_role_track": {"type": "STRING"},
        "work_arrangement": {
            "type": "STRING",
            "enum": [
                "islamabad_onsite_hybrid",
                "remote_eligible",
                "ineligible_non_isb_onsite_hybrid",
                "ineligible_geo_locked",
            ],
        },
        "location_eligible": {"type": "BOOLEAN"},
        "location_reason": {"type": "STRING"},
        "seniority_fit": {
            "type": "STRING",
            "enum": ["great", "stretch", "too_senior"],
        },
        "matching_skills": {
            "type": "ARRAY",
            "items": {"type": "STRING"},
        },
        "missing_skills": {
            "type": "ARRAY",
            "items": {"type": "STRING"},
        },
        "summary": {"type": "STRING"},
        "tailored_pitch": {"type": "STRING"},
    },
    "required": [
        "score",
        "recommended_role_track",
        "work_arrangement",
        "location_eligible",
        "location_reason",
        "seniority_fit",
        "matching_skills",
        "missing_skills",
        "summary",
        "tailored_pitch",
    ],
}


def _strip_json_fences(raw: str) -> str:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def build_prompt(cv_text: str, job: JobPosting, settings: Settings) -> tuple[str, str]:
    """Build system and user prompts for strict location review and casual human cover notes."""
    target_roles = "\n".join(f"- {role}" for role in settings.target_roles)

    system_prompt = (
        "You are an honest, detail-oriented cybersecurity career advisor reviewing a job posting "
        "from top to bottom (including the fine print at the bottom of the description) for a candidate "
        f"living in {settings.candidate_city}, {settings.candidate_country}. "
        "Return ONLY valid JSON matching the exact schema requested.\n\n"
        "STRICT LOCATION & WORK ARRANGEMENT RULES (READ THE ENTIRE DESCRIPTION CAREFULLY):\n"
        f"1. The candidate lives in {settings.candidate_city}, {settings.candidate_country} and CANNOT commute to Karachi/Lahore or relocate abroad.\n"
        "2. Onsite or Hybrid is ONLY eligible in Islamabad or Rawalpindi (OR if the description explicitly states the company has an office in Islamabad/Rawalpindi where the candidate can work):\n"
        "   - If onsite/hybrid in Islamabad or Rawalpindi (or company offers an Islamabad office option) -> work_arrangement='islamabad_onsite_hybrid', location_eligible=true.\n"
        "3. Everywhere else — INCLUDING Karachi, Lahore, Faisalabad, Multan, Peshawar, AND ALL foreign countries (US, UK, EU, Canada, Australia, UAE, Singapore, etc.):\n"
        "   - MUST BE STRICTLY 100% REMOTE with NO office visits, NO hybrid days, NO commuting, and NO country-residency lock!\n"
        "   - If a role in Karachi, Lahore, or abroad is Onsite, Hybrid, In-office, 1-5 days/week in office, or requires relocation -> "
        "set work_arrangement='ineligible_non_isb_onsite_hybrid', location_eligible=false, and cap score <= 4.\n"
        "   - If a foreign role is remote BUT requires US/UK/EU/Canada/Australia residency, local work authorization, "
        "citizenship, or security clearance (Secret/TS-SCI/SC/DV) -> "
        "set work_arrangement='ineligible_geo_locked', location_eligible=false, and cap score <= 4.\n"
        "   - ONLY set work_arrangement='remote_eligible' and location_eligible=true when the role is "
        "genuinely 100% remote and open to a candidate working remotely from Islamabad, Pakistan.\n\n"
        "SENIORITY & SCORING RULES:\n"
        "4. Candidate profile: B.S. Cyber Security undergraduate (graduating July 2027) with Android/API VAPT "
        "internship (Watchium), SOC/Wazuh-n8n internship (ITSOLERA), CRTA cert, TryHackMe Top 1%, and "
        "DeepGuard npm supply-chain ML FYP. Mark intern/junior/associate/entry/early-career roles as 'great', "
        "2-3 yr roles as 'stretch', and 5+ yr / senior / staff / lead / manager / architect roles as 'too_senior'.\n"
        "5. Score honestly 1-10 (9-10 = near-perfect junior cyber fit + strictly eligible location; "
        "7-8 = strong fit worth applying; <=6 = weak fit, too senior, or location ineligible).\n\n"
        "CASUAL, HUMAN-SOUNDING COVER NOTE RULES (tailored_pitch):\n"
        "6. Write tailored_pitch as a short, natural, casual 3-4 sentence note written specifically for "
        "THIS job and THIS company — like a real college senior sending a friendly, direct message to a hiring manager.\n"
        "7. NEVER sound like AI! Strictly FORBIDDEN phrases and habits:\n"
        "   - NEVER use: 'Dear Hiring Manager', 'I am writing to express', 'thrilled', 'excited to apply', "
        "'passionate about', 'leverage', 'spearhead', 'delve', 'cutting-edge', 'dynamic', 'robust', "
        "'synergy', 'testament', 'aligns seamlessly', 'foster', 'eager to contribute', or 'Sincerely'.\n"
        "   - Avoid em-dashes (—) and stiff corporate filler.\n"
        "   - Use natural contractions (I'm, I've, I'd), plain everyday English, and a casual opener "
        "(e.g. 'Hey <Company> team,' or 'Hi, saw the <Role> opening...').\n"
        "   - Reference 1-2 concrete things from the CV that directly match THIS specific role's stack "
        "(e.g., building a Wazuh + n8n pipeline at ITSOLERA, Android/API pentesting at Watchium, "
        "DeepGuard npm malware detection, or CRTA/TryHackMe) and close casually (e.g. 'Happy to share more or jump on a quick call if this looks like a fit.').\n"
        "8. Keep matching_skills <= 6 items, missing_skills <= 5 items, and summary <= 2 concise sentences."
    )

    user_prompt = (
        f"### TARGET ROLE TRACKS\n{target_roles}\n\n"
        f"### CANDIDATE CV\n{cv_text[:7000]}\n\n"
        "### FULL JOB POSTING (CHECK EVERY LINE FOR HYBRID/ONSITE OR COUNTRY RESTRICTIONS)\n"
        f"Title: {job.title}\n"
        f"Company: {job.company}\n"
        f"Location: {job.location}\n"
        f"Remote flag: {job.is_remote}\n"
        f"Salary: {job.salary or 'Not listed'}\n"
        f"Posted: {job.published_at or 'Unknown'}\n"
        f"Applicants: {job.applicants_count if job.applicants_count is not None else 'Unknown'}\n"
        f"Tags: {', '.join(job.tags) if job.tags else 'None'}\n"
        f"Source: {job.source}\n"
        f"URL: {job.url}\n\n"
        f"Full Description:\n{job.description[:14000]}\n\n"
        "Return a single JSON object with keys: "
        "score, recommended_role_track, work_arrangement, location_eligible, location_reason, "
        "seniority_fit, matching_skills, missing_skills, summary, tailored_pitch."
    )
    return system_prompt, user_prompt


class JobMatcher:
    """Async structured-output LLM matcher supporting Gemini, Groq, OpenRouter, and Ollama."""

    def __init__(self, settings: Settings, cv_text: str) -> None:
        self.settings = settings
        self.cv_text = cv_text

    def validate_credentials(self) -> None:
        provider = self.settings.llm_provider
        if provider == "gemini" and not self.settings.gemini_api_key:
            raise ValueError(
                "GEMINI_API_KEY is not set. Create a free key at https://aistudio.google.com/apikey "
                "and add it to .env (or GitHub Secrets)."
            )
        if provider == "groq" and not self.settings.groq_api_key:
            raise ValueError("GROQ_API_KEY is not set for LLM_PROVIDER=groq.")
        if provider == "openrouter" and not self.settings.openrouter_api_key:
            raise ValueError("OPENROUTER_API_KEY is not set for LLM_PROVIDER=openrouter.")

    def _provider_chain(self) -> list[str]:
        """Primary provider first, followed by any other providers with configured credentials."""
        primary = self.settings.llm_provider
        chain = [primary]
        if primary != "gemini" and self.settings.gemini_api_key:
            chain.append("gemini")
        if primary != "groq" and self.settings.groq_api_key:
            chain.append("groq")
        if primary != "openrouter" and self.settings.openrouter_api_key:
            chain.append("openrouter")
        return chain

    async def evaluate(
        self,
        client: httpx.AsyncClient,
        job: JobPosting,
        max_retries: int = 3,
    ) -> JobEvaluation:
        self.validate_credentials()
        system_prompt, user_prompt = build_prompt(self.cv_text, job, self.settings)

        providers = self._provider_chain()
        last_error: Exception | None = None

        for prov_idx, provider in enumerate(providers):
            has_next_provider = prov_idx < len(providers) - 1
            models_to_try = self.settings.gemini_model_candidates if provider == "gemini" else [""]

            for model_idx, gemini_model in enumerate(models_to_try):
                has_fallback = model_idx < len(models_to_try) - 1
                for attempt in range(1, max_retries + 1):
                    try:
                        if provider == "gemini":
                            raw_text = await self._call_gemini(
                                client, system_prompt, user_prompt, model_name=gemini_model
                            )
                        else:
                            raw_text = await self._call_openai_compat(
                                client, system_prompt, user_prompt, provider_override=provider
                            )

                        cleaned = _strip_json_fences(raw_text)
                        return JobEvaluation.model_validate_json(cleaned)
                    except httpx.HTTPStatusError as exc:
                        last_error = exc
                        status = exc.response.status_code
                        if status == 404 and has_fallback:
                            logger.warning(
                                "Gemini model '%s' returned 404; falling back to '%s'",
                                gemini_model,
                                models_to_try[model_idx + 1],
                            )
                            break
                        if status in (429, 500, 502, 503, 504) and attempt < max_retries:
                            retry_after = exc.response.headers.get("Retry-After")
                            delay = (
                                float(retry_after)
                                if retry_after and retry_after.isdigit()
                                else 2.0**attempt
                            )
                            logger.warning(
                                "LLM API (%s) returned %s on attempt %d/%d; retrying in %.1fs",
                                gemini_model or provider,
                                status,
                                attempt,
                                max_retries,
                                delay,
                            )
                            await asyncio.sleep(min(delay, 30.0))
                            continue
                        if status in (429, 500, 502, 503, 504) and has_fallback:
                            logger.warning(
                                "Gemini model '%s' exhausted retries (%s); falling back to '%s'",
                                gemini_model,
                                status,
                                models_to_try[model_idx + 1],
                            )
                            break
                        if has_next_provider:
                            logger.warning(
                                "Provider '%s' failed (%s); failing over to '%s'",
                                provider,
                                status,
                                providers[prov_idx + 1],
                            )
                            break
                        raise
                    except (json.JSONDecodeError, ValueError) as exc:
                        last_error = exc
                        if attempt < max_retries:
                            logger.warning(
                                "Malformed LLM JSON on attempt %d/%d (%s); retrying...",
                                attempt,
                                max_retries,
                                exc,
                            )
                            await asyncio.sleep(1.5)
                            continue
                        if has_next_provider:
                            break
                        raise

        assert last_error is not None
        raise last_error

    async def _call_gemini(
        self,
        client: httpx.AsyncClient,
        system_prompt: str,
        user_prompt: str,
        model_name: str | None = None,
    ) -> str:
        model = model_name or self.settings.gemini_model
        url = f"{GEMINI_API_BASE}/{model}:generateContent"
        payload = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "temperature": 0.2,
                "responseMimeType": "application/json",
                "responseSchema": GEMINI_RESPONSE_SCHEMA,
            },
        }
        resp = await client.post(
            url,
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": self.settings.gemini_api_key,
            },
            json=payload,
        )
        resp.raise_for_status()
        data = resp.json()
        candidates = data.get("candidates") or []
        if not candidates:
            raise ValueError(f"Gemini returned no candidates: {data}")
        parts = candidates[0].get("content", {}).get("parts") or []
        text = "".join(str(p.get("text", "")) for p in parts if not p.get("thought")).strip()
        if not text:
            raise ValueError("Gemini returned empty response text.")
        return text

    async def _call_openai_compat(
        self,
        client: httpx.AsyncClient,
        system_prompt: str,
        user_prompt: str,
        provider_override: str | None = None,
    ) -> str:
        provider = provider_override or self.settings.llm_provider
        headers: dict[str, str] = {"Content-Type": "application/json"}

        if provider == "groq":
            url = GROQ_API_URL
            model = self.settings.groq_model
            headers["Authorization"] = f"Bearer {self.settings.groq_api_key}"
        elif provider == "openrouter":
            url = OPENROUTER_API_URL
            model = self.settings.openrouter_model
            headers["Authorization"] = f"Bearer {self.settings.openrouter_api_key}"
            headers["HTTP-Referer"] = "https://github.com/Muhammad-Iqbal-Latif/muninn"
            headers["X-Title"] = "Muninn"
        else:
            url = f"{self.settings.ollama_base_url.rstrip('/')}/chat/completions"
            model = self.settings.ollama_model

        payload = {
            "model": model,
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        resp = await client.post(url, headers=headers, json=payload)
        resp.raise_for_status()
        data = resp.json()
        choices = data.get("choices") or []
        if not choices:
            raise ValueError(f"{provider} returned no choices: {data}")
        return str(choices[0]["message"]["content"]).strip()
