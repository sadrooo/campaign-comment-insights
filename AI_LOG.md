# AI usage log

I used AI tools throughout this project. This file states what each tool did,
what I did, and the mistakes I had to catch.

## Tools

**ChatGPT** — the design and most of the code: the SQLite schema, the
importer and its cleaning rules, the first classification prompt, the Ollama
client, the openFDA enrichment, the HTML report and the pipeline structure.

**Claude** — a review pass once the pipeline was working. It read the code and
the exported CSV against the supplied data, found the missed side effects and
the instability described below, and wrote `safety_screen.py`,
`test_safety_screen.py`, `evaluate_labelled_sample.py` and the current
`main.py`.

## What I did

I ran every stage on my own machine against the supplied deliveries and
checked the real results rather than accepting the summaries: the import
counts across both deliveries and a replay, the live openFDA lookups, the full
classification run, the exported CSV and the report.

I read comments from the data myself and formed my own view of their topic and
sentiment, which is how several of the disagreements in the labelled-sample
evaluation became visible to me rather than staying a number.

I decided which suggestions to adopt. The clearest case is the side-effect
rule: once it was shown that the model missed reports and gave different
results across runs, I chose to put a deterministic screen beside it rather
than keep tuning the prompt, and to accept the extra false alarms that come
with it.

Where a suggestion was wrong, I did not commit it. The cases below are the
ones worth recording.

## 1. The model missed 21 side effects, and the first fix hid the problem

After the first full run I compared the output with `labelled_sample.csv`, the
agreement looked good, and I treated the classification as done.

A review pass over the full 3,464-row output — rather than only the 20 labelled
rows — found **21 comments describing a bodily reaction that were not
flagged**, including:

- `Von Gastrelle hatte ich tagelang Verstopfung` — the same sentence
  `labelled_sample.csv` labels as a side effect
- `Ich bin am nächsten Morgen total benommen`
- `meine Oma hat es auch genommen und war am nächsten Tag total verwirrt`
- `die Haut wo ich sie 6 Wochen benutzt habe sieht jetzt dünner aus`

The earlier repair made this worse rather than better. To fix the one case the
labelled sample exposed, two hand-written regular expressions had been added
that matched almost exactly the wording of those two example sentences. The
score on the sample rose to 19/19 while the other 21 comments stayed missed.
The fix was tuned against the measurement, not against the problem.

**How it surfaced:** by no longer treating 20 labelled rows as evidence and
searching the whole output for symptom vocabulary instead.

**What changed:** the two patterns were replaced by `safety_screen.py`, a
German and English vocabulary of bodily reactions matched on word stems and
ORed with the model's flag, so it can only add review items.
`test_safety_screen.py` pins the 16 worst cases.

## 2. The same sentence was flagged for five comments and missed for two

`Von Gastrelle hatte ich tagelang Verstopfung` occurs seven times with
different filler around it (`Krass.`, `Danke!`, an emoji). The model flagged
five and missed two.

A later full re-run made it plainer: same prompt, same model, same data, and
the model flagged **303** comments where the earlier run had flagged **159**.

**How it surfaced:** grouping the output by comment text and looking for groups
where the flag was not unanimous, then comparing the totals of two runs.

**What changed:** nothing in the prompt — this is not a wording problem. It is
why the safety decision now has a deterministic second judge that filler words
and sampling cannot move, and why the README ties its counts to one specific
run instead of presenting them as properties of the pipeline.

## 3. 366 results copied a sample sentence from the prompt into `reason`

An earlier prompt described the `reason` field with a sample sentence. 366
stored results contained that sentence verbatim instead of a reason grounded in
the comment.

**How it surfaced:** reading a sample of the exported CSV instead of only the
summary counts.

**What changed:** the prompt now describes the output fields in prose, the
validator rejects the placeholder, and those rows are treated as pending so
only they are re-classified.

## Smaller corrections

- The first comparison of the two deliveries took the first occurrence of each
  comment ID and reported 29 edited comments. Delivery 2 contains **both**
  versions of `CM000276`, so row order was deciding the winner. The importer
  compares `edited_at`, and the correct figure is 30.
- Joining campaigns to products as written left `C07` with no product. The
  campaign name "Exam Season Sleep" made the `P1 → P01` typo clear.
- Running `python3 main.py data/delivery_2` first on a fresh database failed
  with `FOREIGN KEY constraint failed`, because delivery 2's posts belong to
  campaigns that exist only in delivery 1. This is documented in the README as
  an ordering requirement, with the proper fix listed under *What I would do
  next*.

## Note on the labelled sample

The 20 labelled rows guided both the prompt wording and the keyword
vocabulary. Any agreement number measured on them is therefore optimistic by
construction, and `evaluate_labelled_sample.py` prints that caveat with its
results. It is a regression check, not an accuracy estimate.
