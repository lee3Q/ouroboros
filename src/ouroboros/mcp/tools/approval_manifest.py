"""Experimental complete human disposition sheet. The host retains the original sheet."""

import hashlib
import json
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from ouroboros.bigbang.interview import InterviewState, initial_context_summary_missing
from ouroboros.bigbang.requirement_distillation import (
    apply_requirement_distillation,
    build_requirement_distillation,
    is_reference_aware_distillation,
    seed_readiness_details,
)
from ouroboros.core.seed import (
    BrownfieldContext,
    EvaluationPrinciple,
    ExitCondition,
    OntologySchema,
    Seed,
    SeedMetadata,
    SourcedScope,
)
from ouroboros.mcp.tools.interview_batch import pending_batch

Text = Annotated[str, Field(pattern=r"\S")]
Identifier = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_.-]+$")]


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    source_id: Identifier
    slot: Identifier
    kind: Literal["goal", "constraint", "criterion", "experience", "assumption", "history"]
    text: Text
    decision: Literal["approve", "withdraw", "reject", "pending", "archive"]


class ApprovalManifest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    version: Literal["v1"]
    snapshot: str
    human_decision: Literal["approve_complete", "pending"]
    approved_constraint_count: int = Field(ge=0)
    entries: list[Decision]


def digest(model: BaseModel) -> str:
    encoded = json.dumps(model.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def approved_seed(sheet: ApprovalManifest, state: InterviewState) -> Seed:
    """Fail closed on structural conflicts. Only the reviewer can classify meaning."""
    if sheet.snapshot != digest(state):
        raise ValueError("Review the current interview snapshot")
    if (
        not state.is_complete
        or state.reference_cues
        or state.reference_resolutions
        or state.pending_confused_terms
        or state.inline_material
        or state.proposed_opening
        or pending_batch(state)
        or initial_context_summary_missing(state)
        or state.ambiguity_score is None
        or state.ambiguity_score > 0.2
    ):
        raise ValueError("Unsupported or unready interview")
    distillation = build_requirement_distillation(state)
    promotion = apply_requirement_distillation({}, distillation).promotion
    if (
        is_reference_aware_distillation(distillation)
        or seed_readiness_details(promotion)["blockers"]
    ):
        raise ValueError("Interview must be reopened")
    if sheet.human_decision != "approve_complete":
        raise ValueError("Complete human approval required")
    # Require verbatim review evidence for each source, even identical answers.
    # New wording is a distinct host decision, never inferred from a transcript.
    sources = {"initial": state.initial_context} if state.initial_context else {}
    for turn in state.rounds:
        key = f"round.{turn.round_number}"
        if key in sources or not turn.user_response:
            raise ValueError("Incomplete or ambiguous interview source")
        sources[key] = turn.user_response
    seen: set[str] = set()
    selected: dict[str, Decision] = {}
    for row in sheet.entries:
        if row.source_id in seen or row.decision == "pending":
            raise ValueError("Duplicate source or pending decision")
        seen.add(row.source_id)
        if row.source_id.startswith("host."):
            if row.decision == "archive":
                raise ValueError("Only transcript sources can be archived")
        elif (
            sources.pop(row.source_id, None) != row.text
            or row.kind != "history"
            or row.decision != "archive"
        ):
            raise ValueError("Unknown or mismatched interview source")
        if row.decision == "approve":
            if row.slot in selected or row.kind in ("history", "assumption"):
                raise ValueError("Conflicting slot or unsupported approval")
            selected[row.slot] = row

    if sources:
        raise ValueError("Missing interview sources")

    def values(kind: str) -> tuple[str, ...]:
        return tuple(row.text for row in selected.values() if row.kind == kind)

    if len(values("constraint")) != sheet.approved_constraint_count:
        raise ValueError("Confirm the exact number of approved constraints, including zero")
    goals = values("goal")
    criteria = values("criterion")
    if len(goals) != 1 or not criteria:
        raise ValueError("Approve exactly one goal and at least one criterion")
    if any(text != text.strip() for text in criteria):
        raise ValueError("Review criterion whitespace before Seed normalization")
    scope = SourcedScope(
        goal=goals[0],
        constraints=values("constraint"),
        acceptance_criteria=criteria,
        expected_experience=values("experience"),
    )
    return Seed(
        goal=scope.goal,
        constraints=scope.constraints,
        acceptance_criteria=scope.acceptance_criteria,
        sourced_scope=scope,
        ontology_schema=OntologySchema(
            name="ApprovedContract", description="Reviewed requirements"
        ),
        evaluation_principles=(
            EvaluationPrinciple(
                name="approved_requirements",
                description="Evaluate the approved requirements.",
                weight=1.0,
            ),
        ),
        exit_conditions=(
            ExitCondition(
                name="criteria_met",
                description="Approved criteria are met.",
                evaluation_criteria="Every listed acceptance criterion passes.",
            ),
        ),
        brownfield_context=BrownfieldContext(
            project_type="brownfield" if state.is_brownfield else "greenfield"
        ),
        metadata=SeedMetadata(
            interview_id=state.interview_id,
            ambiguity_score=state.ambiguity_score,
            gate_forced=False,
        ),
    )
