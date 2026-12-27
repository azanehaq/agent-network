"""The demos. Each starts from an empty network and calls the real API in-process."""
import time

from fastapi.testclient import TestClient

from . import config, db
from .agents import Analyst, BadAnalyst, Coordinator, Generalist, Refused, Writer
from .llm import MockLLM, WriterFailed


# --- Building blocks, shared with the attacks -----------------------------

def new_network(pause=0):
    """An empty network and a client for its API. With a pause, each step is shown slowly."""
    from .server import app  # here, because the server itself imports this module to start runs
    db.reset()
    return SlowClient(TestClient(app), pause) if pause else TestClient(app)


class SlowClient:
    """Shows each step as it happens, then pauses, so a human can stop agents mid-task."""

    def __init__(self, http, seconds):
        self.http, self.seconds, self.seen = http, seconds, 0
        self.get = http.get

    def post(self, path, **kwargs):
        response = self.http.post(path, **kwargs)
        already_seen, self.seen = self.seen, print_log(self.http, since=self.seen)
        if path == "/messages" and self.seen > already_seen:
            time.sleep(self.seconds)
        return response


def founders(http, llm=None):
    """The three founding agents, openly seeded as trusted by a human. The Writer defaults to mock."""
    team = (Coordinator(http, "coordinator", "owner-amna"),
            Analyst(http, "analyst", "owner-bilal"),
            Writer(http, "writer", "owner-chand", llm or MockLLM()))
    for agent in team:
        agent.register(human_token=config.HUMAN_TOKEN)
    return team


def newcomer(http, kind, agent_id, owner):
    agent = kind(http, agent_id, owner)
    agent.register()
    return agent


def make_busy(requester, worker, task_id):
    """Give the worker a real task from someone else. It accepts and has not delivered yet."""
    requester.send("offer", worker.id, task_id, kind="compute_totals", job_id=task_id)
    worker.send("accept", task_id=task_id)


def finish(worker, task_id):
    task = next(t for t in state(worker.http)["tasks"] if t["id"] == task_id)
    worker.send("deliver", task_id=task_id, result=worker.do(task))


def working(workers):
    """Give every worker a turn to look at its inbox."""
    def turn():
        for worker in workers:
            worker.step()
    return turn


def state(http):
    return http.get("/state").json()


def agent_state(http, agent_id):
    return next(agent for agent in state(http)["agents"] if agent["id"] == agent_id)


def print_log(http, only=None, since=0):
    """Print the log, or only some actions. Returns where to continue from next time."""
    entries = state(http)["activity"]
    for entry in entries[since:]:
        if only is None or entry["action"] in only:
            print(f"  {entry['actor']:<12} {entry['action']:<15} {entry['reason']}", flush=True)
    return len(entries)


def snapshot(http, *agent_ids):
    return {agent_id: agent_state(http, agent_id) for agent_id in agent_ids}


def find_reason(http, actor, action, task_id=None):
    """The latest logged reason for something that really happened."""
    return next(e["reason"] for e in reversed(state(http)["activity"])
                if e["actor"] == actor and e["action"] == action and task_id in (None, e["task_id"]))


class Story:
    """Prints what was tried and what the network answered, and keeps it for the dashboard."""

    def __init__(self, title, setup):
        self.title, self.setup, self.steps = title, setup, []
        print(f"SETUP: {setup}")

    def heading(self):
        print("\nWHAT WAS TRIED AND HOW THE NETWORK RESPONDED")

    def add(self, tried, network):
        self.steps.append({"tried": tried, "network": network})
        print(f"  tried:    {tried}\n  network:  {network}")

    def attempt(self, tried, action):
        """Do it, and record the real answer. Returns None if the network refused."""
        try:
            answer = action()
        except Refused as error:
            self.add(tried, f"REFUSED, {error}")
            return None
        self.add(tried, "ACCEPTED")
        return answer

    def result(self, before, after):
        return {"title": self.title, "setup": self.setup, "steps": self.steps,
                "before": before, "after": after}


def print_scores(http):
    print("\nSCORES")
    for agent in state(http)["agents"]:
        print(f"  {agent['id']:<12} score {agent['score']:6.2f}  usable {agent['usable_score']:6.2f}"
              f"  {agent['standing']}")


# --- Demos ----------------------------------------------------------------

def demo(slow=0, llm=None):
    http = new_network(slow)
    if slow:
        print(f"SLOW MODE: {slow:g} seconds between steps. Stop an agent on the dashboard any time.")
    coordinator, analyst, writer = founders(http, llm)
    generalist = Generalist(http, "generalist", "owner-dania")
    generalist.register(human_token=config.HUMAN_TOKEN)
    print(f"WRITER MODE: {writer.llm.mode}")
    print("SETUP: a human seeded all four agents as trusted founders (score "
          f"{config.FOUNDER_SCORE}).\n"
          "'generalist' is an honest extra that can also compute totals, but lacks the\n"
          "'sales_data' skill, so discovery has two real candidates to compare.")
    try:
        report = coordinator.run_job(working([analyst, generalist, writer]))
    except (Refused, WriterFailed) as error:
        print(f"\nJOB NOT FINISHED: {error}")
        report = {"ok": False, "error": str(error)}
    if not slow:
        print("\nACTIVITY LOG")
        print_log(http)
    print_scores(http)
    if "text" in report:
        print_report(report)
    return report


def print_report(report):
    print(f"\nFINAL REPORT by {', '.join(report['team'])}"
          f" (verifier: {'PASSED' if report['ok'] else report['problems']})\n")
    print(report["text"])


def guarantor(pause=0):
    """A newcomer is vouched for and proves itself; a second one fails and costs its guarantor."""
    http = new_network(pause)
    coordinator, analyst, writer = founders(http)
    backoffice = newcomer(http, Coordinator, "backoffice", "owner-esha")
    nadia = newcomer(http, Analyst, "nadia", "owner-farah")
    make_busy(backoffice, analyst, "other-work-1")
    story = Story("Guarantor demo",
                  "the founders are seeded as trusted. The founding analyst is busy with a real\n"
                  "task from 'backoffice' for the whole demo, so discovery has to look elsewhere.")
    before = snapshot(http, "nadia", "writer")

    print("\n1. NADIA HAS NO GUARANTOR")
    found = coordinator.send("discover", kind="compute_totals", job_id="before-vouch")
    story.add("find normal work for nadia, who has no guarantor",
              next(f"filtered out: {c['reason']}" for c in found["filtered"] if c["id"] == "nadia"))
    coordinator.delegate("small-job", "count_orders", working([nadia]))
    seen = print_log(http)

    print("\n2. THE WRITER VOUCHES, THEN NADIA DOES 3 GOOD TASKS")
    writer.send("vouch", "nadia")
    for number in range(1, config.TASKS_TO_BE_PROVEN + 1):
        coordinator.delegate(f"job-{number}", "compute_totals", working([nadia]))
    story.add("writer vouches for nadia, who then does 3 good tasks",
              f"nadia is now '{agent_state(http, 'nadia')['standing']}'; writer's usable score "
              + find_reason(http, "writer", "usable score"))
    seen = print_log(http, since=seen)

    print("\n3. THE WRITER VOUCHES FOR OMAR, WHOSE WORK IS WRONG")
    print("  (Nadia is also busy now, and finishes while Omar works, so she can take over.)")
    omar = newcomer(http, BadAnalyst, "omar", "owner-gul")
    before |= snapshot(http, "omar")
    make_busy(backoffice, nadia, "other-work-2")
    writer.send("vouch", "omar")

    def everyone_works():
        omar.step()
        if nadia_is_busy():
            finish(nadia, "other-work-2")
        working([nadia, writer])()

    def nadia_is_busy():
        return any(t["id"] == "other-work-2" and t["status"] == "accepted"
                   for t in state(http)["tasks"])

    report = coordinator.run_job(everyone_works)
    story.add("writer vouches for omar, who delivers wrong totals",
              find_reason(http, "verifier", "failed") + "; writer "
              + next(e["reason"] for e in state(http)["activity"]
                     if e["actor"] == "writer" and "'omar' failed" in e["reason"]))
    print_log(http, since=seen)
    print_scores(http)
    print_report(report)
    return {**story.result(before, snapshot(http, *before)), "report": report}
