from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_TARGET_ROLES: tuple[str, ...] = (
    "Junior Penetration Tester / VAPT Analyst (Web, API, Android, Active Directory)",
    "SOC Analyst (Tier 1 / Junior) & Incident Response Analyst",
    "Application Security (AppSec) Intern / Junior Engineer",
    "Junior Red Team Analyst / Offensive Security Engineer",
    "Security Automation / SOAR / Detection Engineer (Wazuh, ELK, n8n, Python)",
    "Malware Analysis / Threat Intelligence Intern or Junior Analyst",
    "Cybersecurity Intern / Graduate Security Engineer",
)

DEFAULT_GREENHOUSE_BOARDS = (
    "bishopfox,bugcrowd,synack,huntress,tines,recordedfuture,veracode,"
    "bitwarden,cloudflare,datadog,elastic,okta,tailscale,zscaler,"
    "fireblocks,fastly,monzo,canonical,gitlab,stripe,coinbase"
)

DEFAULT_ASHBY_BOARDS = "socket,hackerone,snyk,semgrep,1password,vanta,drata,deliveroo"
DEFAULT_LEVER_BOARDS = "palantir"
DEFAULT_SMARTRECRUITERS_BOARDS = "Wise"


def parse_csv(raw: str) -> list[str]:
    return [item.strip() for item in raw.split(",") if item.strip()]


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables and .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # LLM configuration
    llm_provider: Literal["gemini", "groq", "openrouter", "ollama"] = "gemini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.1-flash-lite"
    gemini_fallback_models: str = "gemini-3.5-flash-lite,gemini-flash-latest"

    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"

    openrouter_api_key: str = ""
    openrouter_model: str = "google/gemini-2.0-flash-exp:free"

    ollama_base_url: str = "http://localhost:11434/v1"
    ollama_model: str = "llama3.1"

    # Discord notifications
    discord_webhook_url: str = ""
    discord_logs_webhook_url: str = ""
    discord_user_id: str = ""

    # Candidate profile & geography mode
    cv_path: Path = Path("data/cv.pdf")
    cv_text: str = ""
    candidate_city: str = "Islamabad"
    candidate_country: str = "Pakistan"
    # "islamabad_hybrid_else_remote": Onsite/Hybrid allowed ONLY in Islamabad/Rawalpindi
    # (or companies with an Islamabad office); strictly 100% Remote everywhere else (including Karachi/Lahore & abroad).
    geo_mode: Literal[
        "islamabad_hybrid_else_remote",
        "pakistan_hybrid_foreign_remote",
        "pakistan_and_worldwide_only",
    ] = "islamabad_hybrid_else_remote"

    # Freshness & low-applicant quality controls
    max_job_age_hours: int = Field(default=72, ge=6, le=720)
    prefer_fresh_hours: int = Field(default=24, ge=1, le=168)
    max_applicants: int = Field(default=60, ge=5, le=2000)

    # Matching, drip-feed, and 24/7 watch controls
    min_notify_score: int = Field(default=7, ge=1, le=10)
    discord_ping_min_score: int = Field(default=7, ge=1, le=10)
    max_llm_evaluations_per_run: int = Field(default=10, ge=1, le=200)
    max_notifications_per_run: int = Field(default=3, ge=1, le=50)
    llm_request_delay_seconds: float = Field(default=3.0, ge=0.0, le=60.0)
    watch_interval_minutes: int = Field(default=15, ge=5, le=1440)
    http_timeout_seconds: float = Field(default=40.0, ge=5.0, le=120.0)

    # Persistence
    db_path: Path = Path("data/jobs.db")

    # Built-in free sources (no API keys needed!)
    enabled_sources: str = (
        "remotive,jobicy,arbeitnow,remoteok,himalayas,workingnomads,"
        "rss,greenhouse,ashby,lever,smartrecruiters"
    )
    rss_feed_urls: str = "https://weworkremotely.com/remote-jobs.rss"

    # Direct ATS boards (US, UK, and global remote cybersecurity & tech firms)
    greenhouse_boards: str = DEFAULT_GREENHOUSE_BOARDS
    ashby_boards: str = DEFAULT_ASHBY_BOARDS
    lever_boards: str = DEFAULT_LEVER_BOARDS
    smartrecruiters_boards: str = DEFAULT_SMARTRECRUITERS_BOARDS

    # Optional: Treg unified API gateway (treg.to — :free LinkedIn, Glassdoor, Indeed)
    treg_token: str = ""
    treg_cooldown_minutes: int = Field(default=60, ge=0, le=1440)

    # Optional: Official UK & US job board APIs (free developer keys)
    adzuna_app_id: str = ""
    adzuna_app_key: str = ""
    adzuna_countries: str = "gb,us"
    adzuna_queries: str = "cybersecurity,penetration tester,SOC analyst,application security"

    reed_api_key: str = ""
    reed_queries: str = "cyber security,SOC analyst,penetration tester,information security"

    # Optional: RapidAPI JSearch (Google Jobs — Islamabad + Remote)
    jsearch_api_key: str = ""
    jsearch_queries: str = (
        "cybersecurity Islamabad,"
        "SOC analyst Islamabad,"
        "penetration tester Islamabad,"
        "junior cybersecurity remote,"
        "application security intern remote"
    )

    # Optional: Gmail IMAP alert parser (LinkedIn, Indeed, Rozee.pk, Glassdoor)
    gmail_imap_user: str = ""
    gmail_imap_app_password: str = ""
    gmail_imap_folder: str = "INBOX"
    gmail_alert_lookback_days: int = Field(default=2, ge=1, le=30)

    @property
    def enabled_source_list(self) -> list[str]:
        sources = parse_csv(self.enabled_sources)
        if self.treg_token:
            if "treg" not in sources:
                sources.append("treg")
            if "treg_dorks" not in sources:
                sources.append("treg_dorks")
        if self.adzuna_app_id and self.adzuna_app_key and "adzuna" not in sources:
            sources.append("adzuna")
        if self.reed_api_key and "reed" not in sources:
            sources.append("reed")
        if self.jsearch_api_key and "jsearch" not in sources:
            sources.append("jsearch")
        if self.gmail_imap_user and self.gmail_imap_app_password and "gmail_alerts" not in sources:
            sources.append("gmail_alerts")
        return sources

    @property
    def rss_feed_list(self) -> list[str]:
        return parse_csv(self.rss_feed_urls)

    @property
    def greenhouse_board_list(self) -> list[str]:
        return parse_csv(self.greenhouse_boards)

    @property
    def ashby_board_list(self) -> list[str]:
        return parse_csv(self.ashby_boards)

    @property
    def lever_board_list(self) -> list[str]:
        return parse_csv(self.lever_boards)

    @property
    def smartrecruiters_board_list(self) -> list[str]:
        return parse_csv(self.smartrecruiters_boards)

    @property
    def adzuna_country_list(self) -> list[str]:
        return parse_csv(self.adzuna_countries)

    @property
    def adzuna_query_list(self) -> list[str]:
        return parse_csv(self.adzuna_queries)

    @property
    def reed_query_list(self) -> list[str]:
        return parse_csv(self.reed_queries)

    @property
    def jsearch_query_list(self) -> list[str]:
        return parse_csv(self.jsearch_queries)

    @property
    def gemini_model_candidates(self) -> list[str]:
        models = [self.gemini_model.strip()]
        for fallback in parse_csv(self.gemini_fallback_models):
            if fallback not in models:
                models.append(fallback)
        return [m for m in models if m]

    @property
    def source_cooldowns_minutes(self) -> dict[str, int]:
        """Per-source polling cooldowns to protect daily free-tier API quotas."""
        cooldowns: dict[str, int] = {}
        if self.treg_cooldown_minutes > 0:
            cooldowns["treg"] = self.treg_cooldown_minutes
            cooldowns["treg_dorks"] = self.treg_cooldown_minutes
        return cooldowns

    @property
    def target_roles(self) -> tuple[str, ...]:
        return DEFAULT_TARGET_ROLES
