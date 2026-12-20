"""Favorite restaurants: any new offer from them is alerted, whatever the budget.

  python scripts/favorites.py add "البيك" "Albaik"        # Arabic and/or English name, or @handle
  python scripts/favorites.py remove "البيك"
  python scripts/favorites.py list

The restaurant doesn't need to have an offer yet: it's created now and matched when offers arrive.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from common import db  # noqa: E402
from pipeline import restaurants  # noqa: E402


def split_names(names: list[str]) -> tuple[str | None, str | None, str | None]:
    ar = next((n for n in names if any("\u0600" <= ch <= "\u06FF" for ch in n)), None)
    handle = next((n for n in names if n.startswith("@")), None)
    en = next((n for n in names if n not in (ar, handle)), None)
    return ar, en, handle


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    for cmd in ("add", "remove"):
        sub.add_parser(cmd).add_argument("names", nargs="+")
    sub.add_parser("list")
    args = p.parse_args()
    t = db.client().table("restaurants")

    if args.cmd == "list":
        for r in t.select("id,name_ar,name_en,aliases").eq("favorite", True).order("name_ar").execute().data:
            print(f"⭐ {r['name_ar']}  ({r['name_en'] or '-'})  aliases: {', '.join(r['aliases'])}")
        return

    rid = restaurants.resolve(*split_names(args.names))
    if rid is None:
        sys.exit("Couldn't read a restaurant name from that.")
    t.update({"favorite": args.cmd == "add"}).eq("id", rid).execute()
    row = t.select("name_ar,aliases").eq("id", rid).execute().data[0]
    print(("⭐ added: " if args.cmd == "add" else "removed: ") + f"{row['name_ar']}  (matches: {', '.join(row['aliases'])})")


if __name__ == "__main__":
    main()
