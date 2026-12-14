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


def test_provider_selection(monkeypatch):
    from scout import config
    from scout.llm import missing_llm_key
    for k in ["ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GOOGLE_API_KEY", "GEMINI_API_KEY", "LLM_PROVIDER", "OPENAI_MODEL"]:
        monkeypatch.delenv(k, raising=False)
    assert config.llm_settings().provider == "anthropic" and missing_llm_key() == "ANTHROPIC_API_KEY"
    monkeypatch.setenv("OPENAI_API_KEY", "x")
    assert config.llm_settings().provider == "openai"            # auto picks the provider with a key
    assert config.llm_settings("gemini").model.startswith("google_genai:")
    assert missing_llm_key("gemini") == "GOOGLE_API_KEY"
    monkeypatch.setenv("GEMINI_API_KEY", "y")
    assert missing_llm_key("gemini") is None                     # GEMINI_API_KEY accepted too
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    assert config.llm_settings().provider == "gemini"
    monkeypatch.setenv("OPENAI_MODEL", "my-model")
    assert config.llm_settings("openai").model == "openai:my-model"
    assert config.providers_with_keys() == ["openai", "gemini"]


def test_each_provider_builds_a_chat_model(monkeypatch):
    """init_chat_model can construct all three providers (no network call is made)."""
    from scout.llm import LLMProvider
    for k, v in {"ANTHROPIC_API_KEY": "a", "OPENAI_API_KEY": "o", "GOOGLE_API_KEY": "g"}.items():
        monkeypatch.setenv(k, v)
    for p in ["anthropic", "openai", "gemini"]:
        llm = LLMProvider.from_env(p)
        assert llm.primary is not None and llm.fallback is not None


class TimeoutChat(FakeToolChat):
    """A model that is down or rate-limited: every call fails with a timeout."""

    def _generate(self, messages, stop=None, run_manager=None, **kw):
        self.seen += 1
        raise TimeoutError("simulated 30s timeout")


def test_timed_out_model_is_not_retried_and_is_skipped_for_the_rest_of_the_run():
    """The slow-run bug: a timing-out model was retried and re-tried per call (minutes per step)."""
    primary = TimeoutChat()
    good = ("BroadenPlan", {"extra_title_variants": ["BI Analyst"], "wider_location": "Karnataka"})
    fallback = FakeToolChat(queue=[good, good])
    llm = LLMProvider(primary, fallback)
    assert llm.structured(BroadenPlan).invoke("a").wider_location == "Karnataka"
    assert llm.structured(BroadenPlan).invoke("b").wider_location == "Karnataka"
    assert primary.seen == 1          # one failed attempt, no retry, then skipped for later calls
    assert fallback.seen == 2


def test_when_both_models_fail_later_calls_fail_instantly():
    import pytest

    primary, fallback = TimeoutChat(), TimeoutChat()
    llm = LLMProvider(primary, fallback)
    for _ in range(3):
        with pytest.raises(Exception):
            llm.structured(BroadenPlan).invoke("x")
    assert primary.seen == 1 and fallback.seen == 1   # the node's rule-based fallback takes over at once


def test_gemini_gets_low_thinking_and_short_timeout(monkeypatch):
    from scout import config

    monkeypatch.setenv("GOOGLE_API_KEY", "test-key")
    llm = LLMProvider.from_env("gemini")
    assert llm.primary.reasoning_effort == config.GEMINI_THINKING_LEVEL
    assert llm.primary.timeout == config.LLM_TIMEOUT_S and llm.primary.max_retries == 0


class BusyOnceChat(FakeToolChat):
    """First call: 503 high demand; then answers normally."""

    def _generate(self, messages, stop=None, run_manager=None, **kw):
        if self.seen == 0:
            self.seen += 1
            raise RuntimeError("503 UNAVAILABLE. This model is currently experiencing high demand.")
        return super()._generate(messages, stop, run_manager, **kw)


def test_busy_503_gets_one_quick_retry(monkeypatch):
    from scout import config

    monkeypatch.setattr(config, "LLM_BUSY_RETRY_WAITS_S", (0, 0))
    primary = BusyOnceChat(queue=[("BroadenPlan", {"extra_title_variants": ["BI Analyst"], "wider_location": "Karnataka"})])
    llm = LLMProvider(primary, None)
    assert llm.structured(BroadenPlan).invoke("x").wider_location == "Karnataka"
    assert primary.seen == 2 and not llm.dead


def test_gemini_has_two_backup_models_from_other_tiers(monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "test-key")
    llm = LLMProvider.from_env("gemini")
    assert [m.model.split("/")[-1] for m in llm.fallbacks] == ["gemini-3.6-flash", "gemini-3.5-flash-lite"]


def test_second_backup_used_when_first_two_are_down():
    good = ("BroadenPlan", {"extra_title_variants": ["BI Analyst"], "wider_location": "Karnataka"})
    third = FakeToolChat(queue=[good])
    llm = LLMProvider(TimeoutChat(), [TimeoutChat(), third])
    assert llm.structured(BroadenPlan).invoke("x").wider_location == "Karnataka"
