# Campaign Comment Insights

This take-home project for the WEFRA LIFE Innovation Hub will process CSV
exports of German and English campaign comments. It will store the data in
SQLite, flag possible side effects for human review, and present the results
on a simple web page.

## Planned workflow

1. Inspect both deliveries and document the data quality issues.
2. Load products, campaigns, posts, and comments into SQLite. Keep comments
   with a missing post available for analysis and human review.
3. Store openFDA reaction counts by active ingredient and analyze new or
   edited comments with a language model.
4. Show the campaign and product summaries and the review queue on a web
   page. Export the classifications to `output/classified_comments.csv`.

The next milestone is to inspect the CSV headers, identifiers, and changes
between deliveries.
