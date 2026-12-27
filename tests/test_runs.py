"""Runs started from the dashboard."""
import time

import pytest

from agentnet import attacks, config, llm, runs, scenarios


def start(http, human, name):
    return http.post("/human/run", json={"name": name}, headers=human)


def wait_until_done(http, seconds=60):
    deadline = time.time() + seconds
    while time.time() < deadline:
        run = http.get("/state").json()["run"]
        if run["status"] != "running" and not runs._one_at_a_time.locked():
            return run
        time.sleep(0.02)
    pytest.fail("the run did not end")


def wait_for_accepted(http):
    for _ in range(500):
        if any(t["status"] == "accepted" for t in http.get("/state").json()["tasks"]):
            return
        time.sleep(0.01)
    pytest.fail("no task was accepted")


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(config, "RUN_PAUSES", dict.fromkeys(config.RUN_PAUSES, 0))
    monkeypatch.setenv("LLM_MODE", "mock")


def without_keys(result):
    """Drop public keys, which are new in every run."""
    if isinstance(result, dict):
        return {k: without_keys(v) for k, v in result.items() if k != "public_key"}
    return result


@pytest.mark.parametrize("name, same_function", [
    ("demo", scenarios.demo), ("guarantor", scenarios.guarantor),
    ("impersonation", attacks.impersonation), ("fake_reviews", attacks.fake_reviews),
    ("bad_work", attacks.bad_work)])
def test_each_button_gives_the_same_result_as_the_terminal(http, human, name, same_function):
    assert start(http, human, name).status_code == 200
    run = wait_until_done(http)
    assert (run["name"], run["status"], run["error"]) == (name, "finished", None)
    assert without_keys(run["result"]) == without_keys(same_function())


def test_runs_need_the_token_and_a_known_name(http, human):
    assert http.post("/human/run", json={"name": "demo"}).status_code == 401
    assert start(http, human, "os.system").status_code == 422
    assert not runs._one_at_a_time.locked()


def test_second_run_is_refused_and_stop_works_during_a_run(http, human, monkeypatch):
    monkeypatch.setitem(config.RUN_PAUSES, "demo", 0.2)
    assert start(http, human, "demo").status_code == 200
    second = start(http, human, "bad_work")
    assert second.status_code == 409 and "'demo' is still running" in second.json()["detail"]
    wait_for_accepted(http)
    http.post("/human/stop", json={"agent_id": "analyst"}, headers=human)
    run = wait_until_done(http)
    assert run["status"] == "not finished" and "stopped by a human" in run["error"]
    assert [t["status"] for t in http.get("/state").json()["tasks"]] == ["halted"]


@pytest.mark.parametrize("name", ["impersonation", "fake_reviews", "bad_work"])
def test_an_attack_stopped_by_a_human_gets_no_verdict(http, human, monkeypatch, name):
    monkeypatch.setitem(config.RUN_PAUSES, name, 0.1)
    start(http, human, name)
    wait_for_accepted(http)
    http.post("/human/stop", json={}, headers=human)
    run = wait_until_done(http)
    assert (run["status"], run["result"]) == ("not finished", None)
    assert "stopped by a human" in run["error"]
    refused = start(http, human, name)
    assert refused.status_code == 409 and "resume it" in refused.json()["detail"]


def test_attacks_use_mock_even_when_real_mode_is_set(http, human, monkeypatch):
    def forbidden():
        raise AssertionError("an attack asked for the configured LLM")
    monkeypatch.setattr(llm, "get_llm", forbidden)
    start(http, human, "bad_work")
    assert wait_until_done(http)["result"]["verdict"] == "BLOCKED"


def test_real_mode_without_a_key_is_explained(http, human, monkeypatch):
    monkeypatch.setenv("LLM_MODE", "real")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    start(http, human, "demo")
    assert "GEMINI_API_KEY is empty" in wait_until_done(http)["error"]


@pytest.mark.parametrize("mode, key, shown", [
    ("", "", "mock LLM"),
    ("real", "very-secret-key", "real LLM (test-model)"),
    ("real", "", "real LLM, but no key is set"),
    ("typo", "very-secret-key", "an invalid LLM_MODE setting")])
def test_the_page_shows_the_configured_mode_but_never_the_key(http, monkeypatch, mode, key, shown):
    monkeypatch.setenv("LLM_MODE", mode)
    monkeypatch.setenv("GEMINI_API_KEY", key)
    monkeypatch.setenv("GEMINI_MODEL", "test-model")
    response = http.get("/state")
    assert response.json()["configured_mode"] == shown
    assert "very-secret-key" not in response.text
