"""Plan identity and progress invariants for parallel execution checkpoints."""

from collections.abc import Mapping
from dataclasses import dataclass
import hashlib
import json
from typing import Any

from ouroboros.orchestrator.evidence.common import _SUCCESSFUL_ATTEMPT_OUTCOMES

# Stage index, ordered Seed AC indices, normalized batches and prerequisite stages.
Stage = tuple[int, tuple[int, ...], tuple[tuple[int, ...], ...], tuple[int, ...]]


@dataclass(frozen=True, slots=True)
class CheckpointPlan:
    """Capture the schedule separately from the Seed and policy contract."""

    stages: tuple[Stage, ...]
    dependencies: tuple[tuple[int, ...], ...]

    @property
    def fingerprint(self) -> str:
        payload = json.dumps([self.stages, self.dependencies], separators=(",", ":"))
        return "v1:" + hashlib.sha256(payload.encode()).hexdigest()

    def restore_progress(self, state: Mapping[str, Any]) -> int:
        """A stage cursor is meaningful only for the plan that wrote it."""
        cursor = state.get("completed_levels")
        if type(cursor) is not int or not 0 <= cursor <= len(self.stages):
            raise RuntimeError("invalid checkpoint: missing or invalid completed_levels")
        if state.get("plan_fingerprint") != self.fingerprint and (
            cursor or "plan_fingerprint" in state
        ):
            raise RuntimeError("invalid checkpoint: missing or changed execution plan")

        total = len(self.dependencies)
        prefix: set[str] = set()
        seen: set[int] = set()
        for number, (index, indices, groups, _) in enumerate(self.stages):
            batches = [i for batch in groups for i in batch]
            if index != number or sorted(batches) != sorted(indices):
                raise RuntimeError("invalid checkpoint: ambiguous stage identity")
            for i in indices:
                if type(i) is not int or i in seen or not 0 <= i < total:
                    raise RuntimeError("invalid checkpoint: ambiguous AC identity")
                seen.add(i)
                if number < cursor:
                    prefix.add(str(i))
        if len(seen) != total:
            raise RuntimeError("invalid checkpoint: incomplete AC plan")

        # Legacy decision caches with an explicit zero cursor have no settled ACs.
        statuses = state.get(
            "ac_statuses", {} if cursor else dict.fromkeys(map(str, seen), "pending")
        )
        if not isinstance(statuses, Mapping) or set(statuses) != set(map(str, seen)):
            raise RuntimeError("invalid checkpoint: incomplete AC statuses")
        for key, status in statuses.items():
            allowed = ("completed", "failed", "skipped") if key in prefix else ("pending",)
            if status not in allowed:
                raise RuntimeError("invalid checkpoint: AC status disagrees with completed levels")
        count = state.get("completed_count", 0)
        if type(count) is not int or count != list(statuses.values()).count("completed"):
            raise RuntimeError("invalid checkpoint: inconsistent completed_count")
        for field, status in (("failed_indices", "failed"), ("blocked_indices", "skipped")):
            expected = sorted(int(k) for k, value in statuses.items() if value == status)
            actual = state.get(field, [])
            if actual != expected or any(type(i) is not int for i in actual):
                raise RuntimeError(f"invalid checkpoint: inconsistent {field}")

        for field in ("result_retry_attempts", "verify_gate_outcomes"):
            evidence = state.get(field, {})
            if not isinstance(evidence, Mapping) or not prefix.issuperset(evidence):
                raise RuntimeError(f"invalid checkpoint: inconsistent {field} identities")
        if not cursor and state.get("level_contexts"):
            raise RuntimeError("invalid checkpoint: level contexts without progress")

        for field in ("ac_outcomes", "revalidated_ac_outcomes"):
            if field not in state:
                continue
            outcomes = state[field]
            if not isinstance(outcomes, Mapping) or set(outcomes) != prefix:
                raise RuntimeError(f"invalid checkpoint: inconsistent {field} identities")
            for key, outcome in outcomes.items():
                # Verification can downgrade a finished attempt to failure.
                if not (
                    (
                        statuses[key] == "completed"
                        and outcome in (*_SUCCESSFUL_ATTEMPT_OUTCOMES, "failed")
                    )
                    or (statuses[key] == "failed" and outcome in ("failed", "invalid"))
                    or (statuses[key] == "skipped" and outcome == "blocked")
                ):
                    raise RuntimeError(f"invalid checkpoint: inconsistent {field}")
        return cursor
