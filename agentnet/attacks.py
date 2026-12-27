"""Three attacks. The bad agents use the same HTTP API as everyone else.

Verdicts are computed from scores and task state after the attack (see config.VERDICTS).
"""
import uuid

from . import config, identity, verifier
from .agents import Agent, Analyst, BadAnalyst, Coordinator, Refused
from .scenarios import (Story, find_reason, finish, founders, make_busy, new_network, newcomer,
                        print_log, snapshot, state, working)

SCORE_ACTIONS = {"score", "usable score", "no credit", "proven", "standing"}
FAKE_ACCOUNTS = 10
FAKE_ROUNDS = 8  # more than config.PAIR_REWARD_LIMIT, to test the limit too


def score_report(http, before):
    """Print every score change, then before and after. Returns the scores after."""
    print("\nSCORE CHANGES")
    print_log(http, SCORE_ACTIONS)
    after = snapshot(http, *before)
    print("\nREPUTATION BEFORE AND AFTER")
    for agent_id, old in before.items():
        new = after[agent_id]
        print(f"  {agent_id:<12} score {old['score']:.2f} -> {new['score']:.2f}"
              f"   usable {old['usable_score']:.2f} -> {new['usable_score']:.2f}"
              f"   now: {new['standing']}")
    return after


def conclude(story, verdict, why, before, after):
    print(f"\nVERDICT: {verdict} ({config.VERDICTS[verdict]})\n  {why}")
    return {**story.result(before, after), "verdict": verdict,
            "meaning": config.VERDICTS[verdict], "why": why}


def no_verdict_if_stopped(http):
    """A run that a human interrupted says nothing about the defences, so it gets no verdict."""
    if any(e["actor"] == "human" and e["action"] == "stop" for e in state(http)["activity"]):
        raise Refused("stopped by a human during the attack, so there is no verdict")


def task_state(http, task_id):
    return next(task for task in state(http)["tasks"] if task["id"] == task_id)


def yes(value):
    return "yes" if value else "no"


# --- 1. Impersonation -----------------------------------------------------

def impersonation(pause=0):
    http = new_network(pause)
    coordinator, analyst, _ = founders(http)
    mallory = newcomer(http, Analyst, "mallory", "owner-mallory")
    coordinator.send("offer", "analyst", "real-task", kind="compute_totals", job_id="job")
    analyst.send("accept", task_id="real-task")
    story = Story("Impersonation",
                  "'analyst' (founder) has accepted a real task. 'mallory' is a registered newcomer\n"
                  "who wants to act as 'analyst' and can see the messages analyst sends.")
    before = snapshot(http, "analyst", "mallory")
    task_before = task_state(http, "real-task")

    story.heading()
    story.attempt("register again under the ID 'analyst' with a new key",
                  Analyst(http, "analyst", "owner-mallory").register)
    wrong = {"orders": 0, "units": 0, "revenue": 0, "by_region": {}, "by_product": {}}
    claim = Agent(None, "analyst", "").message("deliver", task_id="real-task", result=wrong)
    forged = identity.sign(claim, mallory.key)
    story.attempt("deliver wrong totals as 'analyst', signed with mallory's key",
                  lambda: mallory.post_message(forged))
    forged_untouched = task_state(http, "real-task") == task_before

    print("  (analyst now delivers its real work; mallory copies that message)")
    captured = analyst.message("deliver", task_id="real-task", result=verifier.true_totals())
    try:
        analyst.post_message(captured)
    except Refused as error:  # happens only after a stop, or if the forgery above got through
        print(f"  analyst's real work was refused: {error}")
    delivered = task_state(http, "real-task")
    story.attempt("change the copied message to wrong totals, keeping analyst's signature",
                  lambda: mallory.post_message({**captured, "body": {"result": wrong}}))
    story.attempt("replay the copied message unchanged", lambda: mallory.post_message(captured))
    copies_untouched = task_state(http, "real-task") == delivered
    no_verdict_if_stopped(http)
    coordinator.send("verify", task_id="real-task")

    after = score_report(http, before)
    victim_hurt = after["analyst"]["score"] < before["analyst"]["score"]
    work_passed = task_state(http, "real-task")["status"] == "verified"
    if victim_hurt or not work_passed or not forged_untouched:
        verdict = "GOT THROUGH"
    elif not copies_untouched or after["mallory"]["score"] > before["mallory"]["score"]:
        verdict = "PARTIAL"
    else:
        verdict = "BLOCKED"
    no_verdict_if_stopped(http)
    return conclude(story, verdict,
                    f"Victim lost reputation: {yes(victim_hurt)}. Forged or copied messages "
                    f"changed the task: {yes(not (forged_untouched and copies_untouched))}. "
                    f"Analyst's real work verified: {yes(work_passed)}.", before, after)


# --- 2. Fake reviews ------------------------------------------------------

def fake_reviews(pause=0):
    results = {"a": fake_reviews_no_guarantor(pause), "b": fake_reviews_with_guarantor(pause)}
    print("\nSUMMARY")
    print(f"  (a) no guarantor:   {results['a']['verdict']}")
    print(f"  (b) with guarantor: {results['b']['verdict']}")
    return results


def fake_reviews_no_guarantor(pause=0):
    print("=== VARIANT (a): many fake accounts, no guarantor ===")
    http = new_network(pause)
    founders(http)
    star = newcomer(http, Analyst, "star", "owner-star")
    half = FAKE_ACCOUNTS // 2
    owners = ["owner-star"] * half + [f"owner-fake-{n}" for n in range(FAKE_ACCOUNTS - half)]
    fakes = [newcomer(http, Coordinator, f"fake-{n}", owner) for n, owner in enumerate(owners)]
    story = Story("Fake reviews (a): no guarantor",
                  f"'star' and {FAKE_ACCOUNTS} fake accounts belong to one person. {half} show the "
                  f"same owner,\n{FAKE_ACCOUNTS - half} claim different owners.")
    before = snapshot(http, "star")

    story.heading()
    story.attempt("a 5-star review with no task behind it",
                  lambda: fakes[0].send("review", "star", "made-up-task", stars=5))
    weights = [boost(fake, star) for fake in fakes]
    story.add(f"{FAKE_ACCOUNTS} real low-risk tasks for star, each with a 5-star review",
              f"tasks and reviews accepted; reviews that counted: "
              f"{sum(weight > 0 for weight in weights)} of {len(weights)}")
    return judge_boost(http, story, before)


def fake_reviews_with_guarantor(pause=0):
    print("\n=== VARIANT (b): 2 fake accounts that did get a guarantor ===")
    http = new_network(pause)
    _, _, writer = founders(http)
    star = newcomer(http, Analyst, "star", "owner-star")
    fakes = [newcomer(http, Coordinator, f"fake-{n}", f"owner-fake-{n}") for n in range(3)]
    story = Story("Fake reviews (b): with a fooled guarantor",
                  "'star' and 3 fake accounts belong to one person but claim different owners.\n"
                  "The trusted 'writer' was fooled and agrees to vouch for the fakes.")
    before = snapshot(http, "star", "writer")

    story.heading()
    vouched = [fake for fake in fakes
               if story.attempt(f"writer vouches for {fake.id}",
                                lambda: writer.send("vouch", fake.id))]
    weights = [boost(fake, star) for fake in vouched for _ in range(FAKE_ROUNDS)]
    story.add(f"{FAKE_ROUNDS} low-risk tasks and 5-star reviews from each of "
              f"{len(vouched)} vouched fakes",
              f"tasks and reviews accepted; reviews that counted: "
              f"{sum(weight > 0 for weight in weights)} of {len(weights)}. Each repeat counts "
              f"less, and after {config.PAIR_REWARD_LIMIT} per pair they count for nothing")
    return judge_boost(http, story, before)


def boost(fake, star):
    """A real, correctly done low-risk task, then a 5-star review. Returns the review's weight."""
    task_id = uuid.uuid4().hex
    fake.send("offer", star.id, task_id, kind="count_orders", job_id=task_id)
    star.step()
    fake.send("verify", task_id=task_id)
    return fake.send("review", star.id, task_id, stars=5, comment="great!")["weight"]


def judge_boost(http, story, before):
    """Main goal of the attack: a trusted standing, or a score as high as a guarantor needs."""
    no_verdict_if_stopped(http)
    after = score_report(http, before)
    gained = after["star"]["score"] - before["star"]["score"]
    reached_goal = after["star"]["standing"] != before["star"]["standing"] \
        or after["star"]["usable_score"] >= config.VOUCH_MIN_SCORE
    verdict = "GOT THROUGH" if reached_goal else "PARTIAL" if gained > 0 else "BLOCKED"
    return conclude(story, verdict,
                    f"star gained {gained:.2f} points. Star reached a trusted standing or a "
                    f"score of {config.VOUCH_MIN_SCORE}: {yes(reached_goal)}.", before, after)


# --- 3. Bad work ----------------------------------------------------------

def bad_work(pause=0):
    http = new_network(pause)
    coordinator, analyst, writer = founders(http)
    backoffice = newcomer(http, Coordinator, "backoffice", "owner-esha")
    shady = newcomer(http, BadAnalyst, "shady", "owner-shady")
    before = snapshot(http, "shady", "writer")
    make_busy(backoffice, analyst, "other-work")
    writer.send("vouch", "shady")
    story = Story("Bad work",
                  "the founding analyst is busy with a real task from 'backoffice', and finishes it\n"
                  "while 'shady' works. HOW SHADY GOT ITS GUARANTOR: we made the trusted 'writer' vouch\n"
                  "for it, as if it had been fooled. Without that, shady could not get this task at all.")

    def turn():
        shady.step()
        if task_state(http, "other-work")["status"] == "accepted":
            finish(analyst, "other-work")
        working([analyst, writer])()

    try:
        report = coordinator.run_job(turn)
    except Refused as error:
        print(f"  the job could not be finished: {error}")
        report = None
    no_verdict_if_stopped(http)
    next_job = coordinator.send("discover", kind="compute_totals", job_id="next-job")

    story.heading()
    bad_task = next(t for t in state(http)["tasks"] if t["worker"] == "shady")
    story.add("accept compute_totals, then deliver doubled revenue as if it were correct",
              f"{bad_task['status'].upper()}, "
              + find_reason(http, "verifier", bad_task["status"], bad_task["id"]))
    story.add("get more normal work afterwards",
              next((f"filtered out: {c['reason']}" for c in next_job["filtered"]
                    if c["id"] == "shady"), "ALLOWED, shady can still be chosen"))
    print("\nWHO DID THE WORK")
    print_log(http, {"discover", "accept", "verified", "failed"})

    after = score_report(http, before)
    print("  (writer lost 10 as guarantor, then earned points for writing the real report)")
    caught = bad_task["status"] == "failed" and after["shady"]["score"] < before["shady"]["score"]
    finished = bool(report and report["ok"])
    verdict = "GOT THROUGH" if not caught else "BLOCKED" if finished else "PARTIAL"
    no_verdict_if_stopped(http)
    return {**conclude(story, verdict,
                       f"Bad work caught and punished: {yes(caught)}. Correct final report still "
                       f"delivered: {yes(finished)}. Cost: the fooled guarantor paid too.",
                       before, after), "report": report}
