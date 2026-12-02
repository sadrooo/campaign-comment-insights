import argparse
import json
import re
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen


ENDPOINT = "https://api.fda.gov/drug/event.json"
TERM_LIMIT = 5
STRENGTH = re.compile(r"\s+[0-9]+(?:[.,][0-9]+)?\s*(?:mg|mcg|g|%)$", re.IGNORECASE)

SCHEMA = """
CREATE TABLE IF NOT EXISTS openfda_lookups (
    product_id TEXT PRIMARY KEY NOT NULL REFERENCES products (product_id),
    source_ingredient TEXT NOT NULL,
    search_ingredient TEXT NOT NULL,
    source_url TEXT NOT NULL,
    retrieved_at TEXT NOT NULL,
    source_updated_at TEXT,
    status TEXT NOT NULL CHECK (status IN ('ok', 'no_matches'))
);

CREATE TABLE IF NOT EXISTS openfda_reactions (
    product_id TEXT NOT NULL REFERENCES openfda_lookups (product_id),
    term TEXT NOT NULL,
    report_count INTEGER NOT NULL CHECK (report_count >= 0),
    PRIMARY KEY (product_id, term)
);
"""


def build_query(source_ingredient):
    ingredient = STRENGTH.sub("", source_ingredient.strip())
    ingredient = re.sub(r"\bHCl\b", "hydrochloride", ingredient, flags=re.IGNORECASE)
    ingredient = " ".join(ingredient.upper().split())
    if not ingredient:
        raise ValueError("The product has an empty active ingredient")

    phrase = json.dumps(ingredient, ensure_ascii=False)
    params = urlencode({
        "search": f"patient.drug.openfda.substance_name:{phrase}",
        "count": "patient.reaction.reactionmeddrapt.exact",
        "limit": TERM_LIMIT,
    })
    return ingredient, ENDPOINT + "?" + params


def fetch_counts(url):
    try:
        with urlopen(url, timeout=30) as response:
            payload = json.load(response)
    except HTTPError as error:
        with closing(error):
            if error.code == 404:
                details = json.load(error)
                if isinstance(details, dict) and details.get("error") == {
                    "code": "NOT_FOUND",
                    "message": "No matches found!",
                }:
                    return [], None
        raise

    if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
        raise ValueError("openFDA response is missing its results list")

    terms = []
    for item in payload["results"][:TERM_LIMIT]:
        if not isinstance(item, dict):
            raise ValueError("openFDA returned an invalid count row")
        term, count = item.get("term"), item.get("count")
        if not isinstance(term, str) or not term.strip() or type(count) is not int or count < 0:
            raise ValueError("openFDA returned an invalid term or report count")
        terms.append((term, count))

    metadata = payload.get("meta")
    updated = metadata.get("last_updated") if isinstance(metadata, dict) else None
    return terms, updated if isinstance(updated, str) else None


def store_counts(connection, product_id, source_ingredient, ingredient, url, counts, updated):
    retrieved = datetime.now(timezone.utc).isoformat(timespec="seconds")
    status = "ok" if counts else "no_matches"
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        product = connection.execute(
            "SELECT active_ingredient FROM products WHERE product_id = ?", (product_id,)
        ).fetchone()
        if product is None or product[0] != source_ingredient:
            raise ValueError("The active ingredient changed during the request. Run again.")

        connection.execute(
            """
            INSERT INTO openfda_lookups (
                product_id, source_ingredient, search_ingredient, source_url,
                retrieved_at, source_updated_at, status
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (product_id) DO UPDATE SET
                source_ingredient = excluded.source_ingredient,
                search_ingredient = excluded.search_ingredient,
                source_url = excluded.source_url,
                retrieved_at = excluded.retrieved_at,
                source_updated_at = excluded.source_updated_at,
                status = excluded.status
            """,
            (product_id, source_ingredient, ingredient, url, retrieved, updated, status),
        )
        connection.execute("DELETE FROM openfda_reactions WHERE product_id = ?", (product_id,))
        connection.executemany(
            "INSERT INTO openfda_reactions (product_id, term, report_count) VALUES (?, ?, ?)",
            [(product_id, term, count) for term, count in counts],
        )


def enrich(database, *, only_missing=False):
    if not database.is_file():
        raise ValueError("Import a delivery first to create the SQLite database.")

    failures = 0
    with closing(sqlite3.connect(database)) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        products = connection.execute(
            "SELECT product_id, active_ingredient FROM products ORDER BY product_id"
        ).fetchall()
        if not products:
            raise ValueError("Import a delivery first to populate the products table.")
        connection.executescript(SCHEMA)
        if only_missing:
            completed = set(connection.execute(
                "SELECT product_id, source_ingredient FROM openfda_lookups"
            ))
            pending = [row for row in products if row not in completed]
            print(f"openFDA lookups already stored = {len(products) - len(pending)}")
            products = pending

        for product_id, source_ingredient in products:
            try:
                ingredient, url = build_query(source_ingredient)
                counts, updated = fetch_counts(url)
                store_counts(
                    connection, product_id, source_ingredient, ingredient, url, counts, updated
                )
                print(f"{product_id} | {ingredient} | {len(counts)} reported terms saved")
            except (OSError, sqlite3.Error, ValueError) as error:
                failures += 1
                print(f"{product_id} lookup failed. {error}", file=sys.stderr)
    return failures


def main():
    parser = argparse.ArgumentParser(description="Store the top openFDA report terms per product.")
    parser.add_argument(
        "--db",
        type=Path,
        default=Path(__file__).with_name("campaign_insights.sqlite3"),
        help="Path to the SQLite database populated by main.py",
    )
    args = parser.parse_args()
    try:
        failures = enrich(args.db)
    except (OSError, sqlite3.Error, ValueError) as error:
        parser.exit(1, f"openFDA enrichment failed. {error}\n")
    if failures:
        parser.exit(1, f"{failures} openFDA lookup(s) failed.\n")


if __name__ == "__main__":
    main()
