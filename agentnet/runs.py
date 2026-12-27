"""Runs started from the dashboard: the terminal commands' own functions, in the background."""
import threading

from . import attacks, config, db, llm, scenarios
from .agents import Refused
from .identity import Rejected

# The only things the browser can start. Only the normal demo may use the real LLM.
COMMANDS = {
    "demo": lambda pause: scenarios.demo(pause, llm.get_llm()),
    "guarantor": lambda pause: scenarios.guarantor(pause),
    "impersonation": lambda pause: attacks.impersonation(pause),
    "fake_reviews": lambda pause: attacks.fake_reviews(pause),
    "bad_work": lambda pause: attacks.bad_work(pause),
}
_one_at_a_time = threading.Lock()
_latest = None


def latest():
    """The run in progress, or the last one: name, status, result, error, network."""
    return _latest


def start(name):
    if name not in COMMANDS:
        raise Rejected(f"unknown run, choose one of: {', '.join(COMMANDS)}", 422)
    if not _one_at_a_time.acquire(blocking=False):
        raise Rejected(f"'{_latest['name']}' is still running, wait until it ends", 409)
    try:
        _save(name, "running")
    except Exception:
        _one_at_a_time.release()
        raise
    threading.Thread(target=_work, args=(name,), daemon=True).start()


def _save(name, status, result=None, error=None):
    global _latest
    with db.transaction() as conn:
        first = conn.execute("SELECT at FROM activity ORDER BY id LIMIT 1").fetchone()
    # When this network began. If it no longer matches, a terminal command has replaced it.
    network = first["at"] if first else None
    _latest = {"name": name, "status": status, "result": result, "error": error,
               "network": network}


def _work(name):
    try:
        result = COMMANDS[name](config.RUN_PAUSES[name])
        if result.get("error"):
            _save(name, "not finished", error=result["error"])
        else:
            _save(name, "finished", result)
    except (Refused, llm.WriterFailed) as error:
        _save(name, "not finished", error=str(error))
    except Exception as error:
        _save(name, "not finished", error=f"unexpected {type(error).__name__}")
        raise  # the full details appear in the server's terminal
    finally:
        _one_at_a_time.release()
