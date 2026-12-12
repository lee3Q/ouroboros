"""Optional telemetry from stateful interview question calls."""

import math
import sys
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, Field, field_validator

from ouroboros.core.errors import ProviderError
from ouroboros.core.types import Result
from ouroboros.providers.base import CompletionResponse
from ouroboros.providers.claude_cli_output import claude_sdk_usage


class InterviewUsageEvent(BaseModel, frozen=True, extra="allow"):
    """One returned completion, including any retries reconciled by the adapter."""

    event_id: UUID
    outcome: Literal["success", "length", "error"]
    total_cost_usd: float | None = Field(ge=0, allow_inf_nan=False, strict=True)
    usage: dict[str, int] | None

    @classmethod
    def from_result(
        cls, result: Result[CompletionResponse, ProviderError]
    ) -> "InterviewUsageEvent":
        if result.is_err:
            metadata = getattr(result.error, "details", None)
        else:
            metadata = getattr(result.value, "raw_response", None)
        if not isinstance(metadata, dict):
            metadata = {}
        cost = metadata.get("total_cost_usd")
        # UsageInfo may contain placeholder zeros when SDK telemetry was absent.
        # Keep only the normalized terminal counters, never arbitrary raw fields.
        return cls(
            event_id=uuid4(),
            outcome="error"
            if result.is_err
            else (
                "length" if getattr(result.value, "finish_reason", None) == "length" else "success"
            ),
            total_cost_usd=cost
            if type(cost) in (int, float) and 0 <= cost <= sys.float_info.max
            else None,
            usage=claude_sdk_usage([metadata.get("usage")]),
        )


class InterviewUsageLedger(BaseModel, extra="allow"):
    """Totals cover recorded events only. Legacy history is never inferred."""

    events: tuple[InterviewUsageEvent, ...] = ()

    @field_validator("events")
    @classmethod
    def unique_events(
        cls, events: tuple[InterviewUsageEvent, ...]
    ) -> tuple[InterviewUsageEvent, ...]:
        seen: dict[UUID, InterviewUsageEvent] = {}
        for event in events:
            if seen.setdefault(event.event_id, event) != event:
                raise ValueError("Conflicting interview usage event ID")
        return tuple(seen.values())

    def record(self, event: InterviewUsageEvent) -> None:
        self.events = self.unique_events((*self.events, event))

    @property
    def known_cost_usd(self) -> float | None:
        """Sum reported amounts only. None means the sum overflowed."""
        try:
            return math.fsum(e.total_cost_usd for e in self.events if e.total_cost_usd is not None)
        except OverflowError:
            return None

    @property
    def has_unknown_cost(self) -> bool:
        """Whether any recorded call lacks an amount, independently of sum overflow."""
        return any(e.total_cost_usd is None for e in self.events)
