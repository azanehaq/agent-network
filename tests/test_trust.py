"""Scores, reviews and the Guarantor System."""
import pytest

from agentnet import config, db, identity, trust
from agentnet.agents import Analyst, BadAnalyst, Coordinator, Refused
from agentnet.scenarios import agent_state, newcomer, state, working


def score(http, agent_id):
    return agent_state(http, agent_id)["score"]


def usable(http, agent_id):
    return agent_state(http, agent_id)["usable_score"]


def do_task(requester, worker, task_id, kind="compute_totals", stars=5):
    requester.send("offer", worker.id, task_id, kind=kind, job_id=task_id)
    worker.step()
    status = requester.send("verify", task_id=task_id)["status"]
    if status == "verified" and stars:
        requester.send("review", worker.id, task_id, stars=stars)
    return status


def reasons(http, action):
    return [e["reason"] for e in state(http)["activity"] if e["action"] == action]


# --- Score ---

def test_worked_example_from_the_plan(http, team):
    coordinator, _, writer = team
    nadia = newcomer(http, Analyst, "nadia", "owner-n")
    writer.send("vouch", "nadia")
    assert (score(http, "writer"), usable(http, "writer")) == (80, 70)
    for n, expected in enumerate([35.6, 38.4, 40.27]):
        do_task(coordinator, nadia, f"task-{n}")
        assert score(http, "nadia") == pytest.approx(expected, abs=0.01)
    assert (score(http, "writer"), usable(http, "writer")) == (80, 80)
    assert agent_state(http, "nadia")["standing"] == "proven"


def test_score_stays_within_0_and_100(http, team):
    with db.transaction() as conn:
        trust.change_score(conn, "analyst", 500, "test")
    assert score(http, "analyst") == 100
    with db.transaction() as conn:
        trust.change_score(conn, "analyst", -500, "test")
    assert score(http, "analyst") == 0


def test_every_score_change_is_logged_with_its_reason(http, team):
    coordinator, _, writer = team
    omar = newcomer(http, BadAnalyst, "omar", "owner-o")
    writer.send("vouch", "omar")
    do_task(coordinator, omar, "task-1")
    assert reasons(http, "score") == [
        "30 -> 15: compute_totals failed verification",
        "80 -> 70: vouched newcomer 'omar' failed, the locked points are lost"]


def test_same_owner_counts_for_nothing(http, team):
    coordinator = team[0]
    twin = Analyst(http, "twin", "Owner-Amna ")  # same owner as coordinator, written differently
    twin.register(human_token=config.HUMAN_TOKEN)
    do_task(coordinator, twin, "task-1")
    assert score(http, "twin") == config.FOUNDER_SCORE
    assert state(http)["reviews"][0]["weight"] == 0


def test_review_from_newcomer_without_guarantor_has_no_weight(http, team):
    stranger = newcomer(http, Coordinator, "stranger", "owner-s")
    do_task(stranger, team[1], "task-1", stars=1)
    assert score(http, "analyst") == config.FOUNDER_SCORE


def test_no_self_tasks_and_one_review_per_task(http, team):
    coordinator, analyst, _ = team
    with pytest.raises(Refused, match="another registered agent"):
        coordinator.send("offer", "coordinator", "self", kind="compute_totals", job_id="job")
    do_task(coordinator, analyst, "task-1")
    with pytest.raises(Refused, match="already reviewed"):
        coordinator.send("review", "analyst", "task-1", stars=5)


def test_rewards_for_one_pair_stop_after_five_but_penalties_do_not(http, team):
    coordinator, analyst, _ = team
    for n in range(5):
        do_task(coordinator, analyst, f"task-{n}")
    top = score(http, "analyst")
    do_task(coordinator, analyst, "task-6")
    assert score(http, "analyst") == top
    assert sum("already rewarded 5 times" in r for r in reasons(http, "no credit")) == 2
    do_task(coordinator, analyst, "task-7", stars=1)
    after_review = score(http, "analyst")
    assert after_review < top
    analyst.do = lambda task: {}
    assert do_task(coordinator, analyst, "task-8") == "failed"
    assert score(http, "analyst") == pytest.approx(after_review - config.BAD_WORK_PENALTY)


def test_founder_below_35_loses_trusted_standing(http, team):
    coordinator, analyst, _ = team
    with db.transaction() as conn:
        conn.execute("UPDATE agents SET score=50 WHERE id='analyst'")
    good_work, analyst.do = analyst.do, lambda task: {}
    do_task(coordinator, analyst, "task-1")
    assert agent_state(http, "analyst")["standing"] == "founder"  # exactly 35 is still trusted
    do_task(coordinator, analyst, "task-2")
    assert agent_state(http, "analyst")["standing"] == "trusted standing lost"
    assert "score is below 35" in reasons(http, "standing")[0]
    with pytest.raises(Refused, match="low-risk tasks only"):
        do_task(coordinator, analyst, "task-3")
    newcomer(http, Analyst, "nadia", "owner-n")
    with pytest.raises(Refused, match="trusted standing"):
        analyst.send("vouch", "nadia")
    team[2].send("vouch", "analyst")  # a guarantor opens normal work again
    analyst.do = good_work
    assert do_task(coordinator, analyst, "task-4") == "verified"


def test_proven_agent_below_35_loses_trusted_standing(http, team):
    nadia = newcomer(http, Analyst, "nadia", "owner-n")
    team[2].send("vouch", "nadia")
    for n in range(3):
        do_task(team[0], nadia, f"task-{n}")
    with db.transaction() as conn:
        trust.change_score(conn, "nadia", -6, "test")
    assert agent_state(http, "nadia")["standing"] == "trusted standing lost"
    with pytest.raises(Refused, match="low-risk tasks only"):
        do_task(team[0], nadia, "task-4")


def test_a_second_guarantor_gets_the_points_back_too(http, team):
    """After an early failure, three good tasks must still release the new vouch."""
    coordinator, analyst, writer = team
    omar = newcomer(http, BadAnalyst, "omar", "owner-o")
    writer.send("vouch", "omar")
    do_task(coordinator, omar, "bad")
    analyst.send("vouch", "omar")
    omar.do = lambda task: Analyst.do(omar, task)
    for n in range(3):
        do_task(coordinator, omar, f"good-{n}")
    assert usable(http, "analyst") == 80
    assert agent_state(http, "omar")["standing"] == "trusted standing lost"  # score still low


# --- Guarantor System ---

def test_newcomer_without_guarantor_gets_only_low_risk_work(http, team):
    nadia = newcomer(http, Analyst, "nadia", "owner-n")
    with pytest.raises(Refused, match="low-risk tasks only"):
        do_task(team[0], nadia, "task-1")
    for n in range(4):
        assert do_task(team[0], nadia, f"small-{n}", kind="count_orders") == "verified"
    assert agent_state(http, "nadia")["standing"] == "newcomer without a guarantor"


def test_work_for_a_friend_without_a_record_does_not_make_an_agent_proven(http, team):
    friend = newcomer(http, Coordinator, "friend", "owner-f")
    nadia = newcomer(http, Analyst, "nadia", "owner-n")
    for agent in (friend, nadia):
        team[2].send("vouch", agent.id)
    for n in range(4):
        do_task(friend, nadia, f"task-{n}")
    assert agent_state(http, "nadia")["good_tasks"] == 0


def test_who_may_not_vouch(http, team):
    writer = team[2]
    newcomer(http, Analyst, "cousin", "owner-chand")
    other = newcomer(http, Analyst, "other", "owner-x")
    newcomer(http, Analyst, "third", "owner-y")
    with pytest.raises(Refused, match="itself"):
        writer.send("vouch", "writer")
    with pytest.raises(Refused, match="same owner"):
        writer.send("vouch", "cousin")
    with pytest.raises(Refused, match="not a newcomer"):
        writer.send("vouch", "analyst")
    with pytest.raises(Refused, match="proven record"):
        other.send("vouch", "third")
    writer.send("vouch", "other")
    with pytest.raises(Refused, match="not a newcomer"):
        team[1].send("vouch", "other")


def test_no_more_than_two_active_vouches(http, team):
    with db.transaction() as conn:
        conn.execute("UPDATE agents SET score=100 WHERE id='writer'")  # score is not the limit
    for n in range(3):
        newcomer(http, Analyst, f"new-{n}", f"owner-{n}")
    team[2].send("vouch", "new-0")
    team[2].send("vouch", "new-1")
    assert usable(http, "writer") == 80
    with pytest.raises(Refused, match="only 2 active"):
        team[2].send("vouch", "new-2")


def test_vouching_needs_70_usable_points(http, team):
    with db.transaction() as conn:
        conn.execute("UPDATE agents SET score=75 WHERE id='writer'")
    for n in range(2):
        newcomer(http, Analyst, f"new-{n}", f"owner-{n}")
    team[2].send("vouch", "new-0")
    with pytest.raises(Refused, match="this one has 65"):
        team[2].send("vouch", "new-1")


def test_locked_points_are_released_only_once(http, team):
    coordinator, _, writer = team
    nadia = newcomer(http, Analyst, "nadia", "owner-n")
    writer.send("vouch", "nadia")
    for n in range(5):
        do_task(coordinator, nadia, f"task-{n}")
    assert (score(http, "writer"), usable(http, "writer")) == (80, 80)
    assert sum("points unlocked" in r for r in reasons(http, "usable score")) == 1


def test_guarantor_pays_only_once_and_newcomer_loses_normal_work(http, team):
    coordinator, _, writer = team
    omar = newcomer(http, BadAnalyst, "omar", "owner-o")
    writer.send("vouch", "omar")
    do_task(coordinator, omar, "task-1")
    omar.do = lambda task: {"orders": 999}
    assert do_task(coordinator, omar, "task-2", kind="count_orders") == "failed"
    assert (score(http, "writer"), score(http, "omar")) == (70, 0)
    with pytest.raises(Refused, match="low-risk tasks only"):
        do_task(coordinator, omar, "task-3")


# --- Human stop ---

@pytest.mark.parametrize("target", ["nadia", "coordinator", None])
def test_stopping_mid_task_costs_no_reputation(http, team, human, target):
    coordinator, _, writer = team
    nadia = newcomer(http, Analyst, "nadia", "owner-n")
    writer.send("vouch", "nadia")
    coordinator.send("offer", "nadia", "task-1", kind="compute_totals", job_id="job")
    nadia.send("accept", task_id="task-1")
    before = {a["id"]: a["score"] for a in state(http)["agents"]}
    http.post("/human/stop", json={"agent_id": target}, headers=human)
    with pytest.raises(Refused):
        nadia.send("deliver", task_id="task-1", result={})
    http.post("/human/resume", json={"agent_id": target}, headers=human)
    with pytest.raises(Refused, match="halted"):
        coordinator.send("verify", task_id="task-1")
    assert {a["id"]: a["score"] for a in state(http)["agents"]} == before


# --- Forgery ---

def test_a_forged_message_is_punished_once_however_often_it_is_resent(http, team):
    analyst = team[1]
    mallory = newcomer(http, Analyst, "mallory", "owner-m")
    forged = identity.sign(analyst.message("inbox"), mallory.key)
    for _ in range(3):
        assert http.post("/messages", json=forged).status_code == 401
    assert (score(http, "mallory"), score(http, "analyst")) == (10, 80)
