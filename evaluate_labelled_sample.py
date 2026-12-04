"""Bonus A: compare the pipeline's labels with labelled_sample.csv.

    python3 evaluate_labelled_sample.py

Prints agreement per field and every disagreement, so the numbers in the
README can be reproduced instead of trusted.

Two honesty notes that belong with any number this prints:

  * The sample has 20 rows. Agreement measured on 20 rows has a wide margin
    of error, and these same 20 rows guided the prompt wording and the
    keyword screen, so this is a regression check, not an independent
    accuracy estimate.
  * A labelled row is skipped when the stored comment text no longer matches
    the text in the sample file, because a later delivery edited it. Skipped
    rows are listed.
"""
import csv
import sqlite3
import sys
from pathlib import Path

PROJECT = Path(__file__).parent
FIELDS = ("topic", "sentiment", "side_effect_flag")


def load_rows(database, output_csv, sample_csv):
    with sqlite3.connect(database) as connection:
        stored = dict(connection.execute("SELECT comment_id, comment_text FROM comments"))

    with output_csv.open(encoding="utf-8", newline="") as stream:
        predicted = {row["comment_id"]: row for row in csv.DictReader(stream)}

    matched, skipped = [], []
    with sample_csv.open(encoding="utf-8", newline="") as stream:
        for label in csv.DictReader(stream):
            comment_id = label["comment_id"]
            guess = predicted.get(comment_id)
            if guess is None:
                skipped.append((comment_id, "not in the pipeline output"))
            elif stored.get(comment_id, "").strip() != label["comment_text"].strip():
                skipped.append((comment_id, "stored text differs from the labelled text"))
            else:
                matched.append((label, guess))
    return matched, skipped


def main():
    database = PROJECT / "campaign_insights.sqlite3"
    output_csv = PROJECT / "output" / "classified_comments.csv"
    sample_csv = PROJECT / "labelled_sample.csv"
    for path in (database, output_csv, sample_csv):
        if not path.is_file():
            sys.exit(f"Missing {path}. Run the pipeline for both deliveries first.")

    matched, skipped = load_rows(database, output_csv, sample_csv)
    if not matched:
        sys.exit("No labelled rows could be compared.")

    print(f"Compared {len(matched)} of {len(matched) + len(skipped)} labelled rows")
    for comment_id, why in skipped:
        print(f"  skipped {comment_id}: {why}")

    print()
    for field in FIELDS:
        agree = sum(label[field] == guess[field] for label, guess in matched)
        print(f"{field:<18} {agree:>2}/{len(matched)}")

    positives = [(l, g) for l, g in matched if l["side_effect_flag"] == "true"]
    negatives = [(l, g) for l, g in matched if l["side_effect_flag"] != "true"]
    caught = sum(g["side_effect_flag"] == "true" for _, g in positives)
    alarms = sum(g["side_effect_flag"] == "true" for _, g in negatives)
    print()
    print(f"side effects in the sample  {len(positives)}, flagged {caught}, MISSED {len(positives) - caught}")
    print(f"non-side-effects            {len(negatives)}, false alarms {alarms}")

    disagreements = [
        (l, g) for l, g in matched if any(l[field] != g[field] for field in FIELDS)
    ]
    if disagreements:
        print(f"\nDisagreements ({len(disagreements)}):")
        for label, guess in disagreements:
            print(f"  {label['comment_id']}  {label['comment_text'][:70]}")
            for field in FIELDS:
                if label[field] != guess[field]:
                    print(f"      {field}: labelled {label[field]!r} -> pipeline {guess[field]!r}")

    return 1 if len(positives) - caught else 0


if __name__ == "__main__":
    sys.exit(main())
