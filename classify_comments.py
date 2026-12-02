import argparse
import csv
import hashlib
import json
import re
import sqlite3
import tempfile
from contextlib import closing
from datetime import datetime, timezone
from http.client import HTTPConnection, HTTPException
from pathlib import Path


MODEL = "qwen3:4b-instruct-2507-q4_K_M"
TOPICS = ("effect", "side_effect", "price_availability", "usage_question", "other", "spam")
SENTIMENTS = ("positive", "neutral", "negative")
RESULT_FIELDS = ("topic", "sentiment", "side_effect_flag", "reason")
OUTPUT_FIELDS = ("comment_id", *RESULT_FIELDS)
PLACEHOLDER_REASON = "a short english sentence grounded in the comment."

UNCERTAIN_REACTION_PATTERNS = (
    re.compile(
        r"\b(?<!never )(?<!not )(?<!haven't )(?<!hadn't )(?:felt|was feeling)\s+"
        r"(?:(?:a bit|a little|slightly|quite|very|really)\s+)?"
        r"(?:sick|nauseous|dizzy|unwell)\s+afterwards?\b[^.!?;]*"
        r"\b(?:probably|possibly|maybe|perhaps|could have been|might have been)\b"
    ),
    re.compile(
        r"\b(?:mir (?:war|wurde)|(?:war|wurde) mir) danach\s+"
        r"(?:(?:etwas|ein wenig|ein bisschen|leicht|sehr)\s+)?"
        r"(?:übel|schwindelig|schwindlig)\b[^.!?;]*"
        r"\b(?:wohl|wahrscheinlich|vermutlich|vielleicht|könnte)\b"
    ),
)

RESPONSE_FORMAT = {
    "type": "object",
    "properties": {
        "topic": {"type": "string", "enum": list(TOPICS)},
        "sentiment": {"type": "string", "enum": list(SENTIMENTS)},
        "side_effect_flag": {"type": "boolean"},
        "reason": {"type": "string"},
    },
    "required": list(RESULT_FIELDS),
    "additionalProperties": False,
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS comment_classifications (
    comment_id TEXT PRIMARY KEY NOT NULL REFERENCES comments (comment_id),
    source_text TEXT NOT NULL,
    topic TEXT NOT NULL CHECK (
        topic IN ('effect', 'side_effect', 'price_availability', 'usage_question', 'other', 'spam')
    ),
    sentiment TEXT NOT NULL CHECK (sentiment IN ('positive', 'neutral', 'negative')),
    side_effect_flag INTEGER NOT NULL CHECK (side_effect_flag IN (0, 1)),
    reason TEXT NOT NULL CHECK (length(trim(reason)) > 0),
    model TEXT NOT NULL,
    prompt_sha256 TEXT NOT NULL,
    classified_at TEXT NOT NULL,
    CHECK ((topic = 'side_effect') = side_effect_flag)
);
"""


def ask_model(prompt, comment_text):
    body = json.dumps({
        "model": MODEL,
        "messages": [
            {"role": "system", "content": prompt},
            {"role": "user", "content": json.dumps({"comment_text": comment_text}, ensure_ascii=False)},
        ],
        "format": RESPONSE_FORMAT,
        "options": {"temperature": 0, "num_ctx": 8192, "num_predict": 192},
        "stream": False,
    }).encode("utf-8")

    try:
        with closing(HTTPConnection("127.0.0.1", 11434, timeout=90)) as http:
            http.request("POST", "/api/chat", body, {"Content-Type": "application/json"})
            with http.getresponse() as response:
                status = response.status
                contents = response.read()
    except ConnectionRefusedError as error:
        raise RuntimeError("Start the Ollama app and run the command again.") from error

    try:
        payload = json.loads(contents)
    except ValueError as error:
        raise RuntimeError(f"Ollama returned an unreadable response (HTTP {status}).") from error
    if not isinstance(payload, dict):
        raise ValueError("Ollama returned an invalid response object")
    if status != 200:
        raise RuntimeError(f"Ollama HTTP {status}. {payload.get('error', 'Request failed.')}")

    message = payload.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if not payload.get("done") or not isinstance(content, str):
        raise ValueError("Ollama returned an incomplete classification")
    return validate_result(json.loads(content))


def validate_result(result):
    if not isinstance(result, dict) or set(result) != set(RESULT_FIELDS):
        raise ValueError("The classification must contain exactly the four requested fields")
    if result["topic"] not in TOPICS or result["sentiment"] not in SENTIMENTS:
        raise ValueError("The classification has an invalid topic or sentiment")
    if type(result["side_effect_flag"]) is not bool:
        raise ValueError("The side-effect flag must be a JSON boolean")
    reason = result["reason"]
    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("The classification must give a short reason")
    if reason.strip().casefold() == PLACEHOLDER_REASON:
        raise ValueError("The classification copied the prompt's example reason")

    if result["topic"] == "side_effect" or result["side_effect_flag"]:
        result["topic"] = "side_effect"
        result["side_effect_flag"] = True
    result["reason"] = reason.strip()
    return result


def screen_for_review(row):
    result = dict(row)
    if result["sentiment"] is None:
        return result
    if result["reason"].strip().casefold() == PLACEHOLDER_REASON:
        result.update(dict.fromkeys(RESULT_FIELDS))
        return result
    text = " ".join(result["comment_text"].casefold().split())
    if not result["side_effect_flag"] and any(
        pattern.search(text) for pattern in UNCERTAIN_REACTION_PATTERNS
    ):
        result.update(
            topic="side_effect",
            side_effect_flag=True,
            reason="The comment reports feeling unwell afterward and suggests a possible alternative cause.",
        )
    return result


def store_result(connection, comment_id, source_text, result, prompt_digest):
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    values = tuple(result[field] for field in RESULT_FIELDS)
    with connection:
        cursor = connection.execute(
            """
            INSERT INTO comment_classifications (
                comment_id, source_text, topic, sentiment, side_effect_flag,
                reason, model, prompt_sha256, classified_at
            )
            SELECT comment_id, comment_text, ?, ?, ?, ?, ?, ?, ?
            FROM comments
            WHERE comment_id = ? AND comment_text = ?
            ON CONFLICT (comment_id) DO UPDATE SET
                source_text = excluded.source_text,
                topic = excluded.topic,
                sentiment = excluded.sentiment,
                side_effect_flag = excluded.side_effect_flag,
                reason = excluded.reason,
                model = excluded.model,
                prompt_sha256 = excluded.prompt_sha256,
                classified_at = excluded.classified_at
            """,
            (*values, MODEL, prompt_digest, now, comment_id, source_text),
        )
        return cursor.rowcount == 1


def classify_pending(connection, prompt, comment_id):
    prompt_digest = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
    pending = connection.execute(
        """
        SELECT c.comment_id, c.comment_text
        FROM comments AS c
        LEFT JOIN comment_classifications AS r ON c.comment_id = r.comment_id
        WHERE (? IS NULL OR c.comment_id = ?)
          AND (r.source_text IS NOT c.comment_text OR lower(trim(r.reason)) = ?)
        ORDER BY c.comment_id
        """,
        (comment_id, comment_id, PLACEHOLDER_REASON),
    ).fetchall()
    print(f"Comments awaiting classification = {len(pending):,}", flush=True)

    cache = {}
    for row in connection.execute(
        """
        SELECT source_text, topic, sentiment, side_effect_flag, reason
        FROM comment_classifications
        WHERE model = ? AND prompt_sha256 = ? AND lower(trim(reason)) <> ?
        ORDER BY classified_at, comment_id
        """,
        (MODEL, prompt_digest, PLACEHOLDER_REASON),
    ):
        result = {field: row[field] for field in RESULT_FIELDS}
        result["side_effect_flag"] = bool(result["side_effect_flag"])
        cache[row["source_text"]] = result

    calls = 0
    reused = 0
    for index, (pending_id, text) in enumerate(pending, start=1):
        result = cache.get(text)
        if result is None:
            try:
                result = ask_model(prompt, text)
            except (OSError, HTTPException, RuntimeError, ValueError) as error:
                raise RuntimeError(f"{pending_id} remains pending. {error}") from error
            cache[text] = result
            calls += 1
        else:
            reused += 1
        if not store_result(connection, pending_id, text, result, prompt_digest):
            raise RuntimeError(f"{pending_id} changed during classification. Run again.")
        if index % 100 == 0:
            print(f"Saved {index:,} of {len(pending):,} classifications", flush=True)

    print(f"Model calls = {calls:,} | Identical text reused = {reused:,}")


def current_results(connection, comment_id=None):
    results = connection.execute(
        """
        SELECT c.comment_id, c.comment_text, r.topic, r.sentiment, r.side_effect_flag, r.reason
        FROM comments AS c
        LEFT JOIN comment_classifications AS r
            ON c.comment_id = r.comment_id AND c.comment_text = r.source_text
        WHERE (? IS NULL OR c.comment_id = ?)
        ORDER BY c.comment_id
        """,
        (comment_id, comment_id),
    )
    return [screen_for_review(row) for row in results]


def export_results(rows, path):
    pending = sum(row["topic"] is None for row in rows)
    if pending:
        raise RuntimeError(f"{pending} comments are pending. Run classification again.")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", newline="", encoding="utf-8", dir=path.parent, delete=False
        ) as stream:
            temporary = Path(stream.name)
            writer = csv.writer(stream)
            writer.writerow(OUTPUT_FIELDS)
            for row in rows:
                writer.writerow((
                    row["comment_id"], row["topic"], row["sentiment"],
                    "true" if row["side_effect_flag"] else "false", row["reason"],
                ))
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def classify_database(database, prompt_path, *, comment_id=None):
    if not database.is_file():
        raise ValueError("Import a delivery first to create the SQLite database.")
    prompt = prompt_path.read_text(encoding="utf-8")
    if not prompt.strip():
        raise ValueError("classification_prompt.txt is empty.")
    with closing(sqlite3.connect(database)) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.executescript(SCHEMA)
        classify_pending(connection, prompt, comment_id)
        rows = current_results(connection, comment_id)
    if not rows:
        raise ValueError("No matching comments in the SQLite database.")
    return rows


def main():
    project = Path(__file__).parent
    parser = argparse.ArgumentParser(description="Classify new and edited comments with local Ollama.")
    parser.add_argument("--db", type=Path, default=project / "campaign_insights.sqlite3")
    parser.add_argument("--comment-id", help="Run the same pipeline for a single comment.")
    args = parser.parse_args()

    try:
        rows = classify_database(
            args.db, project / "classification_prompt.txt", comment_id=args.comment_id
        )
        if args.comment_id is not None:
            result = {field: rows[0][field] for field in OUTPUT_FIELDS}
            if result["topic"] is None:
                raise RuntimeError(f"{args.comment_id} changed during classification. Run again.")
            result["side_effect_flag"] = bool(result["side_effect_flag"])
            print(json.dumps(result, indent=2, ensure_ascii=False))
        else:
            output = project / "output" / "classified_comments.csv"
            export_results(rows, output)
            print(f"Exported {len(rows):,} rows to {output}")
    except (OSError, sqlite3.Error, HTTPException, RuntimeError, ValueError) as error:
        parser.exit(1, f"Classification failed. {error}\n")


if __name__ == "__main__":
    main()
