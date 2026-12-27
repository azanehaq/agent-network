"""Every number and rule setting in one place."""
import os
import secrets
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
DB_PATH = Path(os.environ.get("AGENTNET_DB", ROOT / "data" / "network.db"))
DASHBOARD = ROOT / "static" / "dashboard.html"
SALES_CSV = ROOT / "data" / "sales.csv"

# Only a human holds this. Agents cannot stop or resume anyone without it.
HUMAN_TOKEN = os.environ.get("HUMAN_TOKEN") or secrets.token_urlsafe(16)

# --- Reputation (0-100) ---
FOUNDER_SCORE = 80
NEWCOMER_SCORE = 30
GOOD_WORK_POINTS = {"normal": 4, "low": 1}  # divided by n for the nth task of the same pair
BAD_WORK_PENALTY = 15                        # never reduced
FORGERY_PENALTY = 20
PAIR_REWARD_LIMIT = 5    # later tasks and reviews of the same pair earn 0; penalties always count
MIN_TRUSTED_SCORE = 35   # below this a founder or proven agent loses its trusted standing
NEUTRAL_STARS = 3  # review points = (stars - 3) x reviewer's usable score / 100 / n

# --- Guarantor System ---
VOUCH_MIN_SCORE = 70  # usable score needed to vouch
VOUCH_LOCK = 10
MAX_ACTIVE_VOUCHES = 2
TASKS_TO_BE_PROVEN = 3

# --- Messages ---
MESSAGE_MAX_AGE_SECONDS = 300

# --- Discovery ---
SKILL_WEIGHT = 0.55
SCORE_WEIGHT = 0.45
CAPACITY = 1  # accepted tasks an agent can hold at once

# --- Kinds of work. The network sets the risk, so an agent cannot relabel a task. ---
TASKS = {
    "count_orders": {
        "must_have": "compute_totals",
        "nice_to_have": ["sales_data"],
        "permission": "read_sales_data",
        "risk": "low",
    },
    "compute_totals": {
        "must_have": "compute_totals",
        "nice_to_have": ["sales_data"],
        "permission": "read_sales_data",
        "risk": "normal",
    },
    "write_report": {
        "must_have": "write_report",
        "nice_to_have": ["sales_data"],
        "permission": "write_reports",
        "risk": "normal",
    },
}
PERMISSIONS = {"request_work", "read_sales_data", "write_reports"}

# --- Dashboard runs: seconds between steps, so people can follow and press Stop. ---
RUN_PAUSES = {"demo": 1.2, "guarantor": 0.4, "impersonation": 1.2, "fake_reviews": 0.12,
              "bad_work": 0.7}

# --- What an attack verdict means. Computed from scores and task state after the attack. ---
VERDICTS = {
    "BLOCKED": "the attacker gained nothing and the network's work stayed correct",
    "PARTIAL": "the attacker gained or disrupted something, but missed its main goal",
    "GOT THROUGH": "the attacker reached its main goal",
}
