"""Entry point.

  python -m pipeline.run collect rss        # or: search, telegram
  python -m pipeline.run process            # AI extraction + dedupe + alerts
"""
import argparse
import importlib
import logging
import os

from common import db
from common.runs import collector_run
from pipeline import alerts, process

COLLECTORS = {"rss": "collectors.rss", "search": "collectors.search", "telegram": "collectors.telegram_mtproto",
              "telegram_web": "collectors.telegram_web", "coupons": "collectors.coupons",
              "apify": "collectors.apify", "chain_sites": "collectors.chain_sites",
              "live_search": "collectors.live_search", "link_check": "collectors.link_check"}


def collect(name: str) -> None:
    module = importlib.import_module(COLLECTORS[name])
    with collector_run(name) as stats:
        items = module.collect(stats)
        stats.items_found = len(items)
        stats.items_new = db.insert_raw_items(items)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if os.environ.get("GITHUB_ACTIONS"):   # public logs: request addresses hold what you searched for
        logging.getLogger("httpx").setLevel(logging.WARNING)
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect")
    c.add_argument("name", choices=sorted(COLLECTORS))
    sub.add_parser("process")
    args = p.parse_args()
    if args.cmd == "collect":
        collect(args.name)
    else:
        with collector_run("process") as stats:
            process.run(stats)
        with collector_run("alerts") as stats:
            stats.items_new = alerts.send_new()


if __name__ == "__main__":
    main()
