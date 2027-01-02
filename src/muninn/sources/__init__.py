from __future__ import annotations

from muninn.config import Settings
from muninn.sources.adzuna import AdzunaSource
from muninn.sources.arbeitnow import ArbeitnowSource
from muninn.sources.ashby import AshbySource
from muninn.sources.base import JobSource
from muninn.sources.gmail_alerts import GmailAlertSource
from muninn.sources.greenhouse import GreenhouseSource
from muninn.sources.himalayas import HimalayasSource
from muninn.sources.jobicy import JobicySource
from muninn.sources.jsearch import JSearchSource
from muninn.sources.lever import LeverSource
from muninn.sources.reed import ReedSource
from muninn.sources.remoteok import RemoteOKSource
from muninn.sources.remotive import RemotiveSource
from muninn.sources.rss import RSSSource
from muninn.sources.smartrecruiters import SmartRecruitersSource
from muninn.sources.treg import TregSource
from muninn.sources.treg_dorks import TregDorkSource
from muninn.sources.workingnomads import WorkingNomadsSource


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
    if "treg" in enabled and settings.treg_token:
        sources.append(TregSource(settings.treg_token))
    if "treg_dorks" in enabled and settings.treg_token:
        sources.append(TregDorkSource(settings.treg_token))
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
