"""Read an explicitly selected Ouroboros evaluation without resuming it."""

from pathlib import Path

from ouroboros.core.acceptance import AcceptanceState
from ouroboros.evaluation.models import COMMAND_CHECK_TYPES
from ouroboros.mcp.job_snapshot import JobSnapshot, JobStatus, fold_job_events
from ouroboros.persistence.event_store import EventStore, sqlite_database_url

from . import ExampleError


async def read_job(db_path: Path, job_id: str) -> JobSnapshot:
    """Use the read-only event fold, never JobManager's recovery path."""
    try:
        if not db_path.expanduser().is_file():
            raise ExampleError("Expected an existing local database")
        store = EventStore(sqlite_database_url(db_path), read_only=True)
        try:
            await store.initialize()
            events = await store.replay("job", job_id)
        finally:
            await store.close()
        if not events or events[0].type != "mcp.job.created":
            raise ExampleError("Evaluation job not found")
        terminal = [
            e
            for e in events
            if e.type
            in {"mcp.job.completed", "mcp.job.failed", "mcp.job.interrupted", "mcp.job.cancelled"}
        ]
        if (
            len(terminal) != 1
            or terminal[0].type != "mcp.job.completed"
            or terminal[0].data.get("status") != JobStatus.COMPLETED
            or terminal[0].data.get("is_error") is not False
        ):
            raise ExampleError("Expected a completed evaluation job")
        snapshot = fold_job_events(None, events, cursor=0).to_snapshot(job_id)
        if snapshot.result_meta != terminal[0].data.get("result_meta"):
            raise ExampleError("Missing or ambiguous evaluation result")
        return snapshot
    except ExampleError:
        raise
    except Exception:
        # Database and deserialization errors may carry local paths or event data.
        raise ExampleError("Cannot read evaluation job") from None


def select_citation(
    job: JobSnapshot, criteria: tuple[str, ...], criterion: int, evidence_index: int
) -> tuple[str, bool]:
    """Keep the local verdict out of the request and select exactly one citation."""
    meta = job.result_meta
    if (
        job.job_type != "evaluate"
        or job.status != JobStatus.COMPLETED
        or job.error is not None
        or not job.links.session_id
        or meta.get("session_id") != job.links.session_id
        or meta.get("multi_ac") is not True
    ):
        raise ExampleError("Expected a completed multi-criterion evaluation")

    stage = meta.get("stage1_result")
    checks = stage.get("checks") if isinstance(stage, dict) else None
    # A check package may cover only a different criterion. Require a shared command.
    if (
        meta.get("executed_evidence") is not True
        or not isinstance(stage, dict)
        or stage.get("passed") is not True
        or stage.get("executed_evidence") is not True
        or not isinstance(checks, list)
        or not all(isinstance(c, dict) and c.get("passed") is True for c in checks)
        or not any(
            c.get("executed") is True and c.get("check_type") in COMMAND_CHECK_TYPES for c in checks
        )
    ):
        raise ExampleError("Passing shared command evidence required")

    rows = meta.get("checklist")
    if (
        not isinstance(rows, list)
        or len(rows) < 2
        or meta.get("ac_count") != len(rows)
        or not all(isinstance(row, dict) and isinstance(row.get("passed"), bool) for row in rows)
        or tuple(row.get("ac_text") for row in rows) != criteria
        or not 1 <= criterion <= len(rows)
        or criteria.count(criteria[criterion - 1]) != 1
    ):
        raise ExampleError("Checklist does not match the effective Seed criteria")
    approved = all(row["passed"] for row in rows)
    expected = AcceptanceState.APPROVED if approved else AcceptanceState.REJECTED
    if meta.get("final_approved") is not approved or meta.get("acceptance_state") != expected:
        raise ExampleError("Inconsistent evaluation verdict")

    row = rows[criterion - 1]
    citations = row.get("evidence")
    if not isinstance(citations, list) or not 1 <= evidence_index <= len(citations):
        raise ExampleError("Select an existing evidence entry")
    excerpt = citations[evidence_index - 1]
    if not isinstance(excerpt, str) or not excerpt.strip() or len(excerpt) > 2000:
        raise ExampleError("Select a nonempty citation of at most 2000 characters")
    return excerpt, row["passed"]


def review_hint(passed: bool, outcome: str) -> str:
    """Suggest a human next step without producing a second acceptance state."""
    if outcome == "abstained":
        return "No opinion. Collect independent evidence."
    if passed and outcome == "conflicting":
        return "Possible disagreement. Inspect the cited behavior before relying on this pass."
    if not passed and outcome == "consistent":
        return "Possible disagreement. Check the rejection reasons and missing evidence."
    return "No disagreement flagged. Verify the original evidence independently."
