"""The HTTP API. Agents and the dashboard can only reach the network through here."""
import secrets

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from . import config, db, identity, llm, messages, runs, trust, verifier

app = FastAPI(title="Social Network for AI Agents")


class Profile(BaseModel):
    id: str
    owner: str = Field(min_length=1, max_length=60)
    engine: str = Field(max_length=60)  # what it runs on: plain code, or which LLM
    skills: list[str] = Field(max_length=20)
    permissions: list[str]
    public_key: str
    signature: str


class Message(BaseModel):
    id: str = Field(min_length=16, max_length=64)
    sender: str
    type: str = Field(max_length=30)
    recipient: str | None = None
    task_id: str | None = Field(default=None, max_length=64)
    body: dict = {}
    timestamp: int
    signature: str


class Report(BaseModel):
    text: str


class Run(BaseModel):
    name: str


class Target(BaseModel):
    agent_id: str | None = None  # None means the whole network


@app.exception_handler(identity.Rejected)
def refused(request: Request, error: identity.Rejected):
    return JSONResponse({"detail": error.reason}, status_code=error.status)


def human_only(x_human_token: str = Header(default="")):
    if not secrets.compare_digest(x_human_token.encode(), config.HUMAN_TOKEN.encode()):
        raise HTTPException(401, "a human token is required")


# --- For agents -----------------------------------------------------------

def add_agent(profile, founder):
    try:
        with db.transaction() as conn:
            if db.globally_stopped(conn):
                raise identity.Rejected("the whole network is stopped by a human", 423)
            identity.register(conn, profile.model_dump(), founder)
    except identity.Rejected as error:
        with db.transaction() as conn:
            db.log(conn, "unverified", "refused register",
                   f"{error.reason} (asked for ID '{profile.id[:31]}')")
        raise
    return {"id": profile.id}


@app.post("/agents")
def register(profile: Profile):
    return add_agent(profile, founder=False)


@app.post("/messages")
def send_message(message: Message):
    return messages.process(message.model_dump())


@app.post("/check-report")
def check_report(report: Report):
    problems = verifier.check_report(report.text)
    return {"ok": not problems, "problems": problems}


# --- For humans -----------------------------------------------------------

@app.get("/")
def dashboard():
    return FileResponse(config.DASHBOARD)


@app.post("/human/founders", dependencies=[Depends(human_only)])
def register_founder(profile: Profile):
    return add_agent(profile, founder=True)


@app.post("/human/run", dependencies=[Depends(human_only)])
def run(request: Run):
    """Start a demo or attack in the background. Each run begins by clearing the network."""
    with db.transaction() as conn:
        if db.globally_stopped(conn):
            raise identity.Rejected("the network is stopped, resume it before starting a run", 409)
    runs.start(request.name)
    return {"started": request.name}


@app.post("/human/stop", dependencies=[Depends(human_only)])
def stop(target: Target):
    """Stopping also halts unfinished tasks, so a half-done task cannot be completed later."""
    with db.transaction() as conn:
        if target.agent_id is None:
            conn.execute("INSERT OR REPLACE INTO settings VALUES ('global_stop', '1')")
        else:
            set_agent_status(conn, target.agent_id, "stopped")
        halted = conn.execute(
            "UPDATE tasks SET status='halted' WHERE status IN ('offered','accepted','delivered')"
            " AND (? IS NULL OR worker=? OR requester=?)", (target.agent_id,) * 3).rowcount
        db.log(conn, "human", "stop",
               f"stopped {target.agent_id or 'the whole network'}; {halted} unfinished tasks halted")
    return {"halted_tasks": halted}


@app.post("/human/resume", dependencies=[Depends(human_only)])
def resume(target: Target):
    with db.transaction() as conn:
        if target.agent_id is None:
            conn.execute("DELETE FROM settings WHERE key='global_stop'")
        else:
            set_agent_status(conn, target.agent_id, "active")
        db.log(conn, "human", "resume", f"resumed {target.agent_id or 'the whole network'}")
    return {"ok": True}


def set_agent_status(conn, agent_id, status):
    if not conn.execute("UPDATE agents SET status=? WHERE id=?", (status, agent_id)).rowcount:
        raise HTTPException(404, "no such agent")


@app.get("/state")
def state():
    """Everything the dashboard shows. Public information only."""
    with db.transaction() as conn:
        return {
            "run": runs.latest(),
            "configured_mode": llm.configured_mode(),
            "tasks_to_be_proven": config.TASKS_TO_BE_PROVEN,
            "global_stop": db.globally_stopped(conn),
            "agents": [{**agent, "usable_score": trust.usable(conn, agent),
                        "standing": trust.standing(conn, agent)} for agent in db.all_agents(conn)],
            "vouches": [dict(row) for row in conn.execute("SELECT * FROM vouches")],
            "tasks": db.all_tasks(conn),
            "reviews": [dict(row) for row in conn.execute("SELECT * FROM reviews")],
            "activity": [dict(row) for row in conn.execute("SELECT * FROM activity ORDER BY id")],
        }
