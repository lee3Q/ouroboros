"""Brownfield pass-through tests for auto ledger Seed synthesis (PR-C)."""

from __future__ import annotations

from pathlib import Path
import subprocess
from unittest.mock import MagicMock

import pytest

from ouroboros.auto.ledger import (
    LedgerEntry,
    LedgerSource,
    LedgerStatus,
    SeedDraftLedger,
)
from ouroboros.auto.ledger_seed import (
    brownfield_context_from_cwd,
    synthesize_seed_from_ledger,
    workspace_has_existing_code,
)
from ouroboros.bigbang.interview import InterviewEngine
from ouroboros.core.seed import BrownfieldContext


def _complete_ledger(goal: str = "Build a CLI tool that prints hello.") -> SeedDraftLedger:
    ledger = SeedDraftLedger.from_goal(goal)
    fillers = {
        "actors": "End user invoking the CLI.",
        "inputs": "A single positional argument.",
        "outputs": "stdout greeting.",
        "constraints": "Pure Python.",
        "non_goals": "Daemon mode.",
        "acceptance_criteria": "CLI exits 0 and prints the greeting.",
        "verification_plan": "Run the CLI and assert stdout/exit code.",
        "failure_modes": "Missing argument raises a typed error.",
        "runtime_context": "Local POSIX shell.",
    }
    for section, value in fillers.items():
        ledger.add_entry(
            section,
            LedgerEntry(
                key=f"{section}.t",
                value=value,
                source=LedgerSource.USER_GOAL,
                confidence=0.9,
                status=LedgerStatus.CONFIRMED,
            ),
        )
    return ledger


@pytest.mark.parametrize(
    ("files", "existing"),
    [
        ((), False),
        (("README.md",), False),
        (("README.md", "docs/ko/시작.rst", "LICENSE"), False),
        (("README.md", "src/main.py"), True),
        (("README.md", "docs/conf.py"), True),
        (("README.md", "package.json"), True),
    ],
)
async def test_interview_and_auto_agree_on_existing_code(
    tmp_path: Path, files: tuple[str, ...], existing: bool
) -> None:
    """Documentation alone must not prompt questions about existing code (#3074)."""
    root = tmp_path / "project"
    subprocess.run(["git", "init", "-q", str(root)], check=True, timeout=10)
    for name in files:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    if files:
        subprocess.run(["git", "-C", str(root), "add", "."], check=True, timeout=10)

    engine = InterviewEngine(llm_adapter=MagicMock(), state_dir=tmp_path / "state", model="test")
    state = (await engine.start_interview("Build a race timer.", cwd=str(root))).value
    prompt = engine.prepare_next_question(state).value.system_prompt

    assert state.is_brownfield is existing
    assert bool(state.codebase_paths) is existing
    assert ("This is a BROWNFIELD project." in prompt) is existing
    assert workspace_has_existing_code(root) is existing
    assert brownfield_context_from_cwd(root).project_type == (
        "brownfield" if existing else "greenfield"
    )


class TestBrownfieldContextFromCwd:
    def test_greenfield_when_no_config_files(self, tmp_path: Path) -> None:
        ctx = brownfield_context_from_cwd(tmp_path)
        assert ctx.project_type == "greenfield"
        assert ctx.context_references == ()

    def test_brownfield_when_manifest_present(self, tmp_path: Path) -> None:
        (tmp_path / "pyproject.toml").write_text("[project]\nname='x'\n", encoding="utf-8")
        ctx = brownfield_context_from_cwd(tmp_path)
        assert ctx.project_type == "brownfield"
        assert ctx.context_references[0].path == str(tmp_path)
        assert ctx.context_references[0].role == "primary"

    def test_brownfield_when_git_directory_present(self, tmp_path: Path) -> None:
        git_dir = tmp_path / ".git"
        git_dir.mkdir()
        (git_dir / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
        (tmp_path / "app.py").write_text("print(1)\n", encoding="utf-8")
        ctx = brownfield_context_from_cwd(tmp_path)
        assert ctx.project_type == "brownfield"

    def test_empty_git_checkout_is_greenfield(self, tmp_path: Path) -> None:
        """A just-initialised checkout with only dot entries is a new project (#3074)."""
        git_dir = tmp_path / ".git"
        git_dir.mkdir()
        (git_dir / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
        assert brownfield_context_from_cwd(tmp_path).project_type == "greenfield"

    def test_malformed_git_pointer_is_greenfield(self, tmp_path: Path) -> None:
        (tmp_path / ".git").write_text("not-a-gitdir\n", encoding="utf-8")
        ctx = brownfield_context_from_cwd(tmp_path)
        assert ctx.project_type == "greenfield"

    def test_nonexistent_git_pointer_target_is_greenfield(self, tmp_path: Path) -> None:
        (tmp_path / ".git").write_text(
            "gitdir: missing/git-metadata\n",
            encoding="utf-8",
        )

        ctx = brownfield_context_from_cwd(tmp_path)

        assert ctx.project_type == "greenfield"

    def test_valid_linked_worktree_is_brownfield(self, tmp_path: Path) -> None:
        git_dir = tmp_path / "git-metadata"
        git_dir.mkdir()
        (git_dir / "HEAD").write_text("ref: refs/heads/worktree\n", encoding="utf-8")
        worktree = tmp_path / "linked"
        worktree.mkdir()
        (worktree / ".git").write_text(f"gitdir: {git_dir}\n", encoding="utf-8")
        (worktree / "app.py").write_text("print(1)\n", encoding="utf-8")

        ctx = brownfield_context_from_cwd(worktree)

        assert ctx.project_type == "brownfield"
        assert ctx.context_references[0].path == str(worktree)

    def test_none_cwd_is_greenfield(self) -> None:
        assert brownfield_context_from_cwd(None).project_type == "greenfield"

    def test_git_worktree_without_manifest_is_brownfield_context(self, tmp_path: Path) -> None:
        git_dir = tmp_path / ".git"
        git_dir.mkdir()
        (git_dir / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
        (tmp_path / "notes.txt").write_text("existing\n", encoding="utf-8")

        ctx = brownfield_context_from_cwd(tmp_path)

        assert ctx.project_type == "brownfield"
        assert len(ctx.context_references) == 1
        assert Path(ctx.context_references[0].path).resolve() == tmp_path.resolve()


class TestSynthesizePassThrough:
    def test_default_seed_stays_greenfield(self) -> None:
        seed = synthesize_seed_from_ledger(_complete_ledger())
        assert seed.brownfield_context.project_type == "greenfield"

    def test_brownfield_context_carried_into_seed(self, tmp_path: Path) -> None:
        (tmp_path / "go.mod").write_text("module x\n\ngo 1.22\n", encoding="utf-8")
        ctx = brownfield_context_from_cwd(tmp_path)
        seed = synthesize_seed_from_ledger(_complete_ledger(), brownfield_context=ctx)
        assert seed.brownfield_context.project_type == "brownfield"
        assert seed.brownfield_context.context_references[0].path == str(tmp_path)

    def test_explicit_none_keeps_greenfield_default(self) -> None:
        seed = synthesize_seed_from_ledger(
            _complete_ledger(), brownfield_context=BrownfieldContext()
        )
        assert seed.brownfield_context.project_type == "greenfield"
