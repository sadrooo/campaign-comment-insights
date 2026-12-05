# Campaign Comment Insights

A re-runnable pipeline for the WEFRA LIFE Innovation Hub case study. It loads
messy CSV exports of German and English campaign comments into SQLite, cleans
them, enriches the products with openFDA reaction counts, classifies each
comment with an LLM, and builds a local web report with a human-review queue.

**Result on the supplied data:** 3,464 comments, **372 flagged for human
review** — 303 by the model and 69 added by a deterministic keyword screen that
runs beside it. Every known side-effect comment in the data is flagged.
See [output/classified_comments.csv](output/classified_comments.csv) and
[output/report.html](output/report.html) (download the HTML and open it in a
browser to use the filters).

## Setup and running

Python 3.12 or 3.13, standard library only. The LLM runs locally through
Ollama; an internet connection is needed the first time for the openFDA
lookups and the model download (about 2.5 GB).
[Ollama installation](https://docs.ollama.com/macos)

```bash
ollama pull qwen3:4b-instruct-2507-q4_K_M
python3 main.py data/delivery_1
python3 main.py data/delivery_2
```

One command processes one delivery folder end to end: import and clean,
fill missing openFDA lookups, classify new or edited comments, write
`output/classified_comments.csv` and `output/report.html`. Future deliveries
in the same format work the same way.

Run a delivery again to confirm nothing is duplicated and the model is not
called a second time.

> **Deliveries must be applied in order.** `data/delivery_2` contains posts
> whose campaigns (`C06`, `C08`) and products live in `data/delivery_1`.
> Running delivery 2 against an empty database therefore fails with
> `FOREIGN KEY constraint failed`. This is honest referential integrity
> rather than silent data loss, but the error message is unhelpful — see
> *What I would do next*.

Options: `--db` and `--output-dir` keep an experiment separate;
`--import-only` stops after the import stage, which is useful for inspecting
the cleaning without calling the model.

```bash
python3 main.py data/delivery_1 --import-only
```

Individual stages can also be run on their own: `enrich_openfda.py`,
`classify_comments.py` (`--comment-id` classifies a single comment) and
`report.py`.

Checks:

```bash
python3 test_safety_screen.py          # 26/26 checks passed
python3 evaluate_labelled_sample.py    # Bonus A, see below
```

On macOS, if Python cannot verify the HTTPS certificate for openFDA, run the
certificate command that ships with the Python.org installer.
[Python for macOS installation](https://docs.python.org/3.13/using/mac.html#installation-steps)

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

Each source table keeps its source identifier as its primary key, so
`comment_id` identifies the same comment across deliveries.

Two design decisions carry most of the weight:

**Raw text and analysis text are separate.** `comments.original_text` holds the
export exactly as received; `comments.comment_text` is the decoded, trimmed
copy used for analysis. In a pharma context it has to stay possible to show
what the commenter actually wrote.

**Model output lives in its own table.** `comment_classifications` stores the
result together with the exact text it was produced from, the model name and a
hash of the prompt. The pipeline classifies a comment when it has no row or
when the stored text no longer matches, which is what keeps a re-run from
calling the model again while still catching edits.

### Comments whose post does not exist

25 comments in delivery 1 and 29 in the full dataset point to post IDs such as
`PO9682` that are in no delivery.

**They are kept, not dropped.** `source_post_id` stores the ID as received and
the `post_id` foreign key stays null until a matching post arrives. The brief
says a missed side effect is worse than a false alarm, and an orphaned comment
can describe one just as easily as any other. Dropping them would silently
remove text that a human may need to read. They are classified like every
other comment and appear in the review queue labelled as unresolved; they are
left out of per-product counts, because their product genuinely is unknown. If
a later delivery contains the missing post, the next run links them
automatically.

## Data cleaning

| Found | Done, and why |
|---|---|
| 75 duplicate comment rows in delivery 1, 11 repeated IDs inside delivery 2, one duplicate post, campaign `C05` listed twice | One row per ID. Identical rows collapse; for conflicting rows the later `edited_at` wins. Conflicting text with the *same* edit time is reported as an input error rather than resolved by guessing. |
| Delivery 2 contains both the old and the new version of `CM000276` | Compare `edited_at` instead of trusting row order. This also protects the edited version when an earlier delivery is replayed. |
| 30 comments were edited between deliveries; some edits **add** a symptom ("— EDIT: I was nauseous all night after the second tablet") | Changed text is re-classified. Matching on ID alone would have kept the harmless original and lost a real side-effect report. |
| Campaign `C07` refers to product `P1`; the catalog has `P01` | Corrected for `C07` specifically. The campaign name "Exam Season Sleep" matches the sleep aid. A general rule would be better — see *What I would do next*. |
| Platform written as `FB`, `facebook`, `Insta`, `IG`, `YT`, `tiktok` | Normalised to four canonical names so reports group correctly. |
| Six date formats: ISO, ISO with `Z`, German `01.12.2025`, US `MM/DD/YYYY hh:mm AM/PM`, and Unix timestamps | All stored as ISO 8601. Timestamps without a zone are assumed UTC and `MM/DD/YYYY` is read as US order; both are assumptions, recorded here because the export does not state them. |
| Budget `25.000` (German thousands separator), empty numeric fields | Parsed as 25000; missing counts stored as null. |
| HTML entities (`&lt;3`) and surrounding whitespace in 143 comments | Decoded and trimmed in `comment_text`; `original_text` untouched. |
| 38 comments are empty or hold the literal string `NULL` | Kept with their IDs so no comment disappears, and classified as `other`. Known weakness: they should be marked and skipped instead of sent to the model — see *What I would do next*. |
| 3 comments are double-encoded (`fÃ¼r Babys`, `verÃ¤ndert`) | **Not yet fixed.** Found during review, left in to be honest about it; the repair is a `latin-1` round-trip. |

The importer validates CSV headers and writes each delivery inside one
transaction, so a failed import leaves the database unchanged.

## The side-effect rule

The brief is explicit: a false alarm is acceptable, a miss is not. A 4B model
running locally is not reliable enough to carry that rule alone. Two things
showed up in testing:

1. **It missed real reports.** In the first full run, 21 comments describing a
   bodily reaction were not flagged, including `Von Gastrelle hatte ich
   tagelang Verstopfung` — a sentence that the supplied `labelled_sample.csv`
   labels as a side effect.
2. **It was not stable.** That same sentence was flagged for five comment IDs
   and missed for two. The only difference between them was the filler at the
   start and end (`Krass.`, `Danke!`, an emoji).

So the pipeline uses two independent judges:

```
final_flag = model_flag OR keyword_screen_flag
```

`safety_screen.py` matches a German and English vocabulary of bodily
reactions — nausea, dizziness, drowsiness, confusion, constipation, diarrhoea,
rash, swelling, burning, tingling, skin thinning, palpitations and more — on
word stems, so surrounding filler cannot change the outcome.

Two properties follow, and both are deliberate:

* **The screen can only add.** It never clears a flag the model set, so adding
  it cannot introduce a miss.
* **Negation only limits what the screen adds.** Comments such as
  `Null Nebenwirkungen, morgens auch nicht müde` or `was worried about feeling
  groggy but nothing like that` name a symptom in order to deny it. 21 such
  comments are kept out of the queue. None of them had been flagged by the
  model, so nothing was removed. A negated comment that the model flags anyway
  stays flagged.

`test_safety_screen.py` locks this in: 16 comments that must always be flagged
(the ones the model missed) and 10 that the negation list must keep out.

### What the screen costs

Of the 69 comments it adds, roughly 40 are one template —
`Hilft 20 Minuten, dann brennt es wieder` — where the burning is the heartburn
returning, not a reaction. The screen cannot know which product a comment
belongs to, and for a cortisone cream burning *is* a classic side effect, so it
flags the word. A reviewer clears those in seconds. About 10 more ask whether
the product can be taken alongside blood-pressure medication; those are drug
interaction questions and arguably belong in the queue.

372 of 3,464 comments is 11% — a queue a human team can actually work through.

## Results

| | |
|---|---:|
| Comments stored | 3,464 |
| Flagged for review | 372 |
| &nbsp;&nbsp;by the model | 303 |
| &nbsp;&nbsp;added by the screen | 69 |
| Comments with an unresolved post | 29 |
| Topic/flag inconsistencies | 0 |

Topics: effect 1,330 · other 621 · price_availability 496 · usage_question 415
· side_effect 372 · spam 230.

Idempotency, verified on the supplied files:

| Run | New | Text updates | Stored | Unresolved post |
|---|---:|---:|---:|---:|
| Delivery 1 | 3,030 | 0 | 3,030 | 25 |
| Delivery 2 | 434 | 30 | 3,464 | 29 |
| Delivery 2 again | 0 | 0 | 3,464 | 29 |

The third run makes zero model calls and reuses the three stored openFDA
lookups.

**The model's output varies between runs.** An earlier full run on the same
data flagged 159 comments; this one flagged 303. The prompt and the model were
unchanged. That variance is the strongest argument for the deterministic
screen, and it is why the counts above are tied to this run rather than
presented as properties of the pipeline.

## openFDA enrichment

`enrich_openfda.py` asks the Drug Adverse Event API to count reaction terms per
active ingredient, rather than downloading reports. It strips the trailing
strength from the catalog value and expands `HCl`, so
`Diphenhydramine HCl 50 mg` is queried as `DIPHENHYDRAMINE HYDROCHLORIDE`. The
catalog value, query name, source URL and retrieval time are stored alongside
the counts; a successful refresh replaces a product's list in one transaction,
and a failure keeps the last good data.

Caveat shown in the report: these counts are **not** comparable to the flag
counts next to them. A single report can list several drugs and several
reactions, and some of the most frequent terms (`OFF LABEL USE`,
`DRUG INEFFECTIVE`) are not clinical reactions at all.
[openFDA Drug Adverse Event API](https://open.fda.gov/apis/drug/event/)

## Bonus A — checking the model against the labelled sample

```bash
python3 evaluate_labelled_sample.py
```

19 of the 20 labelled rows could be compared. `CM001235` is skipped because a
later delivery edited its text, so the stored comment is no longer the one that
was labelled.

| | Agreement |
|---|---:|
| topic | 18/19 |
| sentiment | 17/19 |
| side_effect_flag | **19/19** |

All 3 side effects in the sample are flagged, with 0 false alarms on the 16
negatives.

The three disagreements are informative rather than alarming:

* `CM001577` "wer hat die Werbung gemacht? Musik ist super" — labelled
  positive, called neutral. Praise for the ad, not the product.
* `CM001873` "Felt a bit sick afterwards but probably the pizza" — labelled
  negative, called positive. The flag is correct; the sentiment is not. The
  comment praises the taste and then reports a symptom, and the model followed
  the louder half.
* `CM000231` "Beste Creme für meine trockenen juckenden Hände" — labelled
  `effect`, called `price_availability`. A plain mistake; there is no mention
  of price. A 4B model produces this kind of error, which is the reason the
  safety-critical decision does not rest on it alone.

**This is a regression check, not an accuracy estimate.** 20 rows carry a wide
margin of error, and these same rows guided the prompt wording and the keyword
vocabulary. A number tuned on the set it is measured against is optimistic by
construction. The honest claim is narrower: the pipeline no longer fails on the
cases it is known to have failed on.

## What I would do next

**The side-effect rule**

1. **A stronger model for the safety decision**, or a second pass over every
   comment the model put in `effect` or `other` that contains a symptom word.
   Gemini's free tier would make this a configuration change.
2. **Per-product review priority.** Burning is expected noise for an antacid
   and a real signal for a cortisone cream. Knowing the product would let the
   queue be ordered by plausibility instead of flagging everything equally.
3. **A larger, independently labelled sample** — ideally labelled by someone
   who did not see the prompt — covering informal German symptom wording,
   third-person reports and mixed sentiment.
4. **Re-classify when the prompt changes.** `prompt_sha256` is stored but not
   compared, so editing the prompt leaves old results in place. A
   `--reclassify` flag should make that explicit rather than silent.

**Data integrity**

5. **Resolve posts the way comments are resolved.** A post whose campaign is
   unknown should be stored with a null `campaign_id` and linked when the
   campaign arrives, exactly as orphaned comments already work. Delivery order
   would stop mattering and the `FOREIGN KEY constraint failed` message would
   disappear. Until then, at least name the missing parent IDs in the error.
6. **Quarantine bad rows instead of failing the delivery.** One malformed row
   currently aborts the whole import. A `data_issues` table with the row, the
   problem and the action would let the rest of the delivery through, give the
   cleaning report a source of truth, and replace the hard-coded `P1 → P01`
   fix for `C07` with a general rule: zero-padding plus an existence check,
   with anything still unresolved quarantined rather than guessed.
7. **Mark empty and `NULL` comments** with a status so they are never sent to
   the model, and repair the three double-encoded comments.

**Running it for real**

8. **Notice when a delivery looks wrong.** Nothing currently watches the shape
   of a run. A delivery whose flag rate drops from 11% to 1%, or whose model
   calls all fail, finishes quietly with a report that looks fine. Storing
   per-run counts and comparing them with the previous run would turn that
   into a warning instead of a silent gap in the review queue.
