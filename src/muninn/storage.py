from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from muninn.models import JobEvaluation, JobPosting, RunStats

MIGRATION_COLUMNS: dict[str, str] = {
    "description": "TEXT",
    "salary": "TEXT",
    "tags_json": "TEXT",
    "is_remote": "INTEGER DEFAULT 1",
    "published_at": "TEXT",
    "applicants_count": "INTEGER",
    "priority": "INTEGER DEFAULT 0",
    "evaluation_json": "TEXT",
}


class JobStorage:
    """SQLite persistence for deduplication, priority queuing, drip alerting, and telemetry."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path))
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS seen_jobs (
                url_hash TEXT PRIMARY KEY,
                content_hash TEXT NOT NULL,
                source TEXT NOT NULL,
                external_id TEXT NOT NULL,
                title TEXT NOT NULL,
                company TEXT NOT NULL,
                location TEXT NOT NULL,
                url TEXT NOT NULL,
                description TEXT,
                salary TEXT,
                tags_json TEXT,
                is_remote INTEGER DEFAULT 1,
                published_at TEXT,
                priority INTEGER DEFAULT 0,
                status TEXT NOT NULL,
                prefilter_reason TEXT,
                score INTEGER,
                location_eligible INTEGER,
                seniority_fit TEXT,
                recommended_role_track TEXT,
                summary TEXT,
                tailored_pitch TEXT,
                evaluation_json TEXT,
                first_seen_at TEXT NOT NULL,
                notified_at TEXT
            );

            CREATE TABLE IF NOT EXISTS runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                started_at TEXT NOT NULL,
                finished_at TEXT NOT NULL,
                sources_json TEXT NOT NULL,
                total_fetched INTEGER NOT NULL,
                duplicates_skipped INTEGER NOT NULL,
                prefilter_rejected INTEGER NOT NULL,
                evaluated_by_llm INTEGER NOT NULL,
                llm_errors INTEGER NOT NULL,
                notified_count INTEGER NOT NULL,
                errors_json TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS source_state (
                source_name TEXT PRIMARY KEY,
                last_fetched_at TEXT NOT NULL
            );
            """
        )
        # Seamlessly migrate older databases missing queue/payload columns BEFORE creating indexes
        existing_cols = {
            row["name"]
            for row in self._conn.execute("PRAGMA table_info(seen_jobs)").fetchall()
        }
        for col_name, col_type in MIGRATION_COLUMNS.items():
            if col_name not in existing_cols:
                self._conn.execute(f"ALTER TABLE seen_jobs ADD COLUMN {col_name} {col_type}")

        self._conn.executescript(
            """
            CREATE INDEX IF NOT EXISTS idx_seen_jobs_content_hash
                ON seen_jobs(content_hash);

            CREATE INDEX IF NOT EXISTS idx_seen_jobs_status_priority
                ON seen_jobs(status, priority DESC, first_seen_at DESC);

            CREATE INDEX IF NOT EXISTS idx_seen_jobs_score
                ON seen_jobs(score DESC);
            """
        )
        self._conn.commit()

    def _row_to_job(self, row: sqlite3.Row) -> JobPosting:
        raw_tags = row["tags_json"]
        tags = json.loads(raw_tags) if raw_tags else []
        return JobPosting(
            source=row["source"],
            external_id=row["external_id"],
            title=row["title"],
            company=row["company"],
            location=row["location"],
            url=row["url"],
            description=row["description"] or "",
            salary=row["salary"],
            tags=tags,
            is_remote=bool(row["is_remote"]) if row["is_remote"] is not None else True,
            published_at=row["published_at"],
            applicants_count=row["applicants_count"] if "applicants_count" in row.keys() else None,
        )

    def is_duplicate(self, job: JobPosting) -> bool:
        """Return True if this URL or normalized (company, title) pair was already processed."""
        cur = self._conn.execute(
            "SELECT 1 FROM seen_jobs WHERE url_hash = ? OR content_hash = ? LIMIT 1",
            (job.url_hash, job.content_hash),
        )
        return cur.fetchone() is not None

    def record_prefilter_rejected(self, job: JobPosting, reason: str) -> None:
        now = datetime.now(UTC).isoformat()
        self._conn.execute(
            """
            INSERT OR IGNORE INTO seen_jobs (
                url_hash, content_hash, source, external_id, title, company,
                location, url, status, prefilter_reason, first_seen_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'prefilter_rejected', ?, ?)
            """,
            (
                job.url_hash,
                job.content_hash,
                job.source,
                job.external_id,
                job.title,
                job.company,
                job.location,
                job.canonical_url,
                reason,
                now,
            ),
        )
        self._conn.commit()

    def enqueue_candidate(self, job: JobPosting, priority: int) -> None:
        """Persist a Stage-1 passed candidate into the priority queue for LLM evaluation."""
        now = datetime.now(UTC).isoformat()
        self._conn.execute(
            """
            INSERT OR IGNORE INTO seen_jobs (
                url_hash, content_hash, source, external_id, title, company,
                location, url, description, salary, tags_json, is_remote,
                published_at, applicants_count, priority, status, prefilter_reason, first_seen_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'queued', 'passed', ?)
            """,
            (
                job.url_hash,
                job.content_hash,
                job.source,
                job.external_id,
                job.title,
                job.company,
                job.location,
                job.canonical_url,
                job.description,
                job.salary,
                json.dumps(job.tags),
                int(job.is_remote),
                job.published_at,
                job.applicants_count,
                priority,
                now,
            ),
        )
        self._conn.commit()

    def get_queued_candidates(self, limit: int) -> list[JobPosting]:
        """Fetch top-priority queued candidates waiting for LLM evaluation."""
        rows = self._conn.execute(
            """
            SELECT * FROM seen_jobs
            WHERE status = 'queued'
            ORDER BY priority DESC, first_seen_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [self._row_to_job(row) for row in rows]

    def record_evaluation(
        self,
        job: JobPosting,
        evaluation: JobEvaluation,
        notified: bool = False,
        *,
        eligible_to_notify: bool = False,
    ) -> None:
        now = datetime.now(UTC).isoformat()
        if notified:
            status = "notified"
            notified_at = now
        elif eligible_to_notify:
            status = "pending_notify"
            notified_at = None
        else:
            status = "evaluated"
            notified_at = None

        self._conn.execute(
            """
            INSERT OR REPLACE INTO seen_jobs (
                url_hash, content_hash, source, external_id, title, company,
                location, url, description, salary, tags_json, is_remote,
                published_at, applicants_count, status, prefilter_reason, score, location_eligible,
                seniority_fit, recommended_role_track, summary, tailored_pitch,
                evaluation_json, first_seen_at, notified_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'passed', ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                job.url_hash,
                job.content_hash,
                job.source,
                job.external_id,
                job.title,
                job.company,
                job.location,
                job.canonical_url,
                job.description,
                job.salary,
                json.dumps(job.tags),
                int(job.is_remote),
                job.published_at,
                job.applicants_count,
                status,
                evaluation.score,
                int(evaluation.location_eligible),
                evaluation.seniority_fit,
                evaluation.recommended_role_track,
                evaluation.summary,
                evaluation.tailored_pitch,
                evaluation.model_dump_json(),
                now,
                notified_at,
            ),
        )
        self._conn.commit()

    def get_pending_notifications(self, limit: int) -> list[tuple[JobPosting, JobEvaluation]]:
        """Fetch highest-scoring eligible matches queued for Discord drip alerts."""
        rows = self._conn.execute(
            """
            SELECT * FROM seen_jobs
            WHERE status = 'pending_notify' AND evaluation_json IS NOT NULL
            ORDER BY score DESC, first_seen_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        out: list[tuple[JobPosting, JobEvaluation]] = []
        for row in rows:
            out.append((self._row_to_job(row), JobEvaluation.model_validate_json(row["evaluation_json"])))
        return out

    def mark_notified(self, job: JobPosting) -> None:
        now = datetime.now(UTC).isoformat()
        self._conn.execute(
            "UPDATE seen_jobs SET status = 'notified', notified_at = ? WHERE url_hash = ?",
            (now, job.url_hash),
        )
        self._conn.commit()

    def is_source_due(self, source_name: str, cooldown_minutes: int) -> bool:
        """Return True if a rate-limited source is past its cooldown window."""
        if cooldown_minutes <= 0:
            return True
        row = self._conn.execute(
            "SELECT last_fetched_at FROM source_state WHERE source_name = ?",
            (source_name,),
        ).fetchone()
        if row is None:
            return True
        try:
            last = datetime.fromisoformat(row["last_fetched_at"])
        except ValueError:
            return True
        elapsed_minutes = (datetime.now(UTC) - last).total_seconds() / 60.0
        return elapsed_minutes >= cooldown_minutes

    def mark_source_fetched(self, source_name: str) -> None:
        now = datetime.now(UTC).isoformat()
        self._conn.execute(
            """
            INSERT INTO source_state (source_name, last_fetched_at)
            VALUES (?, ?)
            ON CONFLICT(source_name) DO UPDATE SET last_fetched_at = excluded.last_fetched_at
            """,
            (source_name, now),
        )
        self._conn.commit()

    def count_by_status(self, status: str) -> int:
        row = self._conn.execute(
            "SELECT COUNT(*) FROM seen_jobs WHERE status = ?",
            (status,),
        ).fetchone()
        return int(row[0]) if row else 0

    def record_run(self, stats: RunStats) -> None:
        finished = stats.finished_at or datetime.now(UTC).isoformat()
        self._conn.execute(
            """
            INSERT INTO runs (
                started_at, finished_at, sources_json, total_fetched,
                duplicates_skipped, prefilter_rejected, evaluated_by_llm,
                llm_errors, notified_count, errors_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                stats.started_at,
                finished,
                json.dumps(stats.sources_queried),
                stats.total_fetched,
                stats.duplicates_skipped,
                stats.prefilter_rejected,
                stats.evaluated_by_llm,
                stats.llm_errors,
                stats.notified_count,
                json.dumps(stats.source_errors),
            ),
        )
        self._conn.commit()

    def get_summary_stats(self) -> dict[str, Any]:
        counts = dict(
            self._conn.execute(
                "SELECT status, COUNT(*) FROM seen_jobs GROUP BY status"
            ).fetchall()
        )
        total_runs = self._conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
        top_rows = self._conn.execute(
            """
            SELECT title, company, location, score, recommended_role_track, url, status, notified_at
            FROM seen_jobs
            WHERE score IS NOT NULL AND location_eligible = 1
            ORDER BY score DESC, first_seen_at DESC
            LIMIT 10
            """
        ).fetchall()
        return {
            "total_seen": sum(counts.values()),
            "by_status": counts,
            "total_runs": total_runs,
            "top_matches": [dict(row) for row in top_rows],
        }

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> JobStorage:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()
