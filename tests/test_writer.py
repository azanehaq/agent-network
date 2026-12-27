"""The Writer with a real-style LLM. No test calls Gemini: the client is replaced by a fake."""
from types import SimpleNamespace

import pytest

from agentnet import config, llm, scenarios
from agentnet.verifier import true_totals

WRONG = llm.MockLLM().write(true_totals()).replace("Total units: 438", "Total units: 999")


@pytest.fixture(autouse=True)
def database(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "test.db")


def gemini(*answers):
    """A GeminiLLM whose client returns these answers, or raises them, in order."""
    model, waiting, calls = llm.GeminiLLM("secret-key", "test-model"), list(answers), []

    def create(**request):
        calls.append(request)
        answer = waiting.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return SimpleNamespace(output_text=answer)

    model.client = SimpleNamespace(interactions=SimpleNamespace(create=create))
    return model, calls


def test_a_wrong_number_is_retried_once_with_the_reason():
    good = llm.MockLLM().write(true_totals()) + "\nLahore and Karachi led the sales."
    model, calls = gemini(WRONG, good)
    report = scenarios.demo(llm=model)
    assert report["ok"] and len(calls) == 2
    assert "should be 438, got 999" in calls[1]["input"]


def test_two_wrong_drafts_fail_honestly(capsys):
    model, calls = gemini(WRONG, WRONG)
    assert not scenarios.demo(llm=model)["ok"]
    output = capsys.readouterr().out
    assert len(calls) == 2
    assert "JOB NOT FINISHED" in output and "FINAL REPORT" not in output
    assert "80 -> 65: write_report failed verification" in output


def test_an_api_error_is_clear_and_never_shows_the_key(capsys):
    model, _ = gemini(RuntimeError("bad request with secret-key inside"))
    assert not scenarios.demo(llm=model)["ok"]
    output = capsys.readouterr().out
    assert "Gemini call failed" in output and "secret-key" not in output


def test_mode_comes_from_the_environment(monkeypatch):
    monkeypatch.delenv("LLM_MODE", raising=False)
    assert llm.get_llm().mode == "mock LLM"
    monkeypatch.setenv("LLM_MODE", "real")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    with pytest.raises(llm.WriterFailed, match="GEMINI_API_KEY is empty"):
        llm.get_llm()
    monkeypatch.setenv("GEMINI_API_KEY", "some-key")
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    assert llm.get_llm().mode == f"real LLM ({llm.DEFAULT_MODEL})"
