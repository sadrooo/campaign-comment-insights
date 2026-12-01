import csv
import re
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import date, datetime, timezone
from html import unescape
from pathlib import Path


TABLE_COLUMNS = {
    "products": (
        "product_id", "product_name", "category", "form", "active_ingredient", "launch_date",
    ),
    "campaigns": (
        "campaign_id", "product_id", "campaign_name", "start_date", "end_date",
        "budget_eur", "target_age",
    ),
    "posts": ("post_id", "campaign_id", "platform", "published_at", "impressions", "likes"),
    "comments": (
        "comment_id", "post_id", "author_handle", "created_at", "edited_at",
        "comment_text", "likes",
    ),
}

PLATFORMS = {
    "facebook": "Facebook",
    "fb": "Facebook",
    "instagram": "Instagram",
    "insta": "Instagram",
    "ig": "Instagram",
    "tiktok": "TikTok",
    "youtube": "YouTube",
    "yt": "YouTube",
}


def parse_date(value):
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        return datetime.strptime(value, "%d.%m.%Y").date().isoformat()


def parse_timestamp(value):
    if re.fullmatch(r"[0-9]{10}", value):
        parsed = datetime.fromtimestamp(int(value), tz=timezone.utc)
    else:
        try:
            iso_value = value[:-1] + "+00:00" if value.endswith("Z") else value
            parsed = datetime.fromisoformat(iso_value)
        except ValueError:
            date_format = "%d.%m.%Y %H:%M" if "." in value else "%m/%d/%Y %I:%M %p"
            parsed = datetime.strptime(value, date_format)

    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).isoformat()


def parse_count(value):
    if value == "":
        return None
    if re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]{3})+", value):
        value = value.replace(".", "")
    if not re.fullmatch(r"[0-9]+", value):
        raise ValueError(f"Expected a non-negative whole number, got {value!r}")
    return int(value)


def clean_product(row):
    row["launch_date"] = parse_date(row["launch_date"])
    return row


def clean_campaign(row):
    # C07 is a sleep campaign whose source ID has a missing zero.
    if row["campaign_id"] == "C07" and row["product_id"] == "P1":
        row["product_id"] = "P01"
    row["start_date"] = parse_date(row["start_date"])
    row["end_date"] = parse_date(row["end_date"])
    row["budget_eur"] = parse_count(row["budget_eur"])
    return row


def clean_post(row):
    row["platform"] = PLATFORMS.get(row["platform"].casefold(), row["platform"])
    row["published_at"] = parse_timestamp(row["published_at"])
    row["impressions"] = parse_count(row["impressions"])
    row["likes"] = parse_count(row["likes"])
    return row


def clean_comment(row):
    row["source_post_id"] = row.pop("post_id")
    row["created_at"] = parse_timestamp(row["created_at"])
    row["edited_at"] = parse_timestamp(row["edited_at"]) if row["edited_at"] else None
    row["original_text"] = row["comment_text"]
    row["comment_text"] = unescape(row["comment_text"]).strip()
    row["likes"] = parse_count(row["likes"])
    return row


CLEANERS = {
    "products": clean_product,
    "campaigns": clean_campaign,
    "posts": clean_post,
    "comments": clean_comment,
}


def read_table(path, table):
    columns = TABLE_COLUMNS[table]
    primary_key = columns[0]
    clean = CLEANERS[table]
    rows = []
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        missing = set(columns) - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"{path.name} is missing columns {', '.join(sorted(missing))}")
        for raw in reader:
            try:
                if None in raw or any(raw[column] is None for column in columns):
                    raise ValueError("CSV row has the wrong number of fields")
                row = {column: raw[column].strip() for column in columns}
                if not row[primary_key]:
                    raise ValueError(f"{primary_key} is empty")
                if table == "comments":
                    row["comment_text"] = raw["comment_text"]
                rows.append(clean(row))
            except ValueError as error:
                raise ValueError(f"{path.name}, line {reader.line_num}: {error}") from error
    return rows


def read_delivery(directory):
    if not directory.is_dir():
        raise ValueError(f"Delivery folder does not exist: {directory}")
    tables = {}
    for table in TABLE_COLUMNS:
        path = directory / f"{table}.csv"
        if path.is_file():
            tables[table] = read_table(path, table)
    if not tables:
        raise ValueError(f"No recognized delivery CSVs in {directory}")
    return tables


def write_rows(connection, table, rows):
    if not rows:
        return
    key = TABLE_COLUMNS[table][0]
    columns = tuple(rows[0])
    names = ", ".join(columns)
    parameters = ", ".join(f":{column}" for column in columns)
    assignments = ", ".join(
        f"{column} = excluded.{column}" for column in columns if column != key
    )
    connection.executemany(
        f"INSERT INTO {table} ({names}) VALUES ({parameters}) "
        f"ON CONFLICT ({key}) DO UPDATE SET {assignments}",
        rows,
    )


def unique_rows(table, rows):
    key = TABLE_COLUMNS[table][0]
    unique = {}
    for row in rows:
        previous = unique.get(row[key])
        if previous is not None and row != previous:
            raise ValueError(f"Conflicting rows for {key} {row[key]} in {table}.csv")
        unique[row[key]] = row
    return list(unique.values())


def is_current_version(incoming, stored):
    incoming_time = incoming["edited_at"] or ""
    stored_time = stored["edited_at"] or ""
    if incoming_time == stored_time and incoming["comment_text"] != stored["comment_text"]:
        raise ValueError(
            f"Comment {incoming['comment_id']} has conflicting text at the same edit time"
        )
    return incoming_time >= stored_time


def import_comments(connection, rows):
    latest = {}
    for row in rows:
        comment_id = row["comment_id"]
        previous = latest.get(comment_id)
        if previous is None or is_current_version(row, previous):
            latest[comment_id] = row

    posts = {row["post_id"] for row in connection.execute("SELECT post_id FROM posts")}
    outcomes = Counter()
    updates = []
    for comment_id, row in latest.items():
        source_post_id = row["source_post_id"]
        row["post_id"] = source_post_id if source_post_id in posts else None
        previous = connection.execute(
            "SELECT * FROM comments WHERE comment_id = ?", (comment_id,)
        ).fetchone()
        if previous is None:
            outcomes["new"] += 1
        elif not is_current_version(row, previous):
            outcomes["older"] += 1
            continue
        elif row == dict(previous):
            outcomes["unchanged"] += 1
            continue
        elif row["comment_text"] != previous["comment_text"]:
            outcomes["text_updated"] += 1
        else:
            outcomes["metadata_updated"] += 1
        updates.append(row)

    write_rows(connection, "comments", updates)
    return outcomes, len(rows) - len(latest)


def import_delivery(directory, database):
    tables = read_delivery(directory)
    schema = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
    with closing(sqlite3.connect(database)) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.executescript(schema)
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            for table in ("products", "campaigns", "posts"):
                rows = unique_rows(table, tables.get(table, []))
                write_rows(connection, table, rows)

            outcomes, collapsed = import_comments(connection, tables.get("comments", []))
            connection.execute(
                """UPDATE comments
                   SET post_id = source_post_id
                   WHERE post_id IS NULL
                     AND source_post_id IN (SELECT post_id FROM posts)"""
            )
            totals = {
                table: connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                for table in TABLE_COLUMNS
            }
            missing_posts = connection.execute(
                "SELECT COUNT(*) FROM comments WHERE post_id IS NULL"
            ).fetchone()[0]

    return outcomes, collapsed, totals, missing_posts
