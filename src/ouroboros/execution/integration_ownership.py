"""Whole-product ownership for runs assembled from multiple AC slices."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterable, Sequence
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING

from ouroboros.core.seed import Seed
from ouroboros.core.seed_contract import SeedContract

if TYPE_CHECKING:
    from ouroboros.orchestrator.recoverable_failure import UsageLimitPauseConsequence

_MAX_CONTRACT_CHARS = 32_000
_MAX_ITEM_CHARS = 4_000


class IntegrationOwnershipStatus(str, Enum):  # noqa: UP042
    """Terminal state of the whole-product ownership pass."""

    BYPASSED = "bypassed"
    COHESIVE = "cohesive"
    REPAIRED = "repaired"
    FAILED = "failed"


class IntegrationContractOverflow(ValueError):
    """The reviewer cannot receive every requirement within the prompt budget."""


@dataclass(frozen=True, slots=True)
class IntegrationContract:
    """The shared requirements a cross-slice reviewer must see."""

    goal: str
    constraints: tuple[str, ...]
    acceptance_criteria: tuple[str, ...]
    assumptions: tuple[str, ...]
    requester_answers: tuple[str, ...]
    expected_experience: tuple[str, ...]

    item_overflow: bool = False

    def validate_for_review(self) -> None:
        """Reject incomplete previews before any custom or restored review can pass."""
        remaining = _MAX_CONTRACT_CHARS
        for title, values in self._sections():
            remaining -= len(title) + (0 if title == "Goal" else 2)
            for value in values:
                if self.item_overflow or len(value) > _MAX_ITEM_CHARS:
                    raise IntegrationContractOverflow(
                        f"Integration unverified: contract item exceeds {_MAX_ITEM_CHARS} characters"
                    )
                # Each value has a newline and list entries also have a bullet.
                remaining -= len(value) + (1 if title == "Goal" else 3)
                if remaining < 0:
                    raise IntegrationContractOverflow(
                        f"Integration unverified: formatted contract exceeds "
                        f"{_MAX_CONTRACT_CHARS} characters"
                    )

    def _sections(self) -> Iterable[tuple[str, tuple[str, ...]]]:
        yield "Goal", (self.goal,)
        for title, values in (
            ("Constraints", self.constraints),
            ("Acceptance criteria", self.acceptance_criteria),
            ("Assumptions", self.assumptions),
            ("Requester answers", self.requester_answers),
            ("Expected experience", self.expected_experience),
        ):
            if values:
                yield title, values

    def to_prompt_text(self) -> str:
        """Bounded preview only. Call validate_for_review() before approval."""
        sections = [
            (title, values if title == "Goal" else tuple(f"- {value}" for value in values))
            for title, values in self._sections()
        ]
        sizes = [len(title) + sum(len(line) + 1 for line in lines) for title, lines in sections]
        limits = _share_budget(sizes, _MAX_CONTRACT_CHARS - 2 * (len(sections) - 1))
        return "\n\n".join(
            _render_section(title, lines, limit)
            for (title, lines), limit in zip(sections, limits, strict=True)
        )


def _share_budget(sizes: list[int], remaining: int) -> list[int]:
    """Reserve space for every entry, redistributing unused space from short entries."""
    limits = sizes.copy()
    pending = len(sizes)
    for index in sorted(range(pending), key=sizes.__getitem__):
        limits[index] = min(sizes[index], remaining // pending)
        remaining -= limits[index]
        pending -= 1
    return limits


def _render_section(title: str, lines: tuple[str, ...], limit: int) -> str:
    if len(title) + sum(len(line) + 1 for line in lines) <= limit:
        return "\n".join((title, *lines))

    marker = "[section truncated]"
    available = limit - len(title) - len(marker) - 1
    # If even short previews cannot fit, keep both ends in their original order.
    # Each preview includes its bullet and needs one additional newline.
    min_preview = 16
    marker_index = len(lines)
    if sum(min(len(line), min_preview) + 1 for line in lines) > available:
        keep = available // (min_preview + 1)
        marker_index = (keep + 1) // 2
        lines = lines[:marker_index] + lines[-(keep // 2) :]
    limits = _share_budget([len(line) for line in lines], available - len(lines))
    clipped = [_truncate(line, n) for line, n in zip(lines, limits, strict=True)]
    clipped.insert(marker_index, marker)
    return "\n".join((title, *clipped))


@dataclass(frozen=True, slots=True)
class IntegrationOwnershipResult:
    """Durable result attached to a parallel execution."""

    status: IntegrationOwnershipStatus
    slice_count: int
    issues: tuple[str, ...] = ()
    repairs: tuple[str, ...] = ()
    error: str | None = None
    recoverable_quota_pause: UsageLimitPauseConsequence | None = None
    recoverable_coordinator_pause: object | None = None

    @property
    def passed(self) -> bool:
        """Whether the whole-product boundary accepted the assembled run."""

        return (
            self.status
            in {
                IntegrationOwnershipStatus.BYPASSED,
                IntegrationOwnershipStatus.COHESIVE,
                IntegrationOwnershipStatus.REPAIRED,
            }
            and self.recoverable_coordinator_pause is None
        )


@dataclass(frozen=True, slots=True)
class IntegrationReview:
    """Normalized review result supplied by the execution-owned reviewer."""

    status: IntegrationOwnershipStatus
    issues: tuple[str, ...] = ()
    repairs: tuple[str, ...] = ()
    error: str | None = None
    recoverable_quota_pause: UsageLimitPauseConsequence | None = None


IntegrationReviewRunner = Callable[
    [IntegrationContract, tuple[object, ...]], Awaitable[IntegrationReview]
]


def build_integration_contract(seed: Seed) -> IntegrationContract:
    """Build a shared contract from the immutable Seed and its sourced scope."""

    contract = SeedContract.from_seed(seed)
    item_overflow = False

    def preview(value: str) -> str:
        nonlocal item_overflow
        if len(value) > _MAX_ITEM_CHARS:
            item_overflow = True
        return _truncate(value, _MAX_ITEM_CHARS)

    return IntegrationContract(
        goal=preview(contract.goal),
        constraints=tuple(map(preview, contract.constraints)),
        acceptance_criteria=tuple(map(preview, contract.acceptance_criteria)),
        assumptions=tuple(map(preview, contract.assumptions)),
        requester_answers=tuple(preview(_answer_text(answer)) for answer in seed.requester_answers),
        expected_experience=tuple(map(preview, contract.expected_experience)),
        item_overflow=item_overflow,
    )


async def run_integration_ownership_pass(
    *,
    seed: Seed,
    results: Sequence[object],
    review: IntegrationReviewRunner,
) -> IntegrationOwnershipResult:
    """Review the assembled slices and propagate worker or reviewer failures."""

    slices = tuple(results)
    if len(slices) <= 1:
        return IntegrationOwnershipResult(
            status=IntegrationOwnershipStatus.BYPASSED,
            slice_count=len(slices),
        )

    failed = tuple(result for result in slices if not bool(getattr(result, "success", False)))
    if failed:
        messages = tuple(_failure_message(result) for result in failed)
        return IntegrationOwnershipResult(
            status=IntegrationOwnershipStatus.FAILED,
            slice_count=len(slices),
            error="; ".join(messages),
        )

    try:
        contract = build_integration_contract(seed)
        # Custom reviewers and restored results must obey the same dispatch boundary.
        contract.validate_for_review()
        reviewed = await review(contract, slices)
    except Exception as exc:
        return IntegrationOwnershipResult(
            status=IntegrationOwnershipStatus.FAILED,
            slice_count=len(slices),
            error=_truncate(str(exc), _MAX_ITEM_CHARS),
        )
    if reviewed.status not in {
        IntegrationOwnershipStatus.COHESIVE,
        IntegrationOwnershipStatus.REPAIRED,
    }:
        return IntegrationOwnershipResult(
            status=IntegrationOwnershipStatus.FAILED,
            slice_count=len(slices),
            issues=tuple(_bounded_items(reviewed.issues)),
            repairs=tuple(_bounded_items(reviewed.repairs)),
            error=_truncate(reviewed.error or "integration review failed", _MAX_ITEM_CHARS),
            recoverable_quota_pause=reviewed.recoverable_quota_pause,
        )
    return IntegrationOwnershipResult(
        status=reviewed.status,
        slice_count=len(slices),
        issues=tuple(_bounded_items(reviewed.issues)),
        repairs=tuple(_bounded_items(reviewed.repairs)),
        error=reviewed.error,
        recoverable_quota_pause=reviewed.recoverable_quota_pause,
    )


def _answer_text(answer: object) -> str:
    question = getattr(answer, "question", "")
    value = getattr(answer, "answer", "")
    return f"{question}: {value}" if question else str(value)


def _failure_message(result: object) -> str:
    error = getattr(result, "error", None)
    if error:
        return _truncate(str(error), _MAX_ITEM_CHARS)
    return "slice did not succeed"


def _bounded_items(values: Iterable[object]) -> tuple[str, ...]:
    return tuple(_truncate(str(value), _MAX_ITEM_CHARS) for value in values)


def _truncate(value: str, limit: int) -> str:
    return value if len(value) <= limit else value[: limit - 3] + "..."


__all__ = [
    "IntegrationContract",
    "IntegrationContractOverflow",
    "IntegrationOwnershipResult",
    "IntegrationOwnershipStatus",
    "IntegrationReview",
    "build_integration_contract",
    "run_integration_ownership_pass",
]
