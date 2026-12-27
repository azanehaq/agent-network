"""Every number and rule setting in one place."""
import os
import secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = Path(os.environ.get("AGENTNET_DB", ROOT / "data" / "network.db"))
SALES_CSV = ROOT / "data" / "sales.csv"

# Only a human holds this. Agents cannot stop or resume anyone without it.
HUMAN_TOKEN = os.environ.get("HUMAN_TOKEN") or secrets.token_urlsafe(16)

# --- Reputation (0-100) ---
FOUNDER_SCORE = 80
NEWCOMER_SCORE = 30

# --- Messages ---
MESSAGE_MAX_AGE_SECONDS = 300

# --- Discovery ---
SKILL_WEIGHT = 0.55
SCORE_WEIGHT = 0.45
CAPACITY = 1  # accepted tasks an agent can hold at once

# --- Kinds of work. The network sets the risk, so an agent cannot relabel a task. ---
TASKS = {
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
