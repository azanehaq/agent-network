"""Usage: python run.py demo [--delay SECONDS]"""
import argparse
import sys

from agentnet import scenarios


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Social Network for AI Agents")
    commands = parser.add_subparsers(dest="command", required=True)
    demo = commands.add_parser("demo", help="three agents finish one task")
    demo.add_argument("--delay", type=float, default=0, help="seconds to pause around each task")
    args = parser.parse_args()
    if args.command == "demo":
        report = scenarios.demo(args.delay)
        sys.exit(0 if report and report["ok"] else 1)


if __name__ == "__main__":
    main()
