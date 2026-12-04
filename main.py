"""Single entry point: process one delivery folder end to end.

    python main.py data/delivery_1
    python main.py data/delivery_2

Steps (all re-runnable, nothing is duplicated on a second run):
  1. import and clean the CSVs into SQLite
  2. fetch missing openFDA reaction counts
  3. classify only new or edited comments with the LLM
  4. export output/classified_comments.csv and output/report.html

Use --import-only to run just step 1 (useful for checking the cleaning).
"""
import argparse
import csv
import sqlite3
import sys
from pathlib import Path

from ingest import import_delivery
from pipeline import process_delivery

PROJECT = Path(__file__).parent


def run_import_only(delivery, database):
    outcomes, collapsed, totals, missing_posts = import_delivery(delivery, database)
    counts = ", ".join(f"{count:,} {table}" for table, count in totals.items())
    print(f"SQLite database at {database}")
    print(f"Stored {counts}")
    print(
        f"Comments in this run: {outcomes['new']:,} new, "
        f"{outcomes['text_updated']:,} text updates, "
        f"{outcomes['metadata_updated']:,} metadata updates, "
        f"{outcomes['unchanged']:,} unchanged, {outcomes['older']:,} older"
    )
    print(f"Repeated comment rows within the delivery: {collapsed:,}")
    print(f"Stored comments with an unresolved post: {missing_posts:,}")


def main():
    parser = argparse.ArgumentParser(
        description="Process one delivery folder: import, enrich, classify, report."
    )
    parser.add_argument("delivery", type=Path, help="Folder containing one delivery's CSV files")
    parser.add_argument("--db", type=Path, default=PROJECT / "campaign_insights.sqlite3",
                        help="SQLite database path")
    parser.add_argument("--output-dir", type=Path, default=PROJECT / "output",
                        help="Where classified_comments.csv and report.html are written")
    parser.add_argument("--import-only", action="store_true",
                        help="Only import and clean the CSVs; skip openFDA, the LLM and the report")
    args = parser.parse_args()

    try:
        if args.import_only:
            run_import_only(args.delivery, args.db)
            return
        failures = process_delivery(args.delivery, args.db, args.output_dir)
    except (OSError, sqlite3.Error, csv.Error, RuntimeError, ValueError) as error:
        parser.exit(1, f"Pipeline failed: {error}\n")

    if failures:
        parser.exit(1, "Finished with failures. Completed work is saved; run the same command again to retry.\n")


if __name__ == "__main__":
    main()
