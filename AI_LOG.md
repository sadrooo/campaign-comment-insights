# AI usage log

## Which tools I used, and for what

**ChatGPT** — reviewing the brief, drafting the SQLite schema and the importer,
the first version of the classification prompt, the Ollama client, the HTML
report, and combining the stages into one pipeline.

**Claude** — reviewing the finished pipeline against the supplied data. It
read the code and the exported CSV, found the missed side effects described
below, and helped write `safety_screen.py`, `test_safety_screen.py`,
`evaluate_labelled_sample.py` and the single-entry-point `main.py`.

I ran, checked and understand every file in this repository. Where AI output
was wrong I corrected it; the three cases below are the ones that mattered.

## 1. The model missed 21 side effects, and the first fix only hid it

After the first full run I compared the output with `labelled_sample.csv` and
the agreement looked good, so I treated the classification as done. It was not.
Searching the whole 3,464-row output for symptom words instead of checking only
the 20 labelled rows turned up **21 comments describing a bodily reaction that
were not flagged**, among them:

- `Von Gastrelle hatte ich tagelang Verstopfung` — the same sentence
  `labelled_sample.csv` labels as a side effect
- `Ich bin am nächsten Morgen total benommen`
- `meine Oma hat es auch genommen und war am nächsten Tag total verwirrt`
- `die Haut wo ich sie 6 Wochen benutzt habe sieht jetzt dünner aus`

What made this worse was my own first repair. To fix the one case the labelled
sample exposed, I had added two hand-written regular expressions that matched
almost exactly the wording of those two example sentences. That raised the
score on the sample to 19/19 while the other 21 comments stayed missed. I had
tuned against the measurement, not against the problem.

**How I noticed:** by stopping trusting the 20-row sample as evidence and
searching the full output for symptom vocabulary instead.

**What I changed:** replaced the two patterns with `safety_screen.py`, a
German and English vocabulary of bodily reactions matched on word stems, ORed
with the model's flag so it can only add review items. `test_safety_screen.py`
now pins the 16 worst cases.

## 2. The same sentence was flagged for five comments and missed for two

While fixing the above I checked how often the identical sentence
`Von Gastrelle hatte ich tagelang Verstopfung` appears. It occurs seven times
with different surrounding filler (`Krass.`, `Danke!`, an emoji). The model
flagged five of them and missed two.

A later full re-run made this plainer: with the same prompt, the same model and
the same data, the model flagged **303** comments where an earlier run had
flagged **159**.

**How I noticed:** grouping the output by comment text and looking for groups
where the flag was not unanimous; then comparing the totals of two runs.

**What I changed:** nothing in the prompt — this is not a wording problem. It
is the reason the safety decision now has a deterministic second judge that
filler words and sampling cannot move. I also stopped describing any single
run's counts as a property of the pipeline.

## 3. 366 results copied a sample sentence from the prompt into `reason`

An earlier version of the prompt described the `reason` field with a sample
sentence. 366 stored results contained that sentence verbatim instead of a
reason grounded in the comment.

**How I noticed:** reading a sample of the exported CSV rather than only the
summary counts.

**What I changed:** the prompt now describes the output fields in prose, the
validator rejects the placeholder, and the pipeline treats those rows as
pending so only they are re-classified.

## Smaller corrections

- The first comparison of the two deliveries took the first occurrence of each
  comment ID and reported 29 edited comments. Delivery 2 contains **both**
  versions of `CM000276`, so row order was deciding the winner. The importer
  now compares `edited_at`, and the real figure is 30.
- The first data exploration joined campaigns to products as written, which
  left `C07` with no product. The campaign name "Exam Season Sleep" made the
  `P1 → P01` typo obvious.
- A suggestion to run `python3 main.py data/delivery_2` on a fresh database
  failed with `FOREIGN KEY constraint failed`, because delivery 2's posts
  belong to campaigns that only exist in delivery 1. Documented in the README
  as a known ordering requirement, with the proper fix listed under *What I
  would do next*.
