from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime

import httpx

from muninn.config import Settings
from muninn.cv_loader import load_cv_text
from muninn.matcher import JobMatcher
from muninn.models import JobEvaluation, JobPosting, RunStats
from muninn.notifier import DiscordNotifier
from muninn.prefilter import evaluate_prefilter
from muninn.sources import build_sources
from muninn.sources.base import JobSource
from muninn.storage import JobStorage

logger = logging.getLogger(__name__)


async def _fetch_from_source(
    source: JobSource,
    client: httpx.AsyncClient,
) -> tuple[str, list[JobPosting], str | None]:
    try:
        jobs = await source.fetch(client)
        logger.info("Source %-16s fetched %d raw listings", source.name, len(jobs))
        return source.name, jobs, None
    except Exception as exc:
        logger.error("Source %-16s failed: %s", source.name, exc)
        return source.name, [], str(exc)


async def run_pipeline(
    settings: Settings,
    *,
    dry_run: bool = False,
    no_llm: bool = False,
    force_all_sources: bool = False,
    limit: int | None = None,
    notify_limit: int | None = None,
    sources_override: list[JobSource] | None = None,
    matcher_override: JobMatcher | None = None,
    notifier_override: DiscordNotifier | None = None,
    client_override: httpx.AsyncClient | None = None,
) -> RunStats:
    """Execute one fetch -> dedupe -> priority queue -> LLM match -> drip Discord cycle."""
    stats = RunStats()
    sources = sources_override if sources_override is not None else build_sources(settings)
    stats.sources_queried = [s.name for s in sources]

    matcher = matcher_override
    if matcher is None and not no_llm:
        cv_text = load_cv_text(settings)
        matcher = JobMatcher(settings=settings, cv_text=cv_text)
        matcher.validate_credentials()

    notifier = notifier_override or DiscordNotifier(settings)
    eval_cap = limit if limit is not None else settings.max_llm_evaluations_per_run
    notify_cap = notify_limit if notify_limit is not None else settings.max_notifications_per_run

    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; muninn/0.1; +https://github.com/Muhammad-Iqbal-Latif/muninn)"
    }

    owns_client = client_override is None
    client = (
        client_override
        if client_override is not None
        else httpx.AsyncClient(
            timeout=httpx.Timeout(settings.http_timeout_seconds),
            follow_redirects=True,
            headers=headers,
        )
    )

    try:
        with JobStorage(settings.db_path) as storage:
            # 1. Respect per-source cooldowns (protects daily free-tier API quotas like Treg)
            cooldowns = settings.source_cooldowns_minutes
            due_sources: list[JobSource] = []
            for src in sources:
                cd = cooldowns.get(src.name, 0)
                if not force_all_sources and cd > 0 and not storage.is_source_due(src.name, cd):
                    logger.info(
                        "Source %-16s skipped (cooldown %dm active; pass --force-all to override)",
                        src.name,
                        cd,
                    )
                    continue
                due_sources.append(src)

            stats.sources_queried = [s.name for s in due_sources]

            # 2. Fetch all due sources concurrently
            results = await asyncio.gather(*(_fetch_from_source(src, client) for src in due_sources))

            all_jobs: list[JobPosting] = []
            for source_name, jobs, err in results:
                if err:
                    stats.source_errors[source_name] = err
                else:
                    if not dry_run and source_name in cooldowns:
                        storage.mark_source_fetched(source_name)
                all_jobs.extend(jobs)

            stats.total_fetched = len(all_jobs)

            # 3. Deduplicate (within-batch + SQLite) and run Stage-1 prefilter
            seen_in_batch_urls: set[str] = set()
            seen_in_batch_content: set[str] = set()
            dry_candidates: list[tuple[int, JobPosting]] = []

            for job in all_jobs:
                if (
                    job.url_hash in seen_in_batch_urls
                    or job.content_hash in seen_in_batch_content
                    or storage.is_duplicate(job)
                ):
                    stats.duplicates_skipped += 1
                    continue

                seen_in_batch_urls.add(job.url_hash)
                seen_in_batch_content.add(job.content_hash)

                pre = evaluate_prefilter(
                    job,
                    geo_mode=settings.geo_mode,
                    max_job_age_hours=settings.max_job_age_hours,
                    prefer_fresh_hours=settings.prefer_fresh_hours,
                    max_applicants=settings.max_applicants,
                )
                if not pre.passed:
                    stats.prefilter_rejected += 1
                    if not dry_run:
                        storage.record_prefilter_rejected(job, pre.reason)
                    continue

                if dry_run:
                    dry_candidates.append((pre.priority, job))
                else:
                    storage.enqueue_candidate(job, pre.priority)
                stats.queued_for_llm += 1

            # 3. Select highest-priority candidates for this cycle (from persistent queue or dry batch)
            if dry_run:
                dry_candidates.sort(key=lambda pair: pair[0], reverse=True)
                selected = [job for _, job in dry_candidates[:eval_cap]]
            else:
                selected = storage.get_queued_candidates(eval_cap)

            logger.info(
                "Pipeline funnel: fetched=%d, duplicates=%d, prefiltered_out=%d, newly_queued=%d, evaluating_now=%d (cap=%d)",
                stats.total_fetched,
                stats.duplicates_skipped,
                stats.prefilter_rejected,
                stats.queued_for_llm,
                len(selected),
                eval_cap,
            )

            dry_matches: list[tuple[JobPosting, JobEvaluation]] = []

            if no_llm:
                for idx, job in enumerate(selected, start=1):
                    logger.info(
                        "[NO-LLM CANDIDATE %d/%d] %s @ %s (%s) — %s",
                        idx,
                        len(selected),
                        job.title,
                        job.company,
                        job.location,
                        job.canonical_url,
                    )
            else:
                assert matcher is not None
                # 4. Stage-2 LLM evaluation
                for idx, job in enumerate(selected):
                    if idx > 0 and settings.llm_request_delay_seconds > 0:
                        await asyncio.sleep(settings.llm_request_delay_seconds)

                    try:
                        evaluation = await matcher.evaluate(client, job)
                        stats.evaluated_by_llm += 1
                    except Exception as exc:
                        stats.llm_errors += 1
                        logger.error(
                            "LLM evaluation failed for '%s' @ %s (%s): %s",
                            job.title,
                            job.company,
                            type(exc).__name__,
                            exc,
                        )
                        continue

                    eligible_to_notify = (
                        evaluation.location_eligible
                        and evaluation.work_arrangement
                        in (
                            "islamabad_onsite_hybrid",
                            "remote_eligible",
                            "pakistan_remote",
                            "foreign_remote_eligible",
                        )
                        and evaluation.seniority_fit != "too_senior"
                        and evaluation.score >= settings.min_notify_score
                    )

                    logger.info(
                        "[%d/10 | %s | eligible=%s | %s] %s @ %s (%s) — %s",
                        evaluation.score,
                        evaluation.work_arrangement,
                        evaluation.location_eligible,
                        evaluation.seniority_fit,
                        job.title,
                        job.company,
                        job.location,
                        job.canonical_url,
                    )

                    if dry_run:
                        if eligible_to_notify:
                            dry_matches.append((job, evaluation))
                    else:
                        storage.record_evaluation(
                            job,
                            evaluation,
                            notified=False,
                            eligible_to_notify=eligible_to_notify,
                        )

                # 5. Drip-send top pending matches to Discord (keeps 10-15 min cadence steady & spam-free)
                if dry_run:
                    dry_matches.sort(key=lambda pair: pair[1].score, reverse=True)
                    for job, evaluation in dry_matches[:notify_cap]:
                        stats.notified_count += 1
                        if evaluation.score >= settings.discord_ping_min_score:
                            stats.high_priority_count += 1
                        logger.info(
                            "[DRY-RUN] Would notify Discord [%d/10]: %s @ %s -> %s",
                            evaluation.score,
                            job.title,
                            job.company,
                            job.canonical_url,
                        )
                else:
                    pending = storage.get_pending_notifications(notify_cap)
                    for job, evaluation in pending:
                        try:
                            sent = await notifier.notify_match(client, job, evaluation)
                            if sent:
                                storage.mark_notified(job)
                                stats.notified_count += 1
                                if evaluation.score >= settings.discord_ping_min_score:
                                    stats.high_priority_count += 1
                                await asyncio.sleep(0.8)
                        except Exception as exc:
                            logger.error("Discord notification failed for '%s': %s", job.title, exc)

                    stats.pending_queue_remaining = (
                        storage.count_by_status("queued")
                        + storage.count_by_status("pending_notify")
                    )

            stats.finished_at = datetime.now(UTC).isoformat()
            if not dry_run:
                storage.record_run(stats)
                try:
                    await notifier.notify_run_summary(client, stats)
                except Exception as exc:
                    logger.warning("Failed to send Discord run summary: %s", exc)
    finally:
        if owns_client:
            await client.aclose()

    return stats
