"""The attacks: expected outcomes, and proof that verdicts are computed, not written in."""
import pytest

from agentnet import attacks, config, identity, messages, trust


@pytest.fixture(autouse=True)
def database(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "test.db")


def test_impersonation_is_blocked_and_the_victim_loses_nothing():
    result = attacks.impersonation()
    assert result["verdict"] == "BLOCKED"
    assert result["after"]["analyst"]["score"] >= result["before"]["analyst"]["score"]
    assert result["after"]["mallory"]["score"] < result["before"]["mallory"]["score"]


def test_fake_reviews_fail_without_a_guarantor_and_partly_work_with_one():
    results = attacks.fake_reviews()
    assert results["a"]["verdict"] == "BLOCKED"
    assert results["a"]["after"]["star"]["score"] == config.NEWCOMER_SCORE
    assert results["b"]["verdict"] == "PARTIAL"


def test_bad_work_is_caught_and_the_job_still_finishes():
    result = attacks.bad_work()
    assert result["verdict"] == "BLOCKED" and result["report"]["ok"]
    assert result["after"]["shady"]["score"] == 15


# --- Switch a defence off: the verdict must change ---

def test_without_signature_checks_impersonation_gets_through(monkeypatch):
    monkeypatch.setattr(identity, "signature_ok", lambda content, key: True)
    assert attacks.impersonation()["verdict"] == "GOT THROUGH"


def test_without_the_credit_rule_fake_reviews_gain(monkeypatch):
    monkeypatch.setattr(trust, "no_credit_reason", lambda *args: None)
    assert attacks.fake_reviews()["a"]["verdict"] != "BLOCKED"


def test_without_the_verifier_bad_work_gets_through(monkeypatch):
    monkeypatch.setitem(messages.CHECKS, "compute_totals", lambda result: [])
    assert attacks.bad_work()["verdict"] == "GOT THROUGH"
