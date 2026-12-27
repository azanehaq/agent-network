"""Usage: python run.py serve | demo [--slow] | guarantor | impersonation | fake_reviews | bad_work"""
import argparse
import sys

import uvicorn

from agentnet import attacks, config, db, llm, scenarios
from agentnet.agents import Refused


def serve(port):
    db.init()
    print("Open the dashboard with this link. The token lets you stop and resume agents:\n"
          f"  http://127.0.0.1:{port}/#token={config.HUMAN_TOKEN}", flush=True)
    uvicorn.run("agentnet.server:app", host="127.0.0.1", port=port, log_level="warning")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Social Network for AI Agents")
    commands = parser.add_subparsers(dest="command", required=True)
    demo = commands.add_parser("demo", help="three agents finish one task")
    demo.add_argument("--slow", type=float, nargs="?", const=3, default=0, metavar="SECONDS",
                      help="pause between steps (3 seconds if no number is given)")
    dashboard = commands.add_parser("serve", help="run the dashboard")
    dashboard.add_argument("--port", type=int, default=8000)
    commands.add_parser("guarantor", help="newcomers, vouching, and what happens on failure")
    commands.add_parser("impersonation", help="attack 1: pretend to be another agent, and replay")
    commands.add_parser("fake_reviews", help="attack 2: extra accounts boost one agent")
    commands.add_parser("bad_work", help="attack 3: deliver wrong totals as if correct")
    args = parser.parse_args()

    if args.command == "demo":
        try:
            writer_llm = llm.get_llm()
        except llm.WriterFailed as error:
            sys.exit(f"CANNOT START: {error}")
        report = scenarios.demo(args.slow, writer_llm)
        sys.exit(0 if report["ok"] else 1)
    elif args.command == "serve":
        serve(args.port)
    else:
        run = scenarios.guarantor if args.command == "guarantor" else getattr(attacks, args.command)
        try:
            run()
        except Refused as error:
            sys.exit(f"NOT FINISHED: {error}")


if __name__ == "__main__":
    main()
