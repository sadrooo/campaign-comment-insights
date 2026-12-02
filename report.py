import argparse
import sqlite3
import tempfile
from collections import Counter, defaultdict
from contextlib import closing
from html import escape
from pathlib import Path
from string import Template

from classify_comments import screen_for_review


PROJECT = Path(__file__).parent
SENTIMENT_COLUMNS = ("positive", "neutral", "negative", "pending")


def load_report_data(database):
    if not database.is_file():
        raise ValueError("Import a delivery first to create the SQLite database.")

    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("BEGIN")
        tables = {row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        )}
        products = conn.execute(
            "SELECT product_id, product_name, active_ingredient FROM products ORDER BY product_id"
        ).fetchall()
        campaigns = conn.execute(
            "SELECT campaign_id, campaign_name FROM campaigns ORDER BY campaign_id"
        ).fetchall()
        if "comment_classifications" in tables:
            results = """
                SELECT comment_id, source_text, topic, sentiment, side_effect_flag, reason
                FROM comment_classifications
            """
        else:
            results = """
                SELECT NULL AS comment_id, NULL AS source_text, NULL AS topic, NULL AS sentiment,
                       NULL AS side_effect_flag, NULL AS reason
                WHERE 0
            """
        comments = conn.execute(f"""
            WITH classifications AS ({results})
            SELECT c.comment_id, c.comment_text, c.source_post_id, c.post_id,
                   p.platform, a.campaign_id, a.campaign_name,
                   d.product_id, d.product_name,
                   r.topic, r.sentiment, r.side_effect_flag, r.reason
            FROM comments AS c
            LEFT JOIN posts AS p ON c.post_id = p.post_id
            LEFT JOIN campaigns AS a ON p.campaign_id = a.campaign_id
            LEFT JOIN products AS d ON a.product_id = d.product_id
            LEFT JOIN classifications AS r
              ON c.comment_id = r.comment_id AND c.comment_text = r.source_text
            ORDER BY COALESCE(c.edited_at, c.created_at) DESC, c.comment_id
        """).fetchall()
        fda_rows = []
        if {"openfda_lookups", "openfda_reactions"} <= tables:
            fda_rows = conn.execute("""
                SELECT l.product_id, l.search_ingredient, l.source_updated_at,
                       l.status, r.term, r.report_count
                FROM openfda_lookups AS l
                JOIN products AS p ON l.product_id = p.product_id
                    AND l.source_ingredient = p.active_ingredient
                LEFT JOIN openfda_reactions AS r ON l.product_id = r.product_id
                ORDER BY l.product_id, r.report_count DESC, r.term
            """).fetchall()
    return products, campaigns, [screen_for_review(row) for row in comments], fda_rows


def sentiment_rows(campaigns, comments):
    counts = defaultdict(Counter)
    for comment in comments:
        counts[comment["campaign_id"]][comment["sentiment"] or "pending"] += 1

    labels = [(row["campaign_id"], row["campaign_name"]) for row in campaigns]
    if None in counts:
        labels.append((None, "Unresolved campaign"))

    rows = []
    for campaign_id, name in labels:
        values = counts[campaign_id]
        identity = f'<code>{escape(campaign_id)}</code>' if campaign_id else ""
        cells = "".join(f"<td>{values[column]:,}</td>" for column in SENTIMENT_COLUMNS)
        rows.append(
            f'<tr><th scope="row">{escape(name)}{identity}</th>'
            f'{cells}<td class="total">{sum(values.values()):,}</td></tr>'
        )
    return "\n".join(rows)


def product_cards(products, flagged, fda_rows):
    counts = Counter(row["product_id"] for row in flagged)
    by_product = defaultdict(list)
    for row in fda_rows:
        by_product[row["product_id"]].append(row)

    cards = []
    for product in products:
        product_id = product["product_id"]
        lookup = by_product[product_id]
        if not lookup:
            fda = '<p class="empty-inline">openFDA lookup pending.</p>'
        elif lookup[0]["status"] == "no_matches":
            fda = '<p class="empty-inline">The ingredient lookup returned zero matching terms.</p>'
        else:
            pairs = "".join(
                f'<div><dt>{escape(row["term"])}</dt><dd>{row["report_count"]:,}</dd></div>'
                for row in lookup
            )
            updated = lookup[0]["source_updated_at"]
            date = f'<p class="source-date">Dataset update {escape(updated)}</p>' if updated else ""
            fda = f'<dl class="term-list">{pairs}</dl>{date}'

        cards.append(f"""
            <article class="product">
              <header>
                <h3>{escape(product["product_name"])}</h3>
                <code>{escape(product_id)}</code>
              </header>
              <p class="ingredient">{escape(product["active_ingredient"])}</p>
              <p class="product-count"><strong>{counts[product_id]:,}</strong> flagged comments</p>
              <h4>Top openFDA reported terms</h4>
              {fda}
            </article>
        """)

    if counts[None]:
        cards.append(f"""
            <article class="product unresolved">
              <h3>Unresolved product</h3>
              <p class="product-count"><strong>{counts[None]:,}</strong> flagged comments</p>
              <p>These comments appear in the review queue with their source post IDs.</p>
            </article>
        """)
    return "\n".join(cards)


def review_list(flagged):
    articles = []
    for comment in flagged:
        comment_id = escape(comment["comment_id"])
        product_id = escape(comment["product_id"] or "unresolved", quote=True)
        product = escape(comment["product_name"] or "Unresolved")
        campaign = escape(comment["campaign_name"] or "Unresolved")
        if comment["campaign_id"]:
            campaign += f' <code>{escape(comment["campaign_id"])}</code>'
        post = escape(comment["post_id"] or comment["source_post_id"] or "Unavailable")
        if comment["post_id"] is None and comment["source_post_id"]:
            post += ' <span class="muted">(unresolved)</span>'
        platform = escape(comment["platform"] or "")
        if platform:
            post = f"{post} · {platform}"
        articles.append(f"""
            <article class="review-card" data-product="{product_id}">
              <header>
                <h3><code>{comment_id}</code></h3>
                <span class="review-sentiment">{escape(comment["sentiment"].capitalize())}</span>
              </header>
              <blockquote>{escape(comment["comment_text"])}</blockquote>
              <dl class="context">
                <div><dt>Product</dt><dd>{product}</dd></div>
                <div><dt>Campaign</dt><dd>{campaign}</dd></div>
                <div><dt>Post</dt><dd>{post}</dd></div>
              </dl>
              <p class="reason"><strong>Flag reason</strong> {escape(comment["reason"])}</p>
            </article>
        """)
    return "\n".join(articles)


def write_report(database, path):
    products, campaigns, comments, fda_rows = load_report_data(database)
    flagged = [comment for comment in comments if comment["side_effect_flag"]]
    product_options = [
        f'<option value="{escape(row["product_id"], quote=True)}">{escape(row["product_name"])}</option>'
        for row in products
    ]
    if any(row["product_id"] is None for row in flagged):
        product_options.append('<option value="unresolved">Unresolved product</option>')

    template = Template((PROJECT / "report_template.html").read_text(encoding="utf-8"))
    html = template.substitute(
        comment_total=f"{len(comments):,}",
        classified_total=f'{sum(row["sentiment"] is not None for row in comments):,}',
        review_total=f"{len(flagged):,}",
        missing_total=f'{sum(row["post_id"] is None for row in comments):,}',
        sentiment_rows=sentiment_rows(campaigns, comments),
        product_cards=product_cards(products, flagged, fda_rows),
        product_options="\n".join(product_options),
        review_cards=review_list(flagged),
        empty_review="" if not flagged else "hidden",
    )

    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False
        ) as stream:
            temporary = Path(stream.name)
            stream.write(html)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    print(f"Report saved to {path} | {len(flagged):,} comments flagged")


def main():
    parser = argparse.ArgumentParser(description="Generate the local campaign insights report.")
    parser.add_argument("--db", type=Path, default=PROJECT / "campaign_insights.sqlite3")
    parser.add_argument("--output", type=Path, default=PROJECT / "output" / "report.html")
    args = parser.parse_args()
    try:
        write_report(args.db, args.output)
    except (OSError, sqlite3.Error, ValueError) as error:
        parser.exit(1, f"Report failed. {error}\n")


if __name__ == "__main__":
    main()
