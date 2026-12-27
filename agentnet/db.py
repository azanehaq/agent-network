"""SQLite storage and the activity log."""
import json
import sqlite3
import time
from contextlib import contextmanager

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS agents (
    id TEXT PRIMARY KEY, owner TEXT, engine TEXT, skills TEXT, permissions TEXT,
    public_key TEXT UNIQUE, score REAL, founder INTEGER, status TEXT DEFAULT 'active',
    good_tasks INTEGER DEFAULT 0, penalised INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY, job_id TEXT, kind TEXT, requester TEXT, worker TEXT,
    status TEXT, inputs TEXT, result TEXT, note TEXT, rewarded INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS messages (
    id TEXT PRIMARY KEY, sender TEXT, type TEXT, task_id TEXT, at REAL);
CREATE TABLE IF NOT EXISTS reviews (
    task_id TEXT, reviewer TEXT, subject TEXT, stars INTEGER, comment TEXT,
    weight REAL,     PRIMARY KEY (task_id, reviewer));
CREATE TABLE IF NOT EXISTS vouches (
    id INTEGER PRIMARY KEY, guarantor TEXT, newcomer TEXT, status TEXT,
    good_tasks INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS activity (
    id INTEGER PRIMARY KEY, at REAL, actor TEXT, action TEXT, task_id TEXT, reason TEXT);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
"""
SCHEMA_VERSION = 5  # raise this when SCHEMA changes: an older demo database is then cleared
TABLES = ["agents", "tasks", "messages", "reviews", "vouches", "activity", "settings"]


@contextmanager
def transaction():
    """One connection, one writer at a time: commit on success, undo on any error."""
    conn = sqlite3.connect(config.DB_PATH, isolation_level=None, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


def init():
    """Keep the last demo's data, unless it was written by an older version of the code."""
    with transaction() as conn:
        current = conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        if current:
            return
    reset()


def create_tables(conn):
    for statement in SCHEMA.split(";"):
        conn.execute(statement)
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")


def reset():
    """Start a demo from an empty network."""
    with transaction() as conn:
        for table in TABLES:
            conn.execute(f"DROP TABLE IF EXISTS {table}")
        create_tables(conn)


def log(conn, actor, action, reason, task_id=None):
    conn.execute(
        "INSERT INTO activity (at, actor, action, task_id, reason) VALUES (?,?,?,?,?)",
        (time.time(), actor, action, task_id, reason))


def get_agent(conn, agent_id):
    row = conn.execute("SELECT * FROM agents WHERE id=?", (agent_id,)).fetchone()
    return _agent(row) if row else None


def all_agents(conn):
    return [_agent(row) for row in conn.execute("SELECT * FROM agents ORDER BY rowid")]


def _agent(row):
    agent = dict(row)
    agent["skills"] = json.loads(agent["skills"])
    agent["permissions"] = json.loads(agent["permissions"])
    return agent


def get_task(conn, task_id):
    row = conn.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
    return _task(row) if row else None


def all_tasks(conn):
    return [_task(row) for row in conn.execute("SELECT * FROM tasks ORDER BY rowid")]


def _task(row):
    task = dict(row)
    task["inputs"] = json.loads(task["inputs"])
    task["result"] = json.loads(task["result"]) if task["result"] else None
    return task


def globally_stopped(conn):
    return conn.execute("SELECT 1 FROM settings WHERE key='global_stop'").fetchone() is not None
