"""Lock the default tool contract across both public registration paths."""

import inspect

from ouroboros.mcp.server.adapter import create_ouroboros_server
from ouroboros.mcp.tools.authoring_handlers import InterviewHandler as BaseInterviewHandler
from ouroboros.mcp.tools.choice_revision_handler import ChoiceRevisionHandler
from ouroboros.mcp.tools.definitions import get_ouroboros_tools


def test_registered_interview_contract(tmp_path):
    server = create_ouroboros_server(
        project_dir=tmp_path, state_dir=tmp_path / "state", durable_jobs=False
    )
    original = BaseInterviewHandler().definition
    assert inspect.signature(ChoiceRevisionHandler) == inspect.signature(BaseInterviewHandler)
    for handlers in (server._tool_handlers.values(), get_ouroboros_tools(project_dir=tmp_path)):
        (registered,) = [h for h in handlers if h.definition.name == original.name]
        assert isinstance(registered, ChoiceRevisionHandler)
        *existing, revision = registered.definition.parameters
        assert tuple(existing) == original.parameters
        assert revision.name == "first_question_revision"
        assert not revision.required
