import argparse
import csv
import sqlite3
import sys
from http.client import HTTPException
from pathlib import Path

from classify_comments import classify_database, export_results
from enrich_openfda import enrich
from ingest import import_delivery
from report import write_report


PROJECT = Path(__file__).parent


def process_delivery(delivery, database, output_dir):
    outcomes, collapsed, totals, missing_posts = import_delivery(delivery, database)
    print(f"Imported {delivery} | {totals['comments']:,} comments stored")
    print(
        f"New comments = {outcomes['new']:,} | Text updates = {outcomes['text_updated']:,} | "
        f"Repeated rows = {collapsed:,} | Unresolved posts = {missing_posts:,}"
    )

    failures = enrich(database, only_missing=True)
    try:
        rows = classify_database(database, PROJECT / "classification_prompt.txt")
        output = output_dir / "classified_comments.csv"
        export_results(rows, output)
        print(f"Exported {len(rows):,} rows to {output}")
    except (OSError, sqlite3.Error, HTTPException, RuntimeError, ValueError) as error:
        print(f"Classification or export failed. {error}", file=sys.stderr)
        failures += 1

    write_report(database, output_dir / "report.html")
    return failures


def main():
    parser = argparse.ArgumentParser(description="Process one campaign delivery and regenerate the report.")
    parser.add_argument("delivery", type=Path, help="Folder containing one delivery's CSV files")
    parser.add_argument("--db", type=Path, default=PROJECT / "campaign_insights.sqlite3")
    parser.add_argument("--output-dir", type=Path, default=PROJECT / "output")
    args = parser.parse_args()
    try:
        failures = process_delivery(args.delivery, args.db, args.output_dir)
    except (OSError, sqlite3.Error, csv.Error, RuntimeError, ValueError) as error:
        parser.exit(1, f"Pipeline failed. {error}\n")
    if failures:
        parser.exit(1, "The report reflects completed results. Rerun to retry the reported failures.\n")


if __name__ == "__main__":
    main()
