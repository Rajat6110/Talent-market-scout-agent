"""The real-LLM wrapper: with_structured_output + with_retry + with_fallbacks, bind_tools.

Uses a fake LangChain chat model that answers with scripted tool calls, so the genuine
structured-output parsing path (PydanticToolsParser) is exercised without an API key.
"""
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from scout import runner
from scout.llm import LLMProvider
from scout.schemas import BroadenPlan, SearchPlan


class FakeToolChat(BaseChatModel):
    """Returns queued tool-call args; for structured output LangChain binds the schema as a tool."""
    queue: list = []
    seen: int = 0

    @property
    def _llm_type(self) -> str:
        return "fake-tool-chat"

    def bind_tools(self, tools, **kw: Any):
        return self.bind(tools=tools, **{k: v for k, v in kw.items() if k == "tool_choice"})

    def _generate(self, messages, stop=None, run_manager=None, **kw):
        self.seen += 1
        name, args = self.queue.pop(0) if self.queue else ("none", {})
        msg = AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": f"t{self.seen}"}] if name != "none" else [])
        return ChatResult(generations=[ChatGeneration(message=msg)])


def test_structured_output_retries_then_uses_fallback_model():
    bad = ("SearchPlan", {"title_variants": []})  # violates min_length -> ValidationError
    primary = FakeToolChat(queue=[bad, bad])
    good = ("SearchPlan", {"title_variants": ["Data Analyst"], "location": "Bangalore", "country_code": "in"})
    fallback = FakeToolChat(queue=[good])
    out = LLMProvider(primary, fallback).structured(SearchPlan).invoke("plan")
    assert isinstance(out, SearchPlan) and out.location == "Bangalore"
    assert primary.seen == 2 and fallback.seen == 1  # retried once, then fell back


def test_structured_output_success_first_try():
    p = FakeToolChat(queue=[("BroadenPlan", {"extra_title_variants": ["BI Analyst"], "wider_location": "Karnataka"})])
    out = LLMProvider(p, None).structured(BroadenPlan).invoke("x")
    assert out.wider_location == "Karnataka"


def test_tool_calling_model_drives_fetch(graph, make_ctx):
    """A bind_tools model that asks for one search, then stops: the node executes and logs it."""
    from scout.llm import ScriptedLLM

    tools_model = FakeToolChat(queue=[
        ("search_jobs", {"what": "data analyst", "where": "Bangalore", "country": "in", "max_days_old": 30, "page": 1}),
        ("none", {}),
    ])

    class Hybrid(ScriptedLLM):
        def with_tools(self, tools):
            return LLMProvider(tools_model).with_tools(tools)

    r = runner.start(graph, "Data Analyst, Bangalore", make_ctx(llm=Hybrid()))
    first = [a for a in r.brief.run_notes.search_attempts if a.round == 0]
    assert len(first) == 1 and first[0].what == "data analyst" and first[0].results == 50
