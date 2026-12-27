"""What each signed message does. All rules are enforced here, never in the agents."""
import json

from . import config, db, trust
from .discovery import discover, why_not
from .identity import Rejected, authenticate, find_forger
from .verifier import CHECKS


def process(message):
    """Authenticate, check for a human stop, act. Every refusal is logged with its reason."""
    sender = None
    try:
        # Committed first, so a message ID is used up even if the action is refused.
        with db.transaction() as conn:
            sender = authenticate(conn, message)
        with db.transaction() as conn:
            refuse_if_stopped(conn, sender["id"])
            handler = HANDLERS.get(message["type"])
            if not handler:
                raise Rejected(f"unknown message type '{message['type']}'", 422)
            return handler(conn, sender, message)
    except Rejected as error:
        # Until the signature is proven, never write the claimed ID as the actor.
        actor = sender["id"] if sender else "unverified"
        claim = "" if sender else f" (claimed to be '{message['sender']}')"
        with db.transaction() as conn:
            db.log(conn, actor, f"refused {message['type']}", error.reason + claim,
                   message["task_id"])
            if not sender:
                punish_proven_forger(conn, message)
        raise


def punish_proven_forger(conn, message):
    """Punish the key that really signed, once per message. The claimed victim loses nothing."""
    forger_id = find_forger(conn, message)
    if not forger_id:
        return
    mark = f"forged:{message['signature']}"
    if conn.execute("INSERT OR IGNORE INTO messages VALUES (?,?,?,?,0)",
                    (mark, forger_id, "forgery", message["task_id"])).rowcount:
        trust.punish_forgery(conn, forger_id, message["sender"])


def refuse_if_stopped(conn, agent_id):
    if db.globally_stopped(conn):
        raise Rejected("the whole network is stopped by a human", 423)
    if db.get_agent(conn, agent_id)["status"] == "stopped":
        raise Rejected(f"'{agent_id}' is stopped by a human", 423)


def need_permission(agent, permission):
    if permission not in agent["permissions"]:
        raise Rejected(f"'{agent['id']}' lacks permission '{permission}'")


def need_kind(message):
    kind = message["body"].get("kind")
    if not isinstance(kind, str) or kind not in config.TASKS:
        raise Rejected("unknown kind of task", 422)
    return kind


def need_job(message):
    job_id = message["body"].get("job_id")
    if not isinstance(job_id, str) or not job_id:
        raise Rejected("a job_id is required", 422)
    return job_id


def need_task(conn, message, sender, roles, status):
    """The task must exist, the sender must hold one of the roles, the status must fit."""
    task = db.get_task(conn, message["task_id"])
    if not task:
        raise Rejected("no such task", 404)
    if sender["id"] not in [task[role] for role in roles]:
        raise Rejected(f"only the {' or '.join(roles)} can do this")
    if task["status"] != status:
        raise Rejected(f"task is '{task['status']}', it must be '{status}'", 409)
    return task


def set_status(conn, task_id, status):
    conn.execute("UPDATE tasks SET status=? WHERE id=?", (status, task_id))


# --- Handlers -------------------------------------------------------------

def on_discover(conn, sender, message):
    need_permission(sender, "request_work")
    return discover(conn, sender["id"], need_kind(message), need_job(message))


def on_offer(conn, sender, message):
    need_permission(sender, "request_work")
    kind, job_id = need_kind(message), need_job(message)
    if not message["task_id"] or db.get_task(conn, message["task_id"]):
        raise Rejected("a new, unused task_id is required", 409)
    worker = db.get_agent(conn, message["recipient"])
    if not worker or worker["id"] == sender["id"]:
        raise Rejected("the recipient must be another registered agent", 422)
    reason = why_not(conn, worker, kind)
    if reason:
        raise Rejected(f"'{worker['id']}' cannot take this task: {reason}", 409)
    inputs = report_inputs(conn, sender, message) if kind == "write_report" else {}
    conn.execute(
        "INSERT INTO tasks (id, job_id, kind, requester, worker, status, inputs)"
        " VALUES (?,?,?,?,?,'offered',?)",
        (message["task_id"], job_id, kind, sender["id"], worker["id"], json.dumps(inputs)))
    db.log(conn, sender["id"], "offer", f"offered {kind} to {worker['id']}", message["task_id"])
    return {"status": "offered"}


def report_inputs(conn, sender, message):
    """The network copies in verified totals, so a requester cannot feed a writer bad numbers."""
    source = db.get_task(conn, str(message["body"].get("source_task")))
    if (not source or source["kind"] != "compute_totals" or source["status"] != "verified"
            or source["requester"] != sender["id"]):
        raise Rejected("a report needs your own verified compute_totals task as its source", 409)
    return source["result"]


def on_inbox(conn, sender, message):
    """Work waiting for this agent. Read-only, so it is not logged."""
    return {"offers": [task for task in db.all_tasks(conn)
                       if task["worker"] == sender["id"] and task["status"] == "offered"]}


def on_accept(conn, sender, message):
    task = need_task(conn, message, sender, ["worker"], "offered")
    reason = why_not(conn, sender, task["kind"])
    if reason:
        raise Rejected(f"cannot accept: {reason}", 409)
    set_status(conn, task["id"], "accepted")
    db.log(conn, sender["id"], "accept", f"accepted {task['kind']} from {task['requester']}",
           task["id"])
    return {"status": "accepted"}


def on_read_data(conn, sender, message):
    need_permission(sender, "read_sales_data")
    task = need_task(conn, message, sender, ["worker"], "accepted")
    db.log(conn, sender["id"], "read data", "read the sales CSV for its accepted task", task["id"])
    return {"csv": config.SALES_CSV.read_text(encoding="utf-8")}


def on_deliver(conn, sender, message):
    task = need_task(conn, message, sender, ["worker"], "accepted")
    note = str(message["body"].get("note", ""))[:200]
    conn.execute("UPDATE tasks SET status='delivered', result=?, note=? WHERE id=?",
                 (json.dumps(message["body"].get("result")), note, task["id"]))
    db.log(conn, sender["id"], "deliver", f"delivered {task['kind']}, not checked yet"
           + (f" ({note})" if note else ""), task["id"])
    return {"status": "delivered"}


def on_verify(conn, sender, message):
    """Either side may ask, so a requester cannot block credit by staying silent."""
    task = need_task(conn, message, sender, ["requester", "worker"], "delivered")
    problems = CHECKS[task["kind"]](task["result"])
    status = "failed" if problems else "verified"
    set_status(conn, task["id"], status)
    reason = "; ".join(problems) if problems else "recomputed from the CSV, everything matches"
    db.log(conn, "verifier", status, f"{task['kind']} by {task['worker']}: {reason}", task["id"])
    trust.after_verification(conn, task, passed=not problems)
    return {"status": status, "problems": problems}


def on_review(conn, sender, message):
    task = need_task(conn, message, sender, ["requester", "worker"], "verified")
    stars, comment = message["body"].get("stars"), message["body"].get("comment", "")
    if type(stars) is not int or not 1 <= stars <= 5:
        raise Rejected("stars must be a whole number from 1 to 5", 422)
    if conn.execute("SELECT 1 FROM reviews WHERE task_id=? AND reviewer=?",
                    (task["id"], sender["id"])).fetchone():
        raise Rejected("you already reviewed this task", 409)
    subject = task["worker"] if sender["id"] == task["requester"] else task["requester"]
    db.log(conn, sender["id"], "review", f"{stars} stars for {subject}: {comment}", task["id"])
    weight = trust.apply_review(conn, task, sender, subject, stars)
    conn.execute("INSERT INTO reviews VALUES (?,?,?,?,?,?)",
                 (task["id"], sender["id"], subject, stars, str(comment), weight))
    return {"subject": subject, "weight": weight}


def on_vouch(conn, sender, message):
    newcomer = db.get_agent(conn, message["recipient"])
    if not newcomer:
        raise Rejected("no such agent to vouch for", 404)
    reason = trust.why_not_vouch(conn, sender, newcomer)
    if reason:
        raise Rejected(reason, 409)
    trust.vouch(conn, sender, newcomer)
    return {"vouched_for": newcomer["id"]}


HANDLERS = {
    "discover": on_discover, "offer": on_offer, "inbox": on_inbox, "accept": on_accept,
    "read_data": on_read_data, "deliver": on_deliver, "verify": on_verify, "review": on_review,
    "vouch": on_vouch,
}
