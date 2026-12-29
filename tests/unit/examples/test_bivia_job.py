"""Exercise the actual checklist serializer, job writer and read-only Bivia adapter."""

import asyncio
from dataclasses import replace
from functools import partial
import hashlib
import json
import sys
from unittest.mock import Mock, patch

import pytest
import yaml

from examples.bivia import ExampleError
from examples.bivia import __main__ as cli
from examples.bivia.job import read_job, review_hint, select_citation
from ouroboros.core.types import Result
from ouroboros.evaluation.mechanical import MechanicalConfig
from ouroboros.evaluation.models import SemanticResult
from ouroboros.mcp.job_manager import JobManager
from ouroboros.mcp.job_snapshot import JobLinks, JobStatus
from ouroboros.mcp.tools.evaluation_handlers import StartEvaluateHandler
from ouroboros.mcp.tools.run_evaluate_chain import enqueue_chained_evaluation
from ouroboros.mcp.types import ContentType, MCPContentItem, MCPToolResult
from ouroboros.persistence.event_store import EventStore, sqlite_database_url

SEED = cli.BASE / "seed.json"
CRITERIA = tuple(json.loads(SEED.read_text())["acceptance_criteria"])
CITATION = "Public fixture: the removed task is still listed."


def semantic_review(passed):
    return Result.ok(
        (
            SemanticResult(
                score=0.9 if passed else 0.2,
                ac_compliance=passed,
                goal_alignment=0.9,
                drift_score=0.1,
                uncertainty=0.1,
                reasoning="private reasoning",
                evidence=("private first row",) if passed else ("private citation", CITATION),
            ),
            [],
        )
    )


async def completed(manager, job_id):
    async with asyncio.timeout(15):
        job = await manager.get_snapshot(job_id)
        while not job.is_terminal:
            job, _ = await manager.wait_for_change(job.job_id, cursor=job.cursor)
    assert job.status == JobStatus.COMPLETED
    return job


async def write_jobs(path):
    store = EventStore(sqlite_database_url(path))
    await store.initialize()
    manager = JobManager(store)
    try:
        project = path.parent
        (project / "test_tasks.py").write_text(
            "import unittest\n"
            "class TaskTests(unittest.TestCase):\n"
            "    def test_add(self):\n"
            "        tasks = []\n"
            "        tasks.append('item')\n"
            "        self.assertIn('item', tasks)\n"
        )
        config = MechanicalConfig(
            test_command=(sys.executable, "-m", "unittest", "test_tasks"), working_dir=project
        )
        with (
            patch("ouroboros.mcp.tools.evaluation_handlers.create_llm_adapter"),
            patch(
                "ouroboros.evaluation.artifact_collector.eval_artifact_path",
                return_value=project / "artifact.txt",
            ),
            patch("ouroboros.evaluation.has_mechanical_toml", return_value=True),
            patch("ouroboros.evaluation.build_mechanical_config", return_value=config),
            patch(
                "ouroboros.evaluation.semantic.SemanticEvaluator.evaluate",
                side_effect=[semantic_review(True), semantic_review(False)],
            ),
        ):
            run = await manager.start_job(
                job_type="execute_seed",
                initial_message="queued",
                links=JobLinks(session_id="private-session", preserve_runner_result=True),
                runner=enqueue_chained_evaluation(
                    MCPToolResult(
                        content=(MCPContentItem(type=ContentType.TEXT, text="private artifact"),),
                        meta={"session_id": "private-session", "status": "completed"},
                    ),
                    session_id="private-session",
                    seed_content=SEED.read_text(),
                    working_dir=project,
                    auto_evolve=False,
                    start_evaluate_handler=StartEvaluateHandler(
                        event_store=store, job_manager=manager, agent_runtime_backend="codex"
                    ),
                ),
            )
            run = await completed(manager, run.job_id)
            job = await completed(manager, run.result_meta["chained_evaluate_job_id"])
            assert job.result_meta["executed_evidence"] is True
            assert job.result_meta["acceptance_state"] == "rejected"
            return run.job_id, job.job_id
    finally:
        await manager.drain()
        await store.close()


@pytest.fixture(scope="module")
def saved_chain(tmp_path_factory):
    path = tmp_path_factory.mktemp("bivia") / "jobs.db"
    run_id, job_id = asyncio.run(write_jobs(path))
    return path, run_id, job_id


@pytest.fixture(scope="module")
def saved_job(saved_chain):
    path, _, job_id = saved_chain
    return path, asyncio.run(read_job(path, job_id))


def job_args(saved_job):
    path, job = saved_job
    return [
        "--seed",
        str(SEED),
        "--db-path",
        str(path),
        "--job-id",
        job.job_id,
        "--criterion",
        "2",
        "--evidence-index",
        "2",
    ]


def test_job_preview_and_disagreement_leave_rejection_unchanged(saved_job, capsys, tmp_path):
    path, job = saved_job
    args = job_args(saved_job)
    yaml_seed = tmp_path / "seed.yaml"
    yaml_seed.write_text(yaml.safe_dump(json.loads(SEED.read_text())))
    args[args.index("--seed") + 1] = str(yaml_seed)
    body = cli.canonical_body(CRITERIA[1], CITATION)
    digest = hashlib.sha256(body).hexdigest()
    assert json.loads(body)["state"] == {"criterion": CRITERIA[1], "evidence": CITATION}
    with patch.object(cli, "send_request", return_value="consistent") as send:
        assert cli.main(args) == 0
        preview = capsys.readouterr().out
        assert body.decode() in preview and digest in preview
        assert "private" not in preview and CRITERIA[0] not in preview
        send.assert_not_called()
        with patch.dict("os.environ", {"A8_API_KEY": "TEST_KEY"}):
            assert cli.main([*args, "--send", "--sha256", digest]) == 0
        send.assert_called_once_with(body, "TEST_KEY")
        output = capsys.readouterr().out
        assert "Possible disagreement" in output and "Original verdict unchanged" in output
        assert "TEST_KEY" not in output and "private" not in output
    assert job.result_meta["final_approved"] is False
    assert asyncio.run(read_job(path, job.job_id)) == job


def test_digest_checked_before_key_and_http_failure_is_redacted(saved_job, capsys):
    args = job_args(saved_job) + ["--send", "--sha256"]
    body = cli.canonical_body(CRITERIA[1], CITATION)
    connection = Mock()
    connection.getresponse.return_value.status = 500
    connection.getresponse.return_value.read.return_value = b"PRIVATE_RESPONSE"
    factory = Mock(return_value=connection)
    transport = partial(cli.send_request, connection_factory=factory)
    with patch.object(cli, "send_request", transport), patch.object(cli, "os") as env:
        env.environ.get.return_value = "TEST_KEY"
        assert cli.main([*args, "0" * 64]) == 1
        env.environ.get.assert_not_called()
        factory.assert_not_called()
        assert cli.main([*args, hashlib.sha256(body).hexdigest()]) == 1
        env.environ.get.assert_called_once_with("A8_API_KEY")
    factory.assert_called_once()
    connection.request.assert_called_once()
    assert connection.request.call_args.args == ("POST", "/bivia/decide")
    assert connection.request.call_args.kwargs["body"] == body
    connection.close.assert_called_once()
    out, err = capsys.readouterr()
    assert "Bivia request failed" in err
    for hidden in ("TEST_KEY", "PRIVATE_RESPONSE", "Advisory outcome"):
        assert hidden not in out + err


@pytest.mark.parametrize(
    "change",
    [
        {"session_id": "elsewhere"},
        {"multi_ac": False},
        {"executed_evidence": False},
        {"stage1_result": None},
        {"acceptance_state": "unverified"},
        {"final_approved": True},
        {"checklist": []},
        {"ac_count": 1},
    ],
)
def test_ineligible_evaluation(saved_job, change):
    _, job = saved_job
    with pytest.raises(ExampleError):
        select_citation(replace(job, result_meta={**job.result_meta, **change}), CRITERIA, 2, 2)


@pytest.mark.parametrize(
    "check",
    [
        {"check_type": "check_package", "executed": True, "passed": True},
        {"check_type": "test", "executed": False, "passed": True},
        {"check_type": "test", "executed": True, "passed": False},
    ],
)
def test_no_passing_shared_command(saved_job, check):
    _, job = saved_job
    stage = {**job.result_meta["stage1_result"], "checks": [check]}
    with pytest.raises(ExampleError, match="shared command"):
        select_citation(
            replace(job, result_meta={**job.result_meta, "stage1_result": stage}), CRITERIA, 2, 2
        )


def test_invalid_sources_never_fall_back_to_demo_or_send(saved_job, tmp_path):
    args = job_args(saved_job)
    missing = tmp_path / "missing.db"
    seed = tmp_path / "stale.json"
    seed.write_text(
        json.dumps({**json.loads(SEED.read_text()), "acceptance_criteria": CRITERIA[::-1]})
    )
    with patch.object(cli, "send_request") as send, patch.object(cli, "os") as env:
        for option, value in [
            ("--seed", str(seed)),
            ("--job-id", "unknown"),
            ("--db-path", str(missing)),
            ("--evidence-index", "0"),
            ("--evidence-index", "3"),
        ]:
            bad = args.copy()
            bad[bad.index(option) + 1] = value
            assert cli.main([*bad, "--send", "--sha256", "0" * 64]) == 1
        env.environ.get.assert_not_called()
        send.assert_not_called()
    assert not missing.exists()


@pytest.mark.parametrize(
    ("passed", "outcome", "hint"),
    [
        (True, "consistent", "No disagreement"),
        (False, "conflicting", "No disagreement"),
        (True, "conflicting", "Possible disagreement"),
        (False, "consistent", "Possible disagreement"),
        (True, "abstained", "No opinion"),
        (False, "abstained", "No opinion"),
    ],
)
def test_review_only(passed, outcome, hint):
    assert review_hint(passed, outcome).startswith(hint)


@pytest.mark.parametrize("bad", [None, [], [""], [" "], [1], ["x" * 2001]])
def test_citation_must_be_one_bounded_string(saved_job, bad):
    _, job = saved_job
    first, second = job.result_meta["checklist"]
    meta = {**job.result_meta, "checklist": [first, {**second, "evidence": bad}]}
    with pytest.raises(ExampleError):
        select_citation(replace(job, result_meta=meta), CRITERIA, 2, 1)


def test_completed_execution_and_pending_jobs_are_ineligible(saved_job):
    _, job = saved_job
    for other in (replace(job, job_type="execute_seed"), replace(job, status=JobStatus.RUNNING)):
        with pytest.raises(ExampleError):
            select_citation(other, CRITERIA, 2, 2)


def test_job_mode_requires_explicit_coordinates(saved_job):
    args = job_args(saved_job)
    with patch.object(cli, "send_request") as send, patch.object(cli, "os") as env:
        for flag in ("--seed", "--job-id", "--db-path", "--evidence-index"):
            index = args.index(flag)
            assert cli.main(args[:index] + args[index + 2 :] + ["--send"]) == 1
        env.environ.get.assert_not_called()
        send.assert_not_called()


def test_approved_row_can_be_questioned_without_changing_approval(saved_job):
    _, job = saved_job
    first, second = job.result_meta["checklist"]
    meta = {
        **job.result_meta,
        "checklist": [first, {**second, "passed": True, "failure_reason": None}],
        "final_approved": True,
        "acceptance_state": "approved",
        "passed_count": 2,
        "pass_rate": 1.0,
    }
    approved = replace(job, result_meta=meta)
    excerpt, passed = select_citation(approved, CRITERIA, 2, 2)
    assert excerpt == CITATION and passed is True
    assert "Possible disagreement" in review_hint(passed, "conflicting")
    assert approved.result_meta["final_approved"] is True


def test_run_id_selects_same_citation_and_keeps_link_private(saved_chain, saved_job, capsys):
    path, run_id, job_id = saved_chain
    args = job_args(saved_job)
    args[4:6] = ["--run-job-id", run_id]
    body = cli.canonical_body(CRITERIA[1], CITATION)
    digest = hashlib.sha256(body).hexdigest()
    with (
        patch.object(cli, "send_request", return_value="abstained") as send,
        patch.object(cli, "os") as env,
    ):
        assert cli.main(args) == 0
        stdout = capsys.readouterr().out
        assert digest in stdout and body.decode() in stdout
        for hidden in (run_id, job_id, "private"):
            assert hidden not in stdout
        env.environ.get.assert_not_called()
        send.assert_not_called()
        env.environ.get.return_value = "TEST_KEY"
        assert cli.main([*args, "--send", "--sha256", digest]) == 0
        send.assert_called_once_with(body, "TEST_KEY")
        assert "No opinion" in capsys.readouterr().out
    assert asyncio.run(read_job(path, run_id, from_run=True)) == saved_job[1]


@pytest.mark.parametrize(
    "problem",
    [
        "wrong source",
        "no link",
        "missing successor",
        "wrong target",
        "other session",
        "conflicting session",
        "self link",
        "enqueue failed",
        "pending",
    ],
)
def test_invalid_run_never_sends(saved_chain, saved_job, problem):
    path, run_id, job_id = saved_chain
    run = asyncio.run(read_job(path, run_id))
    target = saved_job[1]
    meta = dict(run.result_meta)
    if problem == "wrong source":
        run = replace(run, job_type="auto")
    elif problem == "no link":
        meta.pop("chained_evaluate_job_id")
    elif problem == "missing successor":
        meta["chained_evaluate_job_id"] = "unknown"
    elif problem == "wrong target":
        target = replace(target, job_type="ralph")
    elif problem == "other session":
        target = replace(
            target,
            links=JobLinks(session_id="other"),
            result_meta={**target.result_meta, "session_id": "other"},
        )
    elif problem == "conflicting session":
        meta["session_id"] = "other"
    elif problem == "self link":
        meta["chained_evaluate_job_id"] = run_id
    elif problem == "enqueue failed":
        meta["evaluation_status"] = "enqueue_failed"
    else:
        target = replace(target, status=JobStatus.RUNNING)
    run = replace(run, result_meta=meta)
    args = job_args(saved_job)
    args[4:6] = ["--run-job-id", run_id]
    digest = hashlib.sha256(cli.canonical_body(CRITERIA[1], CITATION)).hexdigest()

    async def lookup(store, key):
        if key == run_id:
            return run
        if key == job_id:
            return target
        raise ExampleError("Unknown job")

    with (
        patch("examples.bivia.job._completed_job", lookup),
        patch.object(cli, "send_request") as send,
        patch.object(cli, "os") as env,
    ):
        assert cli.main([*args, "--send", "--sha256", digest]) == 1
        env.environ.get.assert_not_called()
        send.assert_not_called()
