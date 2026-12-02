# AI usage log

## Initial planning

I used ChatGPT to review the case brief, identify the input files, draft a
request for the CSVs, and prepare the initial project files.

## SQLite ingestion

ChatGPT helped draft the schema and the importer. The import was verified
against both supplied deliveries, replays in both orders, and SQLite queries for
the edited comment and its missing post.

## Comment classification

ChatGPT helped draft the classification prompt and implement the local Ollama
client. The SQLite resume logic, JSON validation and CSV export were exercised
with controlled model responses. On my Mac, a run against a fresh database
made one model call and classified the edited version of `CM000517` as
`side_effect` with the flag set to true.

## Report and pipeline

ChatGPT helped combine the existing stages into one command and draft the
local HTML report. The integration checks used the supplied deliveries and
controlled API responses to verify replays, current-text matching and the
unresolved-post review entry.

On my Mac, I fetched the openFDA terms for all three products, ran the local
model on all 3,464 comments and generated the report with 150 comments flagged
for review. I then ran the delivery 2 pipeline again. It reported zero new
comments, zero text updates, zero model calls and three reused openFDA lookups.

Comparing the saved outputs with the supplied labels uncovered a missed
symptom that the writer said was probably caused by food. I also found 366
rows where the model copied a sample sentence into the reason field. The
prompt now describes the output fields in prose and includes an example of
symptoms with an uncertain cause. The pipeline queues only the invalid
reason rows for repair and applies a shared review rule to the outputs.

The repair run on my Mac processed the 366 pending results with 187 model
calls and 179 identical-text reuses. It exported 3,464 classifications and
regenerated the report with 159 comments flagged for review.

## Corrections

1. The first AI-assisted comparison took the first occurrence of each comment
   ID and counted 29 edited comments. Inspecting the two rows for `CM000276`
   showed that both its original and edited versions are in delivery 2. The
   importer now compares `edited_at` and detects 30 text changes.
2. The initial data exploration joined campaign and product IDs as written,
   which left campaign `C07` without a product. Checking the campaign name
   against the product catalog revealed the likely `P1` to `P01` correction.
   The importer applies the correction only to `C07`, and the joined result
   was verified in SQLite.
3. The first AI-assisted Python request assumed that the Python installation
   could verify HTTPS after the browser request worked. The terminal returned
   `SSLCertVerificationError`. I ran the Python.org certificate setup command
   and repeated the same request. Python then printed five live openFDA counts.
