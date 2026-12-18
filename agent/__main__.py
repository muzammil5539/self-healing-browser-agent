"""Command line: python -m agent demo | report"""
import argparse
import os

from .demo import fresh, run_story, table
from .store import Store

DEFAULT_DB = os.environ.get("AGENT_DB", ".agent/agent.db")


def main():
    parser = argparse.ArgumentParser(prog="python -m agent")
    sub = parser.add_subparsers(dest="cmd", required=True)
    demo = sub.add_parser("demo", help="learn on v1, replay, then replay on the redesigned v2")
    demo.add_argument("--fresh", action="store_true", help="forget learned workflows first")
    demo.add_argument("--headed", action="store_true", help="show the browser window")
    demo.add_argument("--record", metavar="DIR", help="save a video of each run to DIR")
    demo.add_argument("--db", default=DEFAULT_DB)
    report = sub.add_parser("report", help="show recent runs from the database")
    report.add_argument("--db", default=DEFAULT_DB)
    args = parser.parse_args()

    if args.cmd == "demo":
        if args.fresh:
            fresh(args.db)
        if args.record:
            os.makedirs(args.record, exist_ok=True)
        rows = run_story(args.db, headed=args.headed, record_dir=args.record)
        print("\n" + table(rows))
    elif args.cmd == "report":
        print(table(Store(args.db).runs()))


if __name__ == "__main__":
    main()
