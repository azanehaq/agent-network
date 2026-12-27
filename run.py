"""Usage: python run.py demo | guarantor | impersonation | fake_reviews | bad_work"""
import argparse
import sys

from agentnet import attacks, scenarios


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Social Network for AI Agents")
    commands = parser.add_subparsers(dest="command", required=True)
    demo = commands.add_parser("demo", help="three agents finish one task")
    demo.add_argument("--delay", type=float, default=0, help="seconds to pause around each task")
    commands.add_parser("guarantor", help="newcomers, vouching, and what happens on failure")
    commands.add_parser("impersonation", help="attack 1: pretend to be another agent, and replay")
    commands.add_parser("fake_reviews", help="attack 2: extra accounts boost one agent")
    commands.add_parser("bad_work", help="attack 3: deliver wrong totals as if correct")
    args = parser.parse_args()

    if args.command == "demo":
        report = scenarios.demo(args.delay)
        sys.exit(0 if report and report["ok"] else 1)
    elif args.command == "guarantor":
        scenarios.guarantor()
    else:
        getattr(attacks, args.command)()


if __name__ == "__main__":
    main()
