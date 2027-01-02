from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime
from typing import Any

import httpx

from muninn.config import Settings
from muninn.models import JobEvaluation, JobPosting, RunStats

logger = logging.getLogger(__name__)

COLOR_DREAM_MATCH = 0x2ECC71  # Green (9-10)
COLOR_STRONG_MATCH = 0x1ABC9C  # Teal (8)
COLOR_GOOD_MATCH = 0x5865F2  # Discord Blurple (<=7)
COLOR_LOGS_OK = 0x3498DB  # Blue
COLOR_LOGS_WARN = 0xE67E22  # Orange
MUNINN_AVATAR_URL = "https://raw.githubusercontent.com/Muhammad-Iqbal-Latif/muninn/main/assets/logo.png"


def _truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 3].rstrip() + "..."


def _score_color(score: int) -> int:
    if score >= 9:
        return COLOR_DREAM_MATCH
    if score >= 8:
        return COLOR_STRONG_MATCH
    return COLOR_GOOD_MATCH


def build_job_webhook_payload(
    job: JobPosting,
    evaluation: JobEvaluation,
    settings: Settings,
) -> dict[str, Any]:
    """Build a Discord Webhook payload with a rich color-coded embed and optional @ping."""
    should_ping = (
        bool(settings.discord_user_id.strip())
        and evaluation.score >= settings.discord_ping_min_score
    )
    ping_prefix = f"<@{settings.discord_user_id.strip()}> " if should_ping else ""
    tier_label = (
        "TOP MATCH" if evaluation.score >= 9 else ("STRONG MATCH" if evaluation.score >= 8 else "NEW MATCH")
    )
    content = f"{ping_prefix}**[{evaluation.score}/10 — {tier_label}]** {job.title} @ {job.company}"

    matching = ", ".join(evaluation.matching_skills) if evaluation.matching_skills else "—"
    missing = ", ".join(evaluation.missing_skills) if evaluation.missing_skills else "None major"
    seniority_map = {
        "great": "Great Fit (Intern / Junior)",
        "stretch": "Stretch Role",
        "too_senior": "Too Senior",
    }
    arrangement_map = {
        "islamabad_onsite_hybrid": "Islamabad / Rawalpindi (Onsite / Hybrid)",
        "remote_eligible": "100% Remote (Open from Islamabad)",
        "pakistan_onsite_hybrid": "Pakistan (Onsite / Hybrid)",
        "pakistan_remote": "100% Remote (Pakistan)",
        "foreign_remote_eligible": "100% Remote (International)",
        "ineligible_non_isb_onsite_hybrid": "Non-Islamabad Onsite/Hybrid",
        "ineligible_foreign_onsite_hybrid": "Foreign Onsite/Hybrid",
        "ineligible_geo_locked": "Geo-Locked",
    }

    fields: list[dict[str, Any]] = [
        {"name": "Company", "value": _truncate(job.company, 200), "inline": True},
        {"name": "Role Track", "value": _truncate(evaluation.recommended_role_track, 200), "inline": True},
        {"name": "Match Score", "value": f"**{evaluation.score}/10** ({seniority_map[evaluation.seniority_fit]})", "inline": True},
        {
            "name": "Location & Work Mode",
            "value": _truncate(
                f"**{arrangement_map.get(evaluation.work_arrangement, evaluation.work_arrangement)}** — {job.location}\n"
                f"_{evaluation.location_reason}_",
                1000,
            ),
            "inline": False,
        },
        {"name": "Matching Skills", "value": _truncate(matching, 1000), "inline": True},
        {"name": "Skill Gaps", "value": _truncate(missing, 1000), "inline": True},
    ]

    if job.salary:
        fields.append({"name": "Salary", "value": _truncate(job.salary, 200), "inline": True})

    freshness_parts: list[str] = []
    if job.published_at:
        freshness_parts.append(f"Posted: {job.published_at}")
    if job.applicants_count is not None:
        badge = " (Early Applicant!)" if job.applicants_count <= 25 else ""
        freshness_parts.append(f"{job.applicants_count} applicants{badge}")
    if freshness_parts:
        fields.append(
            {
                "name": "Freshness & Competition",
                "value": _truncate(" • ".join(freshness_parts), 200),
                "inline": True,
            }
        )

    fields.append(
        {
            "name": "Direct Job Posting",
            "value": _truncate(f"[Click here to open the job posting & apply]({job.canonical_url})", 1000),
            "inline": False,
        }
    )

    fields.append(
        {
            "name": "Casual Cover Note (Edit & Send)",
            "value": _truncate(f"```\n{evaluation.tailored_pitch}\n```", 1020),
            "inline": False,
        }
    )

    embed = {
        "title": _truncate(f"{job.title} — {job.company}", 250),
        "url": job.canonical_url,
        "description": _truncate(
            f"{evaluation.summary}\n\n**Apply Directly:** [{job.title} @ {job.company}]({job.canonical_url})",
            2000,
        ),
        "color": _score_color(evaluation.score),
        "fields": fields,
        "footer": {"text": f"Source: {job.source} • Muninn"},
        "timestamp": datetime.now(UTC).isoformat(),
    }

    payload: dict[str, Any] = {
        "username": "Muninn",
        "avatar_url": MUNINN_AVATAR_URL,
        "content": _truncate(content, 1900),
        "embeds": [embed],
    }
    if should_ping:
        payload["allowed_mentions"] = {"users": [settings.discord_user_id.strip()]}
    return payload


def build_summary_webhook_payload(stats: RunStats) -> dict[str, Any]:
    """Build a compact run-summary embed for an optional #run-logs Discord channel."""
    has_errors = bool(stats.source_errors) or stats.llm_errors > 0
    fields = [
        {"name": "Sources", "value": ", ".join(stats.sources_queried) or "None", "inline": False},
        {"name": "Fetched", "value": str(stats.total_fetched), "inline": True},
        {"name": "Duplicates", "value": str(stats.duplicates_skipped), "inline": True},
        {"name": "Prefiltered Out", "value": str(stats.prefilter_rejected), "inline": True},
        {"name": "LLM Evaluated", "value": str(stats.evaluated_by_llm), "inline": True},
        {"name": "Notified", "value": str(stats.notified_count), "inline": True},
        {"name": "High Priority", "value": str(stats.high_priority_count), "inline": True},
    ]
    if stats.source_errors:
        err_text = "\n".join(f"• **{k}**: {v}" for k, v in stats.source_errors.items())
        fields.append({"name": "Source Errors", "value": _truncate(err_text, 1000), "inline": False})
    if stats.llm_errors:
        fields.append({"name": "LLM Errors", "value": str(stats.llm_errors), "inline": True})

    return {
        "username": "Muninn • Logs",
        "avatar_url": MUNINN_AVATAR_URL,
        "embeds": [
            {
                "title": "Muninn Scout Run Completed" + (" (with warnings)" if has_errors else ""),
                "color": COLOR_LOGS_WARN if has_errors else COLOR_LOGS_OK,
                "fields": fields,
                "timestamp": stats.finished_at or datetime.now(UTC).isoformat(),
            }
        ],
    }


class DiscordNotifier:
    """Sends rich job match alerts and run summaries to Discord Webhooks."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def _post_webhook(
        self,
        client: httpx.AsyncClient,
        webhook_url: str,
        payload: dict[str, Any],
        max_retries: int = 3,
    ) -> None:
        for attempt in range(1, max_retries + 1):
            resp = await client.post(webhook_url, json=payload)
            if resp.status_code == 429 and attempt < max_retries:
                retry_after = 1.5
                try:
                    retry_after = float(resp.json().get("retry_after", 1.5))
                except Exception:
                    pass
                logger.warning("Discord webhook rate limited; sleeping %.2fs", retry_after)
                await asyncio.sleep(min(retry_after + 0.25, 15.0))
                continue
            resp.raise_for_status()
            return

    async def notify_match(
        self,
        client: httpx.AsyncClient,
        job: JobPosting,
        evaluation: JobEvaluation,
    ) -> bool:
        if not self.settings.discord_webhook_url:
            logger.warning("DISCORD_WEBHOOK_URL is not configured; skipping Discord notification.")
            return False
        payload = build_job_webhook_payload(job, evaluation, self.settings)
        await self._post_webhook(client, self.settings.discord_webhook_url, payload)
        return True

    async def notify_run_summary(self, client: httpx.AsyncClient, stats: RunStats) -> bool:
        if not self.settings.discord_logs_webhook_url:
            return False
        payload = build_summary_webhook_payload(stats)
        await self._post_webhook(client, self.settings.discord_logs_webhook_url, payload)
        return True

    async def send_test_alert(self, client: httpx.AsyncClient) -> None:
        if not self.settings.discord_webhook_url:
            raise ValueError("DISCORD_WEBHOOK_URL is not set in .env.")
        sample_job = JobPosting(
            source="test",
            external_id="test-001",
            title="Junior Penetration Tester / SOC Automation Analyst (Test Alert)",
            company="Muninn",
            location="Islamabad, Pakistan / Worldwide Remote",
            url="https://github.com",
            salary="$1,500 - $2,500 / month",
        )
        sample_eval = JobEvaluation(
            score=9,
            recommended_role_track="VAPT / Pentesting",
            location_eligible=True,
            location_reason="Test alert confirming Islamabad + Worldwide Remote notifications work.",
            seniority_fit="great",
            matching_skills=["CRTA", "Burp Suite", "Android VAPT", "Wazuh", "ELK", "n8n"],
            missing_skills=["AWS Security"],
            summary=(
                "Your Discord webhook is connected and mobile pings are ready. "
                "Real job matches scoring above your threshold will appear in this exact format."
            ),
            tailored_pitch=(
                "Hi team — I'm a final-year B.S. Cyber Security student at COMSATS Islamabad (CRTA, TryHackMe Top 1%) "
                "with hands-on internship experience in Android/API VAPT and Wazuh-n8n SOC automation. "
                "I'd love to contribute to your security team."
            ),
        )
        await self.notify_match(client, sample_job, sample_eval)
