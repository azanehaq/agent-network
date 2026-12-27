"""Find partners: filter out who cannot do the task, rank the rest, explain why."""
from . import config, db, trust


def skill_match(agent, kind):
    wanted = [config.TASKS[kind]["must_have"], *config.TASKS[kind]["nice_to_have"]]
    return sum(skill in agent["skills"] for skill in wanted) / len(wanted)


def is_busy(conn, agent_id):
    count = conn.execute(
        "SELECT COUNT(*) FROM tasks WHERE worker=? AND status='accepted'", (agent_id,)).fetchone()[0]
    return count >= config.CAPACITY


def why_not(conn, agent, kind):
    """The reason this agent cannot take this kind of task, or None if it can."""
    task = config.TASKS[kind]
    if agent["status"] == "stopped":
        return "stopped by a human"
    if task["must_have"] not in agent["skills"]:
        return f"lacks skill '{task['must_have']}'"
    if task["permission"] not in agent["permissions"]:
        return f"lacks permission '{task['permission']}'"
    if task["risk"] != "low" and not trust.trusted(conn, agent):
        return f"{trust.standing(conn, agent)}, low-risk tasks only"
    if is_busy(conn, agent["id"]):
        return "busy with another task"
    return None


def advantage(winner, runner_up):
    """Say in words what put the winner ahead."""
    better = []
    if winner["match"] > runner_up["match"]:
        better.append("better skill match")
    if winner["score"] > runner_up["score"]:
        better.append("higher score")
    return " and ".join(better) or "ID, which breaks the tie alphabetically"


def discover(conn, requester_id, kind, job_id):
    """Return ranked candidates and log the reason for the top choice."""
    failed_here = {row["worker"] for row in conn.execute(
        "SELECT worker FROM tasks WHERE requester=? AND job_id=? AND kind=? AND status='failed'",
        (requester_id, job_id, kind))}
    ranked, filtered = [], []
    for agent in db.all_agents(conn):
        if agent["id"] == requester_id:
            continue
        reason = why_not(conn, agent, kind)
        if agent["id"] in failed_here:
            reason = "already failed this work in this job"
        if reason:
            filtered.append({"id": agent["id"], "reason": reason})
            continue
        match, score = skill_match(agent, kind), trust.usable(conn, agent)
        rank = 100 * config.SKILL_WEIGHT * match + config.SCORE_WEIGHT * score
        ranked.append({"id": agent["id"], "rank": round(rank, 1), "match": match, "score": score,
                       "reason": f"skill match {match:.0%}, usable score {score:.1f}, "
                                 f"rank {rank:.1f}"})
    ranked.sort(key=lambda c: (-c["rank"], c["id"]))

    chosen = f"best for {kind}: {ranked[0]['id']} ({ranked[0]['reason']})" if ranked \
        else f"nobody can do {kind}"
    if len(ranked) > 1:
        chosen += f", chosen over {ranked[1]['id']} for its {advantage(ranked[0], ranked[1])}"
    others = [f"{c['id']} ranked lower ({c['reason']})" for c in ranked[1:]]
    others += [f"{c['id']} filtered out ({c['reason']})" for c in filtered]
    db.log(conn, requester_id, "discover", "; ".join([chosen, *others]))
    return {"ranked": ranked, "filtered": filtered}
