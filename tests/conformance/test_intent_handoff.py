"""Near-identical requester answers and automatic defaults must keep their roles.

A text inventory cannot tell whether a default has replaced the user's answer.
Exercise both worker projections on the same serialized Seed (#3059).
"""

import pytest
import yaml

from ouroboros.core.seed import (
    AcceptanceCriterionSpec,
    OntologySchema,
    RequesterAnswer,
    Seed,
    SeedMetadata,
    SourcedScope,
)
from ouroboros.core.seed_contract import SeedContract
from ouroboros.core.seed_contract_prompt import render_seed_contract_for_execution
from ouroboros.mcp.tools.seed_handoff import project_worker_safe_seed


@pytest.mark.parametrize(
    ("confirmed", "assumed"),
    [
        ("Keep 12 rows.", "Keep 2 rows."),
        ("12개 행을 유지한다.", "2개 행을 유지한다."),
        ("A header is not required.", "A header is required."),
        ("머리글은 필요하지 않다.", "머리글은 필요하다."),
        ("Export is forbidden.", "Export is permitted."),
        ("내보내기를 금지한다.", "내보내기를 허용한다."),
        ("Print only above 4.", "Print only below 4."),
        ("4를 넘을 때만 출력한다.", "4를 밑돌 때만 출력한다."),
    ],
    ids=[
        "count-en",
        "count-ko",
        "negation-en",
        "negation-ko",
        "prohibition-en",
        "prohibition-ko",
        "condition-en",
        "condition-ko",
    ],
)
def test_conflicting_default_stays_unconfirmed_across_worker_handoffs(
    confirmed: str, assumed: str
) -> None:
    criterion = AcceptanceCriterionSpec(
        description="Format the report.",
        verify_command="python private_report_check.py",
        output_assertion="HIDDEN_REPORT_PASS",
    )
    original = Seed(
        goal="Format the report.",
        acceptance_criteria=(criterion,),
        ontology_schema=OntologySchema(name="Report", description="Local report"),
        metadata=SeedMetadata(ambiguity_score=0.0),
        sourced_scope=SourcedScope(goal="Format the report.", assumptions=(assumed,)),
        requester_answers=(RequesterAnswer(question="Which rule applies?", answer=confirmed),),
    )
    seed = Seed.model_validate_json(original.model_dump_json())
    prompt = render_seed_contract_for_execution(SeedContract.from_seed(seed))
    # Check complete lines in separate sections. A short number can be a suffix
    # of the other value, and the text of both answers is present in either order.
    answers = prompt.split("## Requester answers (confirmed)\n", 1)[1].split("\n## ", 1)[0]
    defaults = prompt.split("## Assumptions (chosen by auto, not confirmed)\n", 1)[1].split(
        "\n## ", 1
    )[0]
    assert answers.split("Answer:\n", 1)[1].strip() == f"> {confirmed}"
    assert [line for line in defaults.splitlines() if line.startswith("- ")] == [f"- {assumed}"]

    projection = project_worker_safe_seed(yaml.safe_dump(seed.to_dict(), allow_unicode=True))
    assert projection.valid_mapping
    worker = yaml.safe_load(projection.seed_content)
    assert worker["requester_answers"][0]["answer"] == confirmed
    assert worker["sourced_scope"]["assumptions"] == [assumed]
    assert not worker["sourced_scope"].get("constraints")
    for surface in (prompt, projection.seed_content):
        assert "private_report_check.py" not in surface
        assert "HIDDEN_REPORT_PASS" not in surface
