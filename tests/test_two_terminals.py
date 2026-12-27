"""The real thing: the dashboard server in one process, the slow demo in another."""
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request

import pytest

from agentnet import config

TOKEN = "test-human-token"


@pytest.fixture
def terminals(tmp_path):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    env = {**os.environ, "AGENTNET_DB": str(tmp_path / "shared.db"), "HUMAN_TOKEN": TOKEN,
           "LLM_MODE": "mock"}
    running = []

    def start(*args):
        process = subprocess.Popen([sys.executable, "run.py", *args], cwd=config.ROOT, env=env,
                                   stdout=subprocess.PIPE, text=True, encoding="utf-8")
        running.append(process)
        return process

    start("serve", "--port", str(port))
    yield start, f"http://127.0.0.1:{port}"
    for process in running:
        process.kill()
        process.communicate()


def call(url, body=None):
    request = urllib.request.Request(url, headers={"Content-Type": "application/json",
                                                   "X-Human-Token": TOKEN})
    data = json.dumps(body).encode() if body is not None else None
    with urllib.request.urlopen(request, data, timeout=5) as response:
        return json.load(response)


def wait_for(check, seconds=30):
    deadline = time.time() + seconds
    while time.time() < deadline:
        try:
            if check():
                return
        except OSError:
            pass  # the server is still starting
        time.sleep(0.1)
    pytest.fail("timed out")


@pytest.mark.parametrize("target", ["analyst", None])
def test_stop_on_the_dashboard_halts_the_running_demo(terminals, target):
    start, url = terminals
    wait_for(lambda: call(f"{url}/state"))
    demo = start("demo", "--slow", "1")
    wait_for(lambda: any(t["status"] == "accepted" for t in call(f"{url}/state")["tasks"]))
    assert call(f"{url}/human/stop", {"agent_id": target}) == {"halted_tasks": 1}
    output, _ = demo.communicate(timeout=30)

    assert demo.returncode == 1 and "FINAL REPORT" not in output
    assert "JOB NOT FINISHED" in output and "stopped by a human" in output
    after = call(f"{url}/state")
    assert [t["status"] for t in after["tasks"]] == ["halted"]
    assert {a["score"] for a in after["agents"]} == {config.FOUNDER_SCORE}
