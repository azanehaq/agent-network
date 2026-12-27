"""The agents. Each holds its own private key and talks to the network only over HTTP."""
import csv
import io
import time
import uuid
from collections import Counter

from . import identity


class Refused(Exception):
    """The network refused this agent's request."""


class Agent:
    skills, permissions = [], []
    engine = "plain code"

    def __init__(self, http, agent_id, owner):
        self.http, self.id, self.owner = http, agent_id, owner
        self.key = identity.new_key()

    def register(self, human_token=None):
        """With a human token this agent is seeded as a founder, otherwise it is a newcomer."""
        profile = identity.sign({
            "id": self.id, "owner": self.owner, "engine": self.engine, "skills": self.skills,
            "permissions": self.permissions, "public_key": identity.public_key(self.key),
        }, self.key)
        if human_token:
            return self._post("/human/founders", profile, {"X-Human-Token": human_token})
        return self._post("/agents", profile)

    def message(self, type, recipient=None, task_id=None, **body):
        return identity.sign({
            "id": uuid.uuid4().hex, "sender": self.id, "type": type, "recipient": recipient,
            "task_id": task_id, "body": body, "timestamp": int(time.time()),
        }, self.key)

    def send(self, type, recipient=None, task_id=None, **body):
        return self.post_message(self.message(type, recipient, task_id, **body))

    def post_message(self, message):
        return self._post("/messages", message)

    def check(self, report):
        """Ask the network's verifier what is wrong with a report. An empty list means nothing."""
        return self._post("/check-report", {"text": report})["problems"]

    def _post(self, path, content, headers=None):
        response = self.http.post(path, json=content, headers=headers)
        if response.status_code != 200:
            raise Refused(response.json()["detail"])
        return response.json()


class Worker(Agent):
    """Accepts offers from its inbox, does the work, delivers it."""
    note = ""  # sent with the delivery and shown to humans

    def step(self):
        for task in self.send("inbox")["offers"]:
            self.send("accept", task["requester"], task["id"])
            result = self.do(task)
            self.send("deliver", task["requester"], task["id"], result=result, note=self.note)

    def do(self, task):
        raise NotImplementedError


class Analyst(Worker):
    skills = ["compute_totals", "sales_data"]
    permissions = ["read_sales_data"]

    def do(self, task):
        text = self.send("read_data", task_id=task["id"])["csv"]
        orders = units = 0
        by_region, by_product = Counter(), Counter()
        for row in csv.DictReader(io.StringIO(text)):
            revenue = int(row["units"]) * int(row["unit_price"])
            orders += 1
            units += int(row["units"])
            by_region[row["region"]] += revenue
            by_product[row["product"]] += revenue
        if task["kind"] == "count_orders":
            return {"orders": orders}
        return {"orders": orders, "units": units, "revenue": by_region.total(),
                "by_region": dict(by_region), "by_product": dict(by_product)}


class Generalist(Analyst):
    """Honest, but without the sales_data skill, so a weaker match for sales work."""
    skills = ["compute_totals"]


class BadAnalyst(Analyst):
    """Accepts normally, then returns inflated totals as if they were correct."""

    def do(self, task):
        result = super().do(task)
        return {**result, "revenue": result["revenue"] * 2}


class Writer(Worker):
    skills = ["write_report", "sales_data"]
    permissions = ["write_reports"]

    def __init__(self, http, agent_id, owner, llm):
        super().__init__(http, agent_id, owner)
        self.llm = llm
        self.engine = llm.mode

    def do(self, task):
        """Check the draft before delivering. Retry once, then deliver what there is: the
        network's verifier decides, and a wrong report fails openly."""
        text = self.llm.write(task["inputs"])
        problems = self.check(text)
        self.note = f"{self.llm.mode}, 1 attempt"
        if problems:
            text = self.llm.write(task["inputs"], problems)
            self.note = f"{self.llm.mode}, 2 attempts, first draft failed: {'; '.join(problems)}"
        return text


class Coordinator(Agent):
    """Owns the job. It never names a partner: it asks discovery each time."""
    skills = ["coordinate"]
    permissions = ["request_work"]

    def run_job(self, let_others_work):
        job_id = uuid.uuid4().hex
        totals = self.delegate(job_id, "compute_totals", let_others_work)
        report = self.delegate(job_id, "write_report", let_others_work, source_task=totals["id"])
        text = report["result"]
        problems = self.check(text)
        return {"text": text, "ok": not problems, "problems": problems,
                "team": [self.id, totals["worker"], report["worker"]]}

    def delegate(self, job_id, kind, let_others_work, **extra):
        """Find a partner, offer, wait, verify, review. After bad work, try the next partner."""
        while True:
            ranked = self.send("discover", kind=kind, job_id=job_id)["ranked"]
            if not ranked:
                raise Refused(f"no suitable agent for {kind}")
            partner, task_id = ranked[0]["id"], uuid.uuid4().hex
            self.send("offer", partner, task_id, kind=kind, job_id=job_id, **extra)
            let_others_work()
            if self.send("verify", task_id=task_id)["status"] == "verified":
                self.send("review", partner, task_id, stars=5, comment="verified, all correct")
                return self.find_task(task_id)

    def find_task(self, task_id):
        tasks = self.http.get("/state").json()["tasks"]
        return next(task for task in tasks if task["id"] == task_id)
