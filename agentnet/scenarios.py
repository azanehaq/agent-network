"""The demos. Each starts from an empty network and calls the real API in-process."""
import time

from fastapi.testclient import TestClient

from . import config, db
from .agents import Analyst, Coordinator, Refused, Writer
from .llm import get_writer
from .server import app


def new_network():
    db.reset()
    return TestClient(app)


def founders(http):
    """The three founding agents, openly seeded as trusted by a human."""
    team = (Coordinator(http, "coordinator", "owner-amna"),
            Analyst(http, "analyst", "owner-bilal"),
            Writer(http, "writer", "owner-chand", get_writer()))
    for agent in team:
        agent.register(human_token=config.HUMAN_TOKEN)
    return team


def working(workers, delay=0):
    """Give every worker a turn. The delay leaves time to press Stop on the dashboard."""
    def turn():
        time.sleep(delay)
        for worker in workers:
            worker.step()
        time.sleep(delay)
    return turn


def print_log(http):
    print("\nACTIVITY LOG")
    for entry in http.get("/state").json()["activity"]:
        print(f"  {entry['actor']:<12} {entry['action']:<14} {entry['reason']}")


def print_scores(http):
    print("\nSCORES")
    for agent in http.get("/state").json()["agents"]:
        print(f"  {agent['id']:<12} {agent['score']:.1f}  ({agent['owner']})")


def demo(delay=0):
    http = new_network()
    coordinator, analyst, writer = founders(http)
    print(f"Writer LLM mode: {writer.llm.mode}")
    print("Founders are seeded as trusted by a human.")
    try:
        report = coordinator.run_job(working([analyst, writer], delay))
    except Refused as error:
        print(f"\nJOB STOPPED: {error}")
        report = None
    print_log(http)
    print_scores(http)
    if report:
        print(f"\nFINAL REPORT by {', '.join(report['team'])}"
              f" (verifier: {'PASSED' if report['ok'] else report['problems']})\n")
        print(report["text"])
    return report
