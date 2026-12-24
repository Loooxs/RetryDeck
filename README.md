# RetryDeck

Turn missed questions into a timed daily review.

## Try it locally

Use Python 3.10 or newer from this folder. No dependencies, accounts or network access are required. Use python3 or py if your system needs it.

```sh
python retrydeck.py example.csv --today 2026-12-23 --budget 20
python retrydeck.py example.csv --today 2026-12-23 --json
python retrydeck.py --help
```

On December 23 the first command schedules M1 and B1 for 17 minutes.
The line beneath the plan shows `3 minutes remaining` from the 20-minute
budget. C1 needs ten minutes and is deferred. P1 is due tomorrow.
If nothing fits, the full budget remains. JSON and Markdown are unchanged.

Use `--subject` to give selected subjects the full time budget. Repeat it to
include more subjects. Names match exactly, including case. Repeating a name
has no effect. Unselected questions never appear in the deferred list.

```sh
python retrydeck.py example.csv --today 2026-12-23 --budget 20 --subject Chemistry
python retrydeck.py example.csv --today 2026-12-23 --budget 20 --subject Chemistry --subject Biology
```

Chemistry alone schedules C1 for 10 minutes. Adding Biology schedules B1 too,
for 15 minutes total. If no subject matches, the plan and deferred list are empty.

Use `--count` to cap the number of scheduled questions alongside the time
budget. The cap must be a positive integer; omit it for no question limit.
Questions that do not fit the budget do not consume the cap, and all other
due questions in the selected subjects remain deferred.

```sh
python retrydeck.py example.csv --today 2026-12-23 --budget 20 --count 1
python retrydeck.py example.csv --today 2026-12-23 --budget 10 --count 1
```

The first command schedules M1 only; the second skips M1 (12 minutes) and
schedules C1 (10 minutes) instead.

## Preview tomorrow's reviews

```sh
python retrydeck.py example.csv --today 2026-12-23 --budget 20 --tomorrow
```

P1 appears in a separate section because it is due on December 24.
The preview includes only questions due exactly one day after `--today`.
It respects subject filters, sorts by lower streak then ascending ID, and
does not use today's budget or question limit. JSON and Markdown are unchanged.

## Check the backlog

```sh
python retrydeck.py example.csv --today 2026-12-23 --budget 20 --backlog
```

The plain-text plan ends with `Backlog: 27 minutes due`. M1 and B1 take
17 minutes together, and deferred C1 adds 10. P1 is due tomorrow.
The total follows `--subject` filters and counts each due question once,
even if `--budget` or `--count` keeps it out of the plan. JSON and Markdown
exports stay unchanged.

## Explain the review order

```sh
python retrydeck.py example.csv --today 2026-12-23 --budget 20 --explain
```

The most overdue question comes first. For ties, the lower streak comes
first, followed by ascending question ID. Here M1 is three days overdue
with a streak of 1. B1 is due today with a streak of 2.
The flag adds details to plain text only. JSON and Markdown stay unchanged.

## Print a checklist

Save the scheduled questions as Markdown and open the file in a Markdown
viewer to print it.

```sh
python retrydeck.py example.csv --today 2026-12-23 --budget 20 --markdown > review.md
```

Subjects appear in the order they first occur in the plan. This example
lists M1 under Analysis and B1 under Biology. It omits deferred C1 and
not-yet-due P1. Choose either `--markdown` or `--json` for a single run.

## More options

Use `--duplicates` to also list questions in the same subject that have the same
prompt. Case and extra spaces are ignored, but punctuation counts. It checks the
whole deck, not only cards that are due, and never changes your file. With
`--subject` it only checks those subjects. JSON output adds a `duplicates` key.

```sh
python retrydeck.py example.csv --today 2026-12-23 --duplicates
```

The example has no repeated prompts, so it prints `none`.

Use `--week` to also list cards by their next due date for seven days, starting
with `--today`. Overdue cards go on the first day. The list ignores the budget
and assumes no reviews happen, so each card appears at most once. With
`--subject` it only covers those subjects. JSON output adds a `week` key.

```sh
python retrydeck.py example.csv --today 2026-12-23 --week
```

M1, C1 and B1 are listed on December 23 and P1 on December 24.

Use `--intervals` to set your own spacing in days. The first number applies to a
streak of 0, the next to a streak of 1, and so on. Longer streaks keep using the
last number. The numbers must be positive and increasing.

```sh
python retrydeck.py example.csv --today 2026-12-23 --budget 20 --intervals 2,5
```

This waits 2 days after a miss and 5 days after any correct streak. It schedules
B1 and M1 for 17 minutes and defers C1.

Use `--due-minutes` to show total time for all due questions before the budget is applied.
It respects `--subject` and adds a `due_minutes` field with `--json`.

Use `--tags` to load topics from a separate CSV and `--tag` to pick them. Put one
tag on each row. A question can have several rows or none. This creates a small
tags file and plans the matching questions:

```sh
printf 'id,tag\nM1,proof\nM1,exam\nC1,exam\n' > tags.csv
python retrydeck.py example.csv --today 2026-12-23 --budget 25 --tags tags.csv --tag proof --tag exam
```

This schedules M1 once and C1, for 22 minutes total. Repeat `--tag` to include
questions with any of the tags. Names match exactly, including case. Questions
without a chosen tag are left out of the plan and the deferred list. With
`--subject`, a question must match both. An ID that is not in the deck is an error.

## Record your results

After practice, list each question you tried as `correct` or `missed`. Save this
as `results.csv`:

```csv
id,result
M1,correct
B1,missed
```

Then write an updated copy of your questions:

```sh
python retrydeck.py example.csv --today 2026-12-23 --results results.csv --output updated.csv
```

In `updated.csv`, M1 goes from streak 1 to 2 and B1 goes from 2 to 0. Both now
have 2026-12-23 as their review date. C1 and P1 stay the same. The command also
prints the plan for the updated questions, so only C1 is still due.

The original file is never changed. `--output` must be a new file. Unknown IDs,
repeated IDs and any other result are errors, and nothing is written.

## Take breaks

Use `--break-after N` to add a break once you have worked at least N minutes.
Breaks last 5 minutes unless you set `--break-minutes`.

```sh
python retrydeck.py example.csv --today 2026-12-23 --budget 40 --break-after 10 --break-minutes 5
```

This plans M1, C1 and B1 with a break between each, for 37 minutes. Breaks count toward the budget
and the total. A break is only added when another question fits after it, so the
plan never ends with one. Questions are not split, so work can run past N before
the break. In JSON, the question after a break has a `break_before` field with
the break length.

## Review with hints

Save your hints as `hints.csv`, with one row per question:

```csv
id,hint
M1,Use the definition with epsilon equal to 1
```

Then step through the plan one question at a time:

```sh
python retrydeck.py example.csv --today 2026-12-23 --budget 20 --interactive --hints hints.csv
```

Type `hint` to see the hint, `next` to move on or `quit` to stop. Hints stay
hidden until you ask. Leave out questions that have no hint. B1 has none here,
so asking for one says so. Unknown and repeated IDs are errors. `--interactive`
also works without a hints file, but not with `--json` or `--markdown`.

## Balance subjects

Use `--round-robin` to take turns between subjects:

```sh
python retrydeck.py example.csv --today 2026-12-23 --budget 20 --round-robin
```

Each round takes one card from every subject that still has cards due. The
subject with the most urgent card goes first. Cards within a subject keep
their usual order. If a card does not fit, the next card in that subject that
fits takes its turn. The example has one card per subject, so its plan does not
change. The flag matters when one subject has several cards due.

## Plan for an exam

Use `--exam` to spread one pass over all your cards across the days before an
exam:

```sh
python retrydeck.py example.csv --today 2026-12-23 --budget 20 --exam 2026-12-25
```

This puts M1 and B1 on December 23 and C1 and P1 on December 24. Every card is
included, even if it is not due yet. `--budget` applies to each day, and nothing
is planned on exam day. `--subject`, `--tag` and
`--intervals` still work. Other planning and display options are errors.

The most urgent cards are placed first. Each one goes on the first day with
room. Cards that do not fit are listed at the end. When time is tight, a
different order could sometimes fit more cards.

## Resume a session

Use `--progress` to save a session and pick it up again later:

```sh
python retrydeck.py example.csv --today 2026-12-23 --budget 20 --progress session.json
python retrydeck.py example.csv --today 2026-12-23 --progress session.json --done M1
```

The first command saves the plan with M1 and B1. The second marks M1 as done and
shows only B1. Running it again without `--done` shows what is left. Repeat
`--done` to mark more than one card.

While the file exists, the saved plan is used, even on a later day. Changing
`--budget`, `--count` or `--subject` has no effect on it. Use a new file name to
start a new plan. The deck is checked each time. You get a warning if a prompt
in the plan changed or a card was removed. The file stays on your computer and
contains your prompts. It cannot be combined with `--break-after`.

## Fit more questions

Use `--maximize` to review as many questions as the budget allows:

```sh
python retrydeck.py example.csv --today 2026-12-23 --budget 15
python retrydeck.py example.csv --today 2026-12-23 --budget 15 --maximize
```

The first command schedules only M1 (12 minutes). The second schedules C1 and
B1 instead (15 minutes). If several plans have the same number of questions,
the one with the most total overdue days wins. Long questions can keep getting
skipped in this mode. It works with `--subject` and `--count`,
but not with `--break-after`.

## Bring your own data

Copy the header exactly and replace the example rows. Use UTF-8 CSV.

```csv
id,subject,prompt,reviewed,streak,minutes
M1,Analysis,Prove a convergent sequence is bounded,2026-12-17,1,12
C1,Chemistry,Draw both chair conformations of methylcyclohexane,2026-12-21,0,10
B1,Biology,Explain why replication needs a primer,2026-12-16,2,5
P1,Physics,Derive the constant acceleration equations,2026-12-21,1,8
```

Give each question a unique ID. Record its last attempt as YYYY-MM-DD, consecutive correct attempts as streak and estimated whole minutes. After practice, use `--results` or edit a personal copy to update the date and increment the streak on a correct answer or reset it to zero on a miss. Review intervals are 1, 3, 7, 14 and then 30 days for streaks 0 through 4 and higher. Change them with `--intervals`. They are only a planning heuristic. The tool sorts by days overdue, then lower streak, then ID. It skips tasks that do not fit. Without flags it uses the local date and 25 minutes.

### Find a bad row

Errors in the data name the record, and the column when one value is at fault.
Records count from 1 after the header, so a prompt that spans several lines is
still one record. Error messages leave out prompts. This command fails on purpose,
because C1 was reviewed after the chosen date:

```sh
python retrydeck.py example.csv --today 2026-12-17
```

```text
retrydeck.py: error: record 2, column reviewed: date is after 2026-12-17
```

## Contribute

Browse [20 improvement ideas](ISSUES.md) and the [contribution guide](CONTRIBUTING.md). Run `python -m unittest -v` before submitting changes.

[MIT license](LICENSE)
