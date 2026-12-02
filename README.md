# Campaign Comment Insights

This take-home project for the WEFRA LIFE Innovation Hub imports German and
English campaign comments into SQLite, flags possible side effects for human
review, and generates a local web report.

The completed run classified **3,464 comments** and flagged **159** for human
review. See the [classification CSV](output/classified_comments.csv) and
[HTML report](output/report.html). Download the HTML report and open it in a
browser to use the review filters.

## Run the complete pipeline

The supplied `data/delivery_1` and `data/delivery_2` folders contain the source
CSV exports. Run the commands from the repository root with Python and
Ollama running locally. An internet connection is needed for the first
openFDA lookups and model download. The pipeline uses only Python's standard
library and was tested with Python 3.12 and 3.13.

```bash
ollama pull qwen3:4b-instruct-2507-q4_K_M
python3 pipeline.py data/delivery_1
python3 pipeline.py data/delivery_2
```

Each command imports one delivery, fills missing openFDA lookups, classifies
new or edited comments, and refreshes the report. It writes the following files.

- `output/classified_comments.csv` contains the five requested classification columns.
- `output/report.html` is the dashboard. Open it in your browser.

Run the same delivery again to verify that no additional comments or model
calls are needed. The command accepts `--db` and `--output-dir` to keep an
experiment in a separate location. If an API request or model response fails,
the terminal reports it and retains the completed work for the next run.

## Run the SQLite import

Use Python 3 with the built-in SQLite module. Place the supplied `data` folder
next to `main.py` and run each command from the project directory.

```bash
python3 main.py data/delivery_1
python3 main.py data/delivery_2
python3 main.py data/delivery_2
```

Each command imports one delivery into `campaign_insights.sqlite3`. Both
deliveries use the same database. A delivery can contain only the tables that
received records. For example, delivery 2 uses the product catalog already
stored by delivery 1. Pass `--db path/to/run.sqlite3` to use a separate database
for an experiment.

| Run | New comments | Text updates | Comments stored | Missing post |
|---|---:|---:|---:|---:|
| Delivery 1 | 3,030 | 0 | 3,030 | 25 |
| Delivery 2 | 434 | 30 | 3,464 | 29 |
| Delivery 2 again | 0 | 0 | 3,464 | 29 |

These counts were verified with the supplied files. Replaying delivery 1 after
delivery 2 also preserves the 30 edited versions.

## Database design

```mermaid
erDiagram
    PRODUCTS ||--o{ CAMPAIGNS : contains
    CAMPAIGNS ||--o{ POSTS : contains
    POSTS |o--o{ COMMENTS : links
    COMMENTS ||--o| COMMENT_CLASSIFICATIONS : has
    PRODUCTS ||--o| OPENFDA_LOOKUPS : has
    OPENFDA_LOOKUPS ||--o{ OPENFDA_REACTIONS : contains
```

Each source table uses its source identifier as its primary key. For example,
`comment_id` identifies the same comment across deliveries. In the first
delivery, comment `CM000517` links to post `PO0020`, campaign `C06` and the
product `P03` (Dermolyx).

### Comments with a missing post

The importer retains each comment and its source identifier in `source_post_id`.
The foreign key `post_id` is null until a matching post is present. This keeps
the text available for screening, even if the product is unknown. A later
delivery containing that post can resolve the link. For example, `CM000276` is
stored with its original post ID `PO9682` and the newer comment text mentioning
nausea.

## Data cleaning decisions

| Observation | Decision and reason |
|---|---|
| Some identifiers appear more than once. | Each ID gets one row. An exact duplicate collapses and a comment with the latest `edited_at` takes precedence. The program reports conflicting text with the same edit time as an input error, so the conflict can be investigated. |
| Delivery 2 includes both versions of `CM000276`. | Compare edit timestamps instead of trusting CSV row order. This also protects an edited comment when an older delivery is replayed. |
| Campaign `C07` refers to `P1`. The catalog lists the sleep aid as `P01`. | Apply a correction specifically for `C07`. The campaign name, “Exam Season Sleep”, supports this interpretation. |
| Platform values include `FB`, `Insta` and `YT`. | Normalize platform aliases so reports group the same service together. |
| Dates arrive in ISO, German and US formats and as Unix timestamps. | Store an ISO representation. For timestamps with no zone in the source, this importer assumes UTC so comparisons are consistent. |
| Numeric fields contain German grouping separators or empty values. | Parse `25.000` as `25000` and store a missing count as null. |
| Some comments contain HTML entities, surrounding whitespace or empty text. | Retain the source text, decode HTML entities and trim the copy intended for analysis. Keep empty comments in the database with their source IDs. |

The importer validates file headers and uses a transaction for the database
changes in a delivery. A failed import can be retried after correcting the
input.

## Results from the supplied deliveries

The first complete run on macOS exported **3,464 comments**, flagged **150**
for human review, and retained **29 comments with an unresolved post**. The
dashboard showed 40 flagged comments for Calmeryn Night, 49 for Gastrelle
and 59 for Dermolyx. Two flagged comments had an unresolved product.

After both deliveries were processed, replaying delivery 2 reported **0 new
comments, 0 text updates and 0 model calls**. It regenerated the dashboard and
the CSV with 3,464 rows using the stored classifications. The three openFDA
lookups were also reused.

The subsequent quality check found reasons that needed repair. On macOS, the
repair run processed 366 invalid reasons with 187 model calls and 179
identical-text reuses. The refreshed report shows 41 flagged comments for
Calmeryn Night, 57 for Gastrelle, 59 for Dermolyx and 2 with an unresolved
product. I rebuilt the CSV and HTML from the saved results with zero model
calls and verified that both files matched byte for byte.

## Import openFDA reported terms

After importing the product catalog, run the enrichment from the project directory.

```bash
python3 enrich_openfda.py
```

The script queries the openFDA Drug Adverse Event API for the five most
reported terms per ingredient. It removes the trailing strength from the
query name and expands `HCl` to `HYDROCHLORIDE`. The catalog value, query
name, source URL, and retrieval time are stored for each product. The term
and report count are stored as returned by the API. A successful refresh
replaces that product's previous list in one transaction. A failed refresh
reports the error and retains the most recent successful counts.

The counts summarize terms in reports that mention the ingredient. Individual
reports can list several drugs and several reactions. Some terms describe
use or effectiveness, such as `OFF LABEL USE` and `DRUG INEFFECTIVE`.
[openFDA Drug Adverse Event API](https://open.fda.gov/apis/drug/event/)

On macOS, the Python.org installer includes a certificate setup command.
Complete that step if Python cannot verify the HTTPS certificate.
[Python for macOS installation](https://docs.python.org/3.13/using/mac.html#installation-steps)

## Classify comments locally

Install and start Ollama. On macOS, download the app and move it to
Applications. The model download is about 2.5 GB.
[Ollama installation for macOS](https://docs.ollama.com/macos)

```bash
ollama pull qwen3:4b-instruct-2507-q4_K_M
python3 classify_comments.py --comment-id CM000517
python3 classify_comments.py
```

The first classification command reads one comment from SQLite, requests a
structured result from the local Ollama server, and stores the result. If
delivery 2 is loaded, the sample includes the edited rash report and should
have the topic `side_effect` with `side_effect_flag` set to true.

The final command processes all comments awaiting classification. Results
contain the classified text, model name and prompt fingerprint alongside the
requested fields. The program queues new IDs and changed text, and it reuses
a matching model result for identical normalized text. It writes one row per
comment. A repeat run on a fully classified delivery reports zero model calls.

The prompt prioritizes possible side effects for human review. If the model
sets either the side-effect topic or flag, the program sets both. It validates
the four response fields and commits each result as it is saved. If a
classification fails, the terminal shows the comment ID. Running the command
again resumes from pending comments.

There is a second screening rule for a reported symptom afterward with a
tentative alternative cause. This rule can add a review flag to the output
while preserving the original model response in SQLite. The dashboard and
CSV apply the same rule.

When every comment has a current result, the batch command exports
`output/classified_comments.csv`. The output has the five requested columns
and lowercase boolean values. Model performance varies with local hardware.
[Ollama structured responses](https://docs.ollama.com/capabilities/structured-outputs)

## Open or refresh the report

The report shows sentiment and pending counts per campaign. Product cards
display flagged-comment counts alongside the source's reported terms. The
review queue includes comment text, the model's reason, and the product,
campaign and post when available. Use the product selector or search for a
comment ID or phrase.

Run this command to generate the report from an existing database while
classification is underway or after using the individual stages.

```bash
python3 report.py
```

Open `output/report.html` in a browser. The report uses only classifications
that match the current comment text. Unresolved posts keep their source IDs
in the review queue. The report identifies pending classification and
ingredient lookups during a partial run.

## Labelled sample evaluation

I compared the initial and final outputs with the supplied
[labelled_sample.csv](labelled_sample.csv) on 19 matching current comment
texts. The text of `CM001235` differed from the labelled version, so that row
was excluded.

| Label | Initial agreement out of 19 | Final agreement out of 19 |
|---|---:|---:|
| Topic | 13 | 16 |
| Sentiment | 14 | 16 |
| Side-effect flag | 18 | 19 |

The model flagged 2 of the 3 positive reference examples and gave 0 false
alarms among the 16 negative examples. It missed `CM001873`, where the
commenter described feeling sick afterward and guessed that pizza was the
cause. The label is for potential human review, so the tentative alternative
cause is compatible with flagging. I clarified this in the prompt and added
the second screening rule for this kind of wording in English and German.

The audit also found 366 results whose reason copied a placeholder sentence
from the initial prompt. The revised pipeline treats these rows as pending
and reuses the other valid results. Repeated copies of unrelated promotional
comments accounted for some topic disagreements in the initial run. The
final output flags all 3 positive reference examples, with 0 false alarms
on the 16 negative examples. These examples guided the changes and serve as
a regression check.

With more time, I would evaluate a larger, independently reviewed sample of
German and English comments covering informal symptoms, mixed sentiment and
context that arrives in later deliveries.
