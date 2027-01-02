from __future__ import annotations

import argparse
import asyncio
import logging
import signal
import sys

import httpx

from muninn.config import Settings
from muninn.cv_loader import load_cv_text
from muninn.notifier import DiscordNotifier
from muninn.pipeline import run_pipeline
from muninn.storage import JobStorage


def _configure_logging(verbose: bool) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
        datefmt="%H:%M:%S",
    )
    if not verbose:
        logging.getLogger("httpx").setLevel(logging.WARNING)
        logging.getLogger("httpcore").setLevel(logging.WARNING)


def _cmd_run(args: argparse.Namespace) -> int:
    settings = Settings()
    stats = asyncio.run(
        run_pipeline(
            settings,
            dry_run=args.dry_run,
            no_llm=args.no_llm,
            force_all_sources=args.force_all,
            limit=args.limit,
            notify_limit=args.notify_limit,
        )
    )
    print(
        f"\nRun complete — fetched={stats.total_fetched}, duplicates={stats.duplicates_skipped}, "
        f"prefiltered_out={stats.prefilter_rejected}, newly_queued={stats.queued_for_llm}, "
        f"llm_evaluated={stats.evaluated_by_llm}, notified={stats.notified_count}, "
        f"remaining_queue={stats.pending_queue_remaining}, llm_errors={stats.llm_errors}"
    )
    return 0


def _cmd_watch(args: argparse.Namespace) -> int:
    """Run 24/7 continuous polling every N minutes (default: 12 min)."""
    settings = Settings()
    interval_mins = args.interval or settings.watch_interval_minutes
    logger = logging.getLogger("muninn.watch")

    async def _loop() -> None:
        stop_event = asyncio.Event()
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                loop.add_signal_handler(sig, stop_event.set)
            except NotImplementedError:
                pass

        logger.info(
            "Starting 24/7 watch loop — checking every %d minutes (eval_cap=%s, notify_cap=%s)",
            interval_mins,
            args.limit or settings.max_llm_evaluations_per_run,
            args.notify_limit or settings.max_notifications_per_run,
        )

        cycle = 0
        while not stop_event.is_set():
            cycle += 1
            logger.info("=== Watch cycle #%d starting ===", cycle)
            try:
                stats = await run_pipeline(
                    settings,
                    limit=args.limit,
                    notify_limit=args.notify_limit,
                )
                logger.info(
                    "=== Cycle #%d done: fetched=%d, evaluated=%d, notified=%d, queue_left=%d ===",
                    cycle,
                    stats.total_fetched,
                    stats.evaluated_by_llm,
                    stats.notified_count,
                    stats.pending_queue_remaining,
                )
            except Exception as exc:
                logger.exception("Cycle #%d encountered an unexpected error: %s", cycle, exc)

            logger.info("Sleeping %d minutes until next cycle...", interval_mins)
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=interval_mins * 60)
            except TimeoutError:
                continue

        logger.info("Watch loop stopped cleanly.")

    asyncio.run(_loop())
    return 0


def _cmd_test_discord(_: argparse.Namespace) -> int:
    settings = Settings()
    notifier = DiscordNotifier(settings)

    async def _send() -> None:
        async with httpx.AsyncClient(timeout=20.0) as client:
            await notifier.send_test_alert(client)

    asyncio.run(_send())
    print("Test Discord notification sent successfully!")
    return 0


def _cmd_stats(_: argparse.Namespace) -> int:
    settings = Settings()
    with JobStorage(settings.db_path) as storage:
        summary = storage.get_summary_stats()

    print(f"Database: {settings.db_path}")
    print(f"Total runs: {summary['total_runs']}")
    print(f"Total jobs tracked: {summary['total_seen']}")
    print(f"Status breakdown: {summary['by_status']}")
    print("\nTop Eligible Matches:")
    if not summary["top_matches"]:
        print("  (none yet — run `muninn run` first)")
    for row in summary["top_matches"]:
        print(
            f"  [{row['score']}/10 | {row['status']}] {row['title']} @ {row['company']} "
            f"({row['location']}) — {row['url']}"
        )
    return 0


def _cmd_show_cv(_: argparse.Namespace) -> int:
    settings = Settings()
    cv_text = load_cv_text(settings)
    print(f"Loaded CV ({len(cv_text)} chars) from {'CV_TEXT env' if settings.cv_text else settings.cv_path}")
    print(f"Geo mode: {settings.geo_mode}")
    print(f"Enabled sources ({len(settings.enabled_source_list)}): {', '.join(settings.enabled_source_list)}")
    print("\nTarget role tracks:")
    for role in settings.target_roles:
        print(f"  - {role}")
    print("\nCV preview (first 600 chars):\n")
    print(cv_text[:600])
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="muninn",
        description="Muninn — Automated 24/7 AI cybersecurity job scout with Discord alerts.",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="Enable debug logging.")
    sub = parser.add_subparsers(dest="command", required=True)

    run_p = sub.add_parser("run", help="Run one fetch -> score -> notify cycle.")
    run_p.add_argument("--dry-run", action="store_true", help="Do not write to DB or send Discord alerts.")
    run_p.add_argument(
        "--no-llm",
        action="store_true",
        help="Run source fetching + Stage-1 prefilter only (no API key required).",
    )
    run_p.add_argument("--limit", type=int, default=None, help="Override MAX_LLM_EVALUATIONS_PER_RUN.")
    run_p.add_argument(
        "--notify-limit",
        type=int,
        default=None,
        help="Override MAX_NOTIFICATIONS_PER_RUN (drip-feed cap per cycle).",
    )
    run_p.add_argument(
        "--force-all",
        action="store_true",
        help="Bypass per-source cooldowns (e.g., Treg 60m cooldown) for this run.",
    )
    run_p.set_defaults(func=_cmd_run)

    watch_p = sub.add_parser("watch", help="Run continuously 24/7 every N minutes (default: 12).")
    watch_p.add_argument(
        "--interval",
        type=int,
        default=None,
        help="Polling interval in minutes (default: WATCH_INTERVAL_MINUTES=12).",
    )
    watch_p.add_argument("--limit", type=int, default=None, help="Override MAX_LLM_EVALUATIONS_PER_RUN.")
    watch_p.add_argument(
        "--notify-limit",
        type=int,
        default=None,
        help="Override MAX_NOTIFICATIONS_PER_RUN per cycle.",
    )
    watch_p.set_defaults(func=_cmd_watch)

    test_p = sub.add_parser("test-discord", help="Send a test match card to your Discord webhook.")
    test_p.set_defaults(func=_cmd_test_discord)

    stats_p = sub.add_parser("stats", help="Show SQLite job tracking stats and top matches.")
    stats_p.set_defaults(func=_cmd_stats)

    cv_p = sub.add_parser("show-cv", help="Verify CV text extraction and target role profile.")
    cv_p.set_defaults(func=_cmd_show_cv)

    return parser


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    _configure_logging(args.verbose)
    try:
        code = args.func(args)
    except Exception as exc:
        logging.getLogger(__name__).error("%s", exc)
        sys.exit(1)
    sys.exit(code)


if __name__ == "__main__":
    main()
