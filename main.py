import argparse
import csv
import sqlite3
from pathlib import Path

from ingest import import_delivery


def main():
    parser = argparse.ArgumentParser(description="Import one campaign delivery into SQLite.")
    parser.add_argument("delivery", type=Path, help="Folder containing delivery CSVs")
    parser.add_argument(
        "--db",
        type=Path,
        default=Path(__file__).with_name("campaign_insights.sqlite3"),
        help="SQLite database path",
    )
    args = parser.parse_args()

    try:
        outcomes, collapsed, totals, missing_posts = import_delivery(args.delivery, args.db)
    except (OSError, sqlite3.Error, csv.Error, ValueError) as error:
        parser.exit(1, f"Import failed: {error}\n")

    counts = ", ".join(f"{count:,} {table}" for table, count in totals.items())
    print(f"SQLite database at {args.db}")
    print(f"Stored {counts}")
    print(
        f"Comments in this run: {outcomes['new']:,} new, "
        f"{outcomes['text_updated']:,} text updates, "
        f"{outcomes['metadata_updated']:,} metadata updates, "
        f"{outcomes['unchanged']:,} unchanged, {outcomes['older']:,} older"
    )
    print(f"Repeated comment rows within the delivery: {collapsed:,}")
    print(f"Stored comments with an unresolved post: {missing_posts:,}")


if __name__ == "__main__":
    main()
