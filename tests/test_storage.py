from pathlib import Path

from muninn.models import JobEvaluation, JobPosting, RunStats
from muninn.storage import JobStorage


def test_deduplicates_by_canonical_url_and_company_title(tmp_path: Path) -> None:
    db = tmp_path / "jobs.db"
    job1 = JobPosting(
        source="remotive",
        external_id="101",
        title="Junior AppSec Engineer",
        company="SecureLabs",
        location="Worldwide",
        url="https://securelabs.io/careers/appsec?utm_source=remotive&ref=abc",
    )
    # Same URL with different UTM tracking params
    job_same_url = job1.model_copy(
        update={"url": "https://securelabs.io/careers/appsec/?utm_campaign=feed"}
    )
    # Different URL on another board, same company + title
    job_same_content = job1.model_copy(
        update={
            "source": "remoteok",
            "url": "https://remoteok.com/remote-jobs/securelabs-junior-appsec",
        }
    )
    job_distinct = job1.model_copy(
        update={"title": "SOC Analyst L1", "url": "https://securelabs.io/careers/soc"}
    )

    evaluation = JobEvaluation(
        score=9,
        recommended_role_track="AppSec",
        location_eligible=True,
        location_reason="Worldwide remote.",
        seniority_fit="great",
        matching_skills=["OWASP", "Burp Suite"],
        missing_skills=["Kubernetes"],
        summary="Strong AppSec match.",
        tailored_pitch="Excited to apply with my VAPT and DeepGuard background.",
    )

    with JobStorage(db) as storage:
        assert storage.is_duplicate(job1) is False
        storage.record_evaluation(job1, evaluation, notified=True)

        assert storage.is_duplicate(job_same_url) is True
        assert storage.is_duplicate(job_same_content) is True
        assert storage.is_duplicate(job_distinct) is False

        storage.record_prefilter_rejected(job_distinct, "too senior")
        storage.record_run(RunStats(sources_queried=["remotive"], total_fetched=2, notified_count=1))

        summary = storage.get_summary_stats()
        assert summary["total_seen"] == 2
        assert summary["total_runs"] == 1
        assert summary["by_status"]["notified"] == 1
        assert summary["by_status"]["prefilter_rejected"] == 1
        assert summary["top_matches"][0]["score"] == 9


def test_migrates_legacy_v1_schema_cleanly(tmp_path: Path) -> None:
    import sqlite3

    db = tmp_path / "legacy.db"
    conn = sqlite3.connect(str(db))
    conn.execute(
        """
        CREATE TABLE seen_jobs (
            url_hash TEXT PRIMARY KEY,
            content_hash TEXT NOT NULL,
            source TEXT NOT NULL,
            external_id TEXT NOT NULL,
            title TEXT NOT NULL,
            company TEXT NOT NULL,
            location TEXT NOT NULL,
            url TEXT NOT NULL,
            status TEXT NOT NULL,
            prefilter_reason TEXT,
            score INTEGER,
            location_eligible INTEGER,
            seniority_fit TEXT,
            recommended_role_track TEXT,
            summary TEXT,
            tailored_pitch TEXT,
            first_seen_at TEXT NOT NULL,
            notified_at TEXT
        )
        """
    )
    conn.commit()
    conn.close()

    with JobStorage(db) as storage:
        assert storage.count_by_status("queued") == 0


def test_source_cooldown_tracking(tmp_path: Path) -> None:
    db = tmp_path / "cooldown.db"
    with JobStorage(db) as storage:
        assert storage.is_source_due("treg", cooldown_minutes=60) is True
        storage.mark_source_fetched("treg")
        assert storage.is_source_due("treg", cooldown_minutes=60) is False
        assert storage.is_source_due("treg", cooldown_minutes=0) is True
        assert storage.is_source_due("other_source", cooldown_minutes=60) is True
