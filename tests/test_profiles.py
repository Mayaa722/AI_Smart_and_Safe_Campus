from smartcampus.config import benchmark_settings, load_models, load_settings, profile
from smartcampus.evaluation import benchmark
from smartcampus.llm import LLMClient


def test_only_active_writers_are_listed():
    assert set(load_models()) == set(benchmark.WRITERS) == {
        "gpt-6-luna", "gemini-3.5-flash-lite", "claude-haiku-5-5"}
    assert all(LLMClient(name).spec["model"] for name in load_settings()["models"].values())


def test_app_defaults_do_not_leak_into_research(monkeypatch):
    before = benchmark_settings()
    custom = profile("app")
    custom["models"]["generator"] = "gpt-6-luna"
    custom["prompt_version"] = "B"
    monkeypatch.setattr("smartcampus.config.profile", lambda name: custom if name=="app" else profile(name))
    assert load_settings()["prompt_version"] == "B"
    assert benchmark_settings() == before
    assert not before["verify"]["enabled"]


def test_app_cannot_select_paid_judge():
    judge = LLMClient(load_settings()["models"]["judge"]).spec
    assert judge["model"].endswith(":free")
    paid = benchmark.clients()[benchmark.J].spec
    assert paid["model"] == judge["model"].removesuffix(":free")
    assert paid["key_env"] != judge["key_env"]
    assert set(benchmark.LIMITS) == {m.spec["model"] for m in benchmark.clients().values()}
