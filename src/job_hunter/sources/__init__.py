from __future__ import annotations

from job_hunter.config import Settings
from job_hunter.sources.adzuna import AdzunaSource
from job_hunter.sources.arbeitnow import ArbeitnowSource
from job_hunter.sources.ashby import AshbySource
from job_hunter.sources.base import JobSource
from job_hunter.sources.gmail_alerts import GmailAlertSource
from job_hunter.sources.greenhouse import GreenhouseSource
from job_hunter.sources.himalayas import HimalayasSource
from job_hunter.sources.jobicy import JobicySource
from job_hunter.sources.jsearch import JSearchSource
from job_hunter.sources.lever import LeverSource
from job_hunter.sources.reed import ReedSource
from job_hunter.sources.remoteok import RemoteOKSource
from job_hunter.sources.remotive import RemotiveSource
from job_hunter.sources.rss import RSSSource
from job_hunter.sources.smartrecruiters import SmartRecruitersSource
from job_hunter.sources.workingnomads import WorkingNomadsSource


def build_sources(settings: Settings) -> list[JobSource]:
    """Instantiate all enabled job source adapters from configuration."""
    sources: list[JobSource] = []
    enabled = set(settings.enabled_source_list)

    if "remotive" in enabled:
        sources.append(RemotiveSource())
    if "jobicy" in enabled:
        sources.append(JobicySource())
    if "arbeitnow" in enabled:
        sources.append(ArbeitnowSource())
    if "remoteok" in enabled:
        sources.append(RemoteOKSource())
    if "himalayas" in enabled:
        sources.append(HimalayasSource())
    if "workingnomads" in enabled:
        sources.append(WorkingNomadsSource())
    if "rss" in enabled and settings.rss_feed_list:
        sources.append(RSSSource(settings.rss_feed_list))
    if "greenhouse" in enabled and settings.greenhouse_board_list:
        sources.append(GreenhouseSource(settings.greenhouse_board_list))
    if "ashby" in enabled and settings.ashby_board_list:
        sources.append(AshbySource(settings.ashby_board_list))
    if "lever" in enabled and settings.lever_board_list:
        sources.append(LeverSource(settings.lever_board_list))
    if "smartrecruiters" in enabled and settings.smartrecruiters_board_list:
        sources.append(SmartRecruitersSource(settings.smartrecruiters_board_list))
    if "adzuna" in enabled and settings.adzuna_app_id and settings.adzuna_app_key:
        sources.append(
            AdzunaSource(
                app_id=settings.adzuna_app_id,
                app_key=settings.adzuna_app_key,
                countries=settings.adzuna_country_list,
                queries=settings.adzuna_query_list,
            )
        )
    if "reed" in enabled and settings.reed_api_key:
        sources.append(ReedSource(settings.reed_api_key, settings.reed_query_list))
    if "jsearch" in enabled and settings.jsearch_api_key:
        sources.append(JSearchSource(settings.jsearch_api_key, settings.jsearch_query_list))
    if "gmail_alerts" in enabled and settings.gmail_imap_user and settings.gmail_imap_app_password:
        sources.append(
            GmailAlertSource(
                imap_user=settings.gmail_imap_user,
                app_password=settings.gmail_imap_app_password,
                folder=settings.gmail_imap_folder,
                lookback_days=settings.gmail_alert_lookback_days,
            )
        )

    return sources
