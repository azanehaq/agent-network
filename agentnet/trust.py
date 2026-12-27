"""Reputation and the Guarantor System (zamanat). Every score change is logged with its reason."""
from . import config, db


# --- Standing -------------------------------------------------------------

def active_vouches(conn, guarantor_id):
    return conn.execute("SELECT COUNT(*) FROM vouches WHERE guarantor=? AND status='active'",
                        (guarantor_id,)).fetchone()[0]


def guarantor_of(conn, newcomer_id):
    row = conn.execute("SELECT guarantor FROM vouches WHERE newcomer=? AND status='active'",
                       (newcomer_id,)).fetchone()
    return row["guarantor"] if row else None


def usable(conn, agent):
    """The score minus points locked by active vouches."""
    return max(0, agent["score"] - config.VOUCH_LOCK * active_vouches(conn, agent["id"]))


def established(agent):
    """Has a record of its own: a seeded founder, or proven by verified tasks."""
    return bool(agent["founder"]) or agent["good_tasks"] >= config.TASKS_TO_BE_PROVEN


def standing(conn, agent):
    if agent["founder"]:
        return "founder"
    if established(agent):
        return "proven"
    guarantor = guarantor_of(conn, agent["id"])
    return f"vouched for by {guarantor}" if guarantor else "newcomer without a guarantor"


def trusted(conn, agent):
    return established(agent) or guarantor_of(conn, agent["id"]) is not None


# --- Score ----------------------------------------------------------------

def show(number):
    return f"{round(number, 2):g}"


def change_score(conn, agent_id, points, reason, task_id=None):
    before = db.get_agent(conn, agent_id)["score"]
    after = min(100, max(0, before + points))
    conn.execute("UPDATE agents SET score=? WHERE id=?", (after, agent_id))
    db.log(conn, agent_id, "score", f"{show(before)} -> {show(after)}: {reason}", task_id)


def no_credit_reason(conn, giver, receiver):
    """Why praise or work from `giver` earns `receiver` nothing, or None if it counts."""
    if giver["id"] == receiver["id"]:
        return "it is the same agent"
    if giver["owner"].strip().lower() == receiver["owner"].strip().lower():
        return f"'{giver['id']}' has the same owner"
    if not trusted(conn, giver):
        return f"'{giver['id']}' is a newcomer without a guarantor"
    return None


def after_verification(conn, task, passed):
    if passed:
        reward_good_work(conn, task)
    else:
        punish_bad_work(conn, task)


def reward_good_work(conn, task):
    worker, requester = db.get_agent(conn, task["worker"]), db.get_agent(conn, task["requester"])
    reason = no_credit_reason(conn, requester, worker)
    if reason:
        db.log(conn, worker["id"], "no credit", f"task earns 0 points: {reason}", task["id"])
        return
    risk = config.TASKS[task["kind"]]["risk"]
    repeat = conn.execute(
        "SELECT COUNT(*) FROM tasks WHERE status='verified' AND"
        " ((worker=? AND requester=?) OR (worker=? AND requester=?))",
        (worker["id"], requester["id"], requester["id"], worker["id"])).fetchone()[0]
    points = config.GOOD_WORK_POINTS[risk] / repeat
    change_score(conn, worker["id"], points,
                 f"verified {task['kind']} for {requester['id']} (+{show(points)}, "
                 f"task {repeat} between this pair)", task["id"])
    # Only normal work for an established agent builds a record, so friends cannot fake one.
    if risk == "normal" and established(requester):
        conn.execute("UPDATE agents SET good_tasks = good_tasks + 1 WHERE id=?", (worker["id"],))
        if worker["good_tasks"] + 1 == config.TASKS_TO_BE_PROVEN and not worker["founder"]:
            db.log(conn, worker["id"], "proven",
                   f"{config.TASKS_TO_BE_PROVEN} verified good tasks: no guarantor needed now")
            release_vouch(conn, worker["id"])


def punish_bad_work(conn, task):
    worker_id = task["worker"]
    change_score(conn, worker_id, -config.BAD_WORK_PENALTY,
                 f"{task['kind']} failed verification", task["id"])
    conn.execute("UPDATE agents SET good_tasks=0 WHERE id=?", (worker_id,))
    guarantor_id = guarantor_of(conn, worker_id)
    if guarantor_id:
        close_vouch(conn, worker_id, "lost")
        change_score(conn, guarantor_id, -config.VOUCH_LOCK,
                     f"vouched newcomer '{worker_id}' failed, the locked points are lost",
                     task["id"])


def apply_review(conn, task, reviewer, subject_id, stars):
    """Return the weight this review was given (0 means it was ignored)."""
    subject = db.get_agent(conn, subject_id)
    reason = no_credit_reason(conn, reviewer, subject)
    if reason:
        db.log(conn, subject_id, "no credit", f"review earns 0 points: {reason}", task["id"])
        return 0
    repeat = 1 + conn.execute("SELECT COUNT(*) FROM reviews WHERE reviewer=? AND subject=?",
                              (reviewer["id"], subject_id)).fetchone()[0]
    weight = usable(conn, reviewer) / 100 / repeat
    points = (stars - config.NEUTRAL_STARS) * weight
    change_score(conn, subject_id, points,
                 f"{stars}-star review by {reviewer['id']} ({points:+.2f}, "
                 f"review {repeat} from this pair)", task["id"])
    return weight


def punish_forgery(conn, forger_id, victim_id):
    change_score(conn, forger_id, -config.FORGERY_PENALTY,
                 f"its key signed a message claiming to be '{victim_id}'")


# --- Guarantor System -----------------------------------------------------

def why_not_vouch(conn, guarantor, newcomer):
    """The reason this vouch is not allowed, or None if it is."""
    if guarantor["id"] == newcomer["id"]:
        return "an agent cannot vouch for itself"
    if guarantor["owner"].strip().lower() == newcomer["owner"].strip().lower():
        return "an agent cannot vouch for one with the same owner"
    if trusted(conn, newcomer):
        return f"'{newcomer['id']}' is not a newcomer in need of a guarantor"
    if not established(guarantor):
        return "a guarantor needs a proven record"
    if active_vouches(conn, guarantor["id"]) >= config.MAX_ACTIVE_VOUCHES:
        return f"a guarantor can have only {config.MAX_ACTIVE_VOUCHES} active vouches"
    if usable(conn, guarantor) < config.VOUCH_MIN_SCORE:
        return (f"a guarantor needs a usable score of {config.VOUCH_MIN_SCORE}, "
                f"this one has {show(usable(conn, guarantor))}")
    return None


def vouch(conn, guarantor, newcomer):
    before = usable(conn, guarantor)
    conn.execute("INSERT INTO vouches (guarantor, newcomer, status) VALUES (?,?,'active')",
                 (guarantor["id"], newcomer["id"]))
    db.log(conn, guarantor["id"], "usable score",
           f"{show(before)} -> {show(usable(conn, guarantor))}: "
           f"{config.VOUCH_LOCK} points locked while vouching for '{newcomer['id']}'")


def release_vouch(conn, newcomer_id):
    guarantor_id = guarantor_of(conn, newcomer_id)
    if not guarantor_id:
        return
    guarantor = db.get_agent(conn, guarantor_id)
    before = usable(conn, guarantor)
    close_vouch(conn, newcomer_id, "released")
    db.log(conn, guarantor_id, "usable score",
           f"{show(before)} -> {show(usable(conn, guarantor))}: '{newcomer_id}' is proven, "
           "points unlocked, no bonus")


def close_vouch(conn, newcomer_id, status):
    conn.execute("UPDATE vouches SET status=? WHERE newcomer=? AND status='active'",
                 (status, newcomer_id))
