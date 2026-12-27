"""Find partners: filter out who cannot do the task, rank the rest, explain why."""
from . import config, db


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
    if is_busy(conn, agent["id"]):
        return "busy with another task"
    return None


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
        match = skill_match(agent, kind)
        rank = 100 * config.SKILL_WEIGHT * match + config.SCORE_WEIGHT * agent["score"]
        ranked.append({"id": agent["id"], "rank": round(rank, 1),
                       "reason": f"skill match {match:.0%}, score {agent['score']:.1f}, "
                                 f"rank {rank:.1f}"})
    ranked.sort(key=lambda c: (-c["rank"], c["id"]))

    chosen = f"best for {kind}: {ranked[0]['id']} ({ranked[0]['reason']})" if ranked \
        else f"nobody can do {kind}"
    others = [f"{c['id']} ranked lower ({c['rank']})" for c in ranked[1:]]
    others += [f"{c['id']} filtered out ({c['reason']})" for c in filtered]
    db.log(conn, requester_id, "discover", "; ".join([chosen, *others]))
    return {"ranked": ranked, "filtered": filtered}
