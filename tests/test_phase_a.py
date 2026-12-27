"""Identity, profiles, discovery, teamwork and human stop."""
import json

import pytest

from agentnet import config, db, identity
from agentnet.agents import Analyst, Coordinator, Generalist, Refused
from agentnet.scenarios import working
from agentnet.verifier import check_report, true_totals


def state(http):
    return http.get("/state").json()


def offer_totals(coordinator, worker_id, task_id="task-one"):
    return coordinator.send("offer", worker_id, task_id, kind="compute_totals", job_id="job")


# --- Identity ---

def test_tampered_and_forged_messages_are_refused(http, team):
    _, analyst, writer = team
    tampered = {**analyst.message("inbox"), "type": "discover"}
    assert http.post("/messages", json=tampered).status_code == 401
    forged = identity.sign({**analyst.message("inbox")}, writer.key)
    assert http.post("/messages", json=forged).status_code == 401
    refusals = [e for e in state(http)["activity"] if e["action"].startswith("refused")]
    assert [e["actor"] for e in refusals] == ["unverified", "unverified"]


def test_replay_is_refused_without_hurting_the_signer(http, team):
    analyst = team[1]
    message = analyst.message("inbox")
    assert http.post("/messages", json=message).status_code == 200
    replay = http.post("/messages", json=message)
    assert replay.status_code == 409 and "replayed" in replay.json()["detail"]
    assert state(http)["agents"][1]["score"] == config.FOUNDER_SCORE


def test_old_message_is_refused(http, team):
    analyst = team[1]
    old = analyst.message("inbox")
    old = identity.sign({**old, "timestamp": old["timestamp"] - 1000}, analyst.key)
    assert http.post("/messages", json=old).status_code == 401


def test_taken_id_and_self_made_founder_are_refused(http, team):
    with pytest.raises(Refused, match="already taken"):
        Analyst(http, "analyst", "owner-x").register()
    with pytest.raises(Refused, match="human token"):
        Analyst(http, "sneaky", "owner-x").register(human_token="guess")


# --- Permissions ---

def test_permissions_are_enforced_by_the_server(http, team):
    coordinator, analyst, writer = team
    with pytest.raises(Refused, match="lacks permission 'request_work'"):
        analyst.send("discover", kind="compute_totals", job_id="job")
    with pytest.raises(Refused, match="lacks permission 'read_sales_data'"):
        writer.send("read_data", task_id="any")


# --- Discovery ---

@pytest.mark.parametrize("change, winner, why", [
    (None, "analyst", "better skill match"),
    ("UPDATE agents SET skills='[\"compute_totals\"]', score=CASE id WHEN 'analyst' THEN 60"
     " ELSE 80 END WHERE id IN ('analyst', 'generalist')", "generalist", "higher score"),
    ("UPDATE agents SET skills='[\"compute_totals\", \"sales_data\"]', score=85"
     " WHERE id='generalist'", "generalist", "higher score"),
    ("UPDATE agents SET skills='[\"compute_totals\"]', score=79 WHERE id='analyst'",
     "generalist", "higher score"),
])
def test_winner_follows_score_and_skill_match(http, team, human, change, winner, why):
    coordinator, analyst, writer = team
    generalist = Generalist(http, "generalist", "owner-d")
    generalist.register(human_token=config.HUMAN_TOKEN)
    if change:
        with db.transaction() as conn:
            conn.execute(change)
    report = coordinator.run_job(working([analyst, generalist, writer]))
    assert report["ok"] and report["team"] == ["coordinator", winner, "writer"]
    reason = next(e["reason"] for e in state(http)["activity"] if e["action"] == "discover")
    assert f"best for compute_totals: {winner}" in reason
    assert f"for its {why}" in reason and reason.count("rank ") == 2


def test_busy_agent_is_filtered_and_the_reason_is_logged(http, team):
    coordinator, analyst, _ = team
    Analyst(http, "newbie", "owner-d").register(human_token=config.HUMAN_TOKEN)
    offer_totals(coordinator, "analyst")
    analyst.send("accept", task_id="task-one")
    found = coordinator.send("discover", kind="compute_totals", job_id="job")
    assert [c["id"] for c in found["ranked"]] == ["newbie"]
    assert "analyst filtered out (busy with another task)" in state(http)["activity"][-1]["reason"]
    with pytest.raises(Refused, match="busy"):
        offer_totals(coordinator, "analyst", "task-two")


# --- Teamwork ---

def test_three_agents_finish_the_job(http, team):
    coordinator, analyst, writer = team
    report = coordinator.run_job(working([analyst, writer]))
    assert report["ok"] and "Total revenue: 110960" in report["text"]
    assert report["team"] == ["coordinator", "analyst", "writer"]
    assert [t["status"] for t in state(http)["tasks"]] == ["verified", "verified"]


def test_only_the_named_worker_can_accept(http, team):
    coordinator, _, writer = team
    offer_totals(coordinator, "analyst")
    with pytest.raises(Refused, match="only the worker"):
        writer.send("accept", task_id="task-one")


def test_wrong_totals_fail_and_cannot_be_reviewed(http, team):
    coordinator, analyst, _ = team
    offer_totals(coordinator, "analyst")
    analyst.send("accept", task_id="task-one")
    analyst.send("deliver", task_id="task-one", result={**true_totals(), "revenue": 1})
    assert coordinator.send("verify", task_id="task-one")["status"] == "failed"
    with pytest.raises(Refused, match="must be 'verified'"):
        coordinator.send("review", task_id="task-one", stars=5)


def test_totals_match_numbers_worked_out_by_hand():
    assert true_totals() == {
        "orders": 12, "units": 438, "revenue": 110960,
        "by_region": {"Lahore": 38660, "Karachi": 42350, "Islamabad": 17840, "Peshawar": 12110},
        "by_product": {"Rice": 56960, "Tea": 38250, "Soap": 15750},
    }


def test_report_checker_catches_wrong_missing_and_extra_numbers(team):
    good = team[2].llm.write(true_totals())
    assert check_report(good) == []
    assert check_report(good.replace("Total units: 438", "Total units: 12"))
    assert check_report(good.replace("Total units: 438", ""))
    assert check_report(good + "\nGrowth was 55 percent")


def test_malformed_input_is_refused_not_a_crash(http, team):
    coordinator, analyst, _ = team
    with pytest.raises(Refused, match="verified compute_totals"):
        coordinator.send("offer", "writer", "task-two", kind="write_report", job_id="job",
                         source_task={"not": "text"})
    message = analyst.message("deliver", task_id="task-one", result=0)
    raw = json.dumps({**message, "body": {"result": float("nan")}})
    response = http.post("/messages", content=raw, headers={"Content-Type": "application/json"})
    assert response.status_code in (401, 422)
    assert http.get("/state").status_code == 200


# --- Human control ---

def test_stop_halts_a_task_midway(http, team, human):
    coordinator, analyst, _ = team
    offer_totals(coordinator, "analyst")
    analyst.send("accept", task_id="task-one")
    http.post("/human/stop", json={"agent_id": "analyst"}, headers=human)
    with pytest.raises(Refused, match="stopped by a human"):
        analyst.send("deliver", task_id="task-one", result=true_totals())
    http.post("/human/resume", json={"agent_id": "analyst"}, headers=human)
    with pytest.raises(Refused, match="halted"):
        analyst.send("deliver", task_id="task-one", result=true_totals())


def test_global_stop_blocks_everyone_and_needs_a_human(http, team, human):
    assert http.post("/human/stop", json={}).status_code == 401
    http.post("/human/stop", json={}, headers=human)
    with pytest.raises(Refused, match="whole network"):
        team[0].send("inbox")
    with pytest.raises(Refused, match="whole network"):
        Coordinator(http, "late", "owner-d").register()
    http.post("/human/resume", json={}, headers=human)
    assert team[0].send("inbox") == {"offers": []}
