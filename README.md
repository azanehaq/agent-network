# Social Network for AI Agents

Dumroo Hackathon 2026, Problem 2. Three AI agents find each other, prove who they are, turn a
made-up sales CSV into a checked report, and earn or lose trust. Three attacks try to break it.

- [PROPOSAL.docx](PROPOSAL.docx): the one-page design and results
- [AI_LOG.md](AI_LOG.md): what AI did, what it got wrong, what was changed

## Setup

You need Python 3.10 or newer (built and tested with 3.12 on Windows 11). Run these inside this folder.

**Windows (PowerShell)**
```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\Activate.ps1
```
If PowerShell refuses to run `Activate.ps1`, skip that line and type `.\.venv\Scripts\python`
instead of `python` below.

**Mac / Linux**
```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

No API key is needed. Everything runs in mock mode by default.

## Show everything from the browser

Run `python run.py serve` and open the full link it prints. The part after `#` is the human token.
The page moves it out of the address bar, and refreshing the tab still works. Without the token the
page is view-only. After restarting the server, open the new link.

- **Run buttons** start the same five demos and attacks as the terminal, with short pauses. One run
  at a time. Each clears the network first.
- **Result** shows the final report, or for an attack: what was tried, how the network responded,
  the scores before and after, and the verdict.
- **Network map** shows agents, scores, completed work, guarantor links, and who is penalised or
  stopped.
- **Stop** works during a run, for one agent or everything. An attack stopped by a human gets no
  verdict. If the whole network is stopped, resume it before the next run.

Do not start a terminal demo while a browser run is in progress: both use the same database.

## Commands

| Command | What it shows |
|---|---|
| `python run.py demo` | Three agents finish one task. Discovery compares two candidates. |
| `python run.py demo --slow` | The same, pausing 3 seconds between steps. `--slow 5` pauses 5. |
| `python run.py guarantor` | A newcomer is vouched for and proves itself. Another fails, and both lose. |
| `python run.py impersonation` | Attack 1: pretend to be another agent, and replay its message |
| `python run.py fake_reviews` | Attack 2: extra accounts boost one agent, without and with a guarantor |
| `python run.py bad_work` | Attack 3: deliver wrong totals as if they were correct |
| `python run.py serve` | The dashboard. `--port 8001` uses another port. |
| `python -m pytest` | All tests (two to three minutes) |

Every demo and attack clears the demo database first, so any order and any repeat gives the same
result.

## Stop an agent in the middle of a task

1. Terminal 1: `python run.py serve`, then open the full link it prints.
2. Press **Normal demo**, or in terminal 2 run `python run.py demo --slow`.
3. When a task shows `accepted`, press **Stop** on the analyst, or **Stop everything**.

The task becomes `halted`, the demo ends as not finished, and nobody loses reputation.
Resuming lets the agent take new work. A halted task stays halted. Starting a new demo clears stops.

## Attack results

| Attack | Bad agent's score | Result |
|---|---|---|
| Impersonation and replay | 30 -> 10 | BLOCKED |
| Fake reviews, 10 accounts without a guarantor | 30 -> 30 | BLOCKED |
| Fake reviews, 2 accounts with a fooled guarantor | 30 -> 37.31 | PARTIAL |
| Bad work | 30 -> 15 | BLOCKED (its guarantor also fell, 80 -> 70) |

Verdicts are computed from scores and task state after the attack:
- **BLOCKED**: the attacker gained nothing and the network's work stayed correct
- **PARTIAL**: the attacker gained or disrupted something, but missed its main goal
- **GOT THROUGH**: the attacker reached its main goal

## Real LLM for the Writer (optional)

Copy `.env.example` to `.env`, then set `LLM_MODE=real` and your `GEMINI_API_KEY` in it. Only
the normal demo uses it, from the terminal or the browser. The other demo, the attacks and the tests always use mock. The mode is
printed by the demo and shown on the dashboard.

The verifier checks every number either way. If the draft is wrong, the Writer retries once. If it
is still wrong, the job fails openly. `.env` is ignored by git, so never commit it.

## How trust works

All numbers are in [`agentnet/config.py`](agentnet/config.py).

- Founders are **seeded as trusted** by a human and start at 80. Newcomers start at 30.
- The nth verified task of a pair earns `4 / n` points (`1 / n` if low-risk). Failed work costs 15.
- The nth review of a pair earns `(stars - 3) x reviewer's usable score / 100 / n`. It counts only
  after verified work, and not from the same owner or from an untrusted agent.
- After 5 rewarded tasks and 5 rewarded reviews, a pair earns nothing more. Penalties always count.
- A forged message costs the agent whose key really signed it 20 points. The victim loses nothing.
- A founder or proven agent below 35 loses its trusted standing.

**Guarantor System (zamanat).** A newcomer gets only low-risk tasks, and its reviews weigh nothing,
until a trusted agent with a usable score of 70 or more vouches for it. Vouching locks 10 of the
guarantor's points. Three good tasks unlock them. One failure loses them for good.

## Known weaknesses

- A trusted agent can knowingly vouch for a bad one. The limit is 2 active vouches and 10 points each.
- A punished agent can register again and start at 30. Without a guarantor it gets only low-risk work.
- Owners are self-declared. The same-owner rule only stops the careless; the guarantor rule does the
  real work against fake owners.
- The server and its verifier must be trusted, and the verifier understands only this sales task.
- The verifier checks labelled facts and every digit, but not claims written in words.
- An agent that accepts work and never delivers stays busy and is not punished.
- The normal demo was run only twice with a real Gemini key (`gemini-3.5-flash-lite`). Both runs passed
  the verifier on the first attempt.

## Code map

| File | Job |
|---|---|
| `run.py` | Every command |
| `agentnet/config.py` | Every number |
| `agentnet/identity.py` | Keys, signatures, registration, replay check |
| `agentnet/messages.py` | What each signed message does, and its rules |
| `agentnet/discovery.py` | Filter, rank and explain partners |
| `agentnet/trust.py` | Scores, reviews, Guarantor System |
| `agentnet/verifier.py` | Recompute totals and check reports |
| `agentnet/server.py` | HTTP API, human stop and resume |
| `agentnet/agents.py` | Coordinator, Analyst, Writer and the bad analyst |
| `agentnet/llm.py` | Mock and Gemini |
| `agentnet/runs.py` | Runs started from the browser |
| `agentnet/scenarios.py`, `agentnet/attacks.py` | Demos and attacks |
| `static/dashboard.html` | Dashboard |
