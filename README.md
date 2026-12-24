# RetryDeck

Turn missed questions into a timed daily review.

## Try it locally

Use Python 3.10 or newer from this folder. No dependencies, accounts or network access are required. Use python3 or py if your system needs it.

```sh
python retrydeck.py example.csv --today 2026-12-23 --budget 20
python retrydeck.py example.csv --today 2026-12-23 --json
python retrydeck.py --help
```

On December 23 the first command schedules M1 and B1 for 17 minutes. C1 needs ten minutes and is deferred. P1 is due tomorrow.

Use `--subject` to give selected subjects the full time budget. Repeat it to
include more subjects. Names match exactly, including case. Repeating a name
has no effect. Unselected questions never appear in the deferred list.

```sh
python retrydeck.py example.csv --today 2026-12-23 --budget 20 --subject Chemistry
python retrydeck.py example.csv --today 2026-12-23 --budget 20 --subject Chemistry --subject Biology
```

Chemistry alone schedules C1 for 10 minutes. Adding Biology schedules B1 too,
for 15 minutes total. If no subject matches, the plan and deferred list are empty.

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
also works without a hints file, but not with `--json`.

## Bring your own data

Copy the header exactly and replace the example rows. Use UTF-8 CSV.

```csv
id,subject,prompt,reviewed,streak,minutes
M1,Analysis,Prove a convergent sequence is bounded,2026-12-17,1,12
C1,Chemistry,Draw both chair conformations of methylcyclohexane,2026-12-21,0,10
B1,Biology,Explain why replication needs a primer,2026-12-16,2,5
P1,Physics,Derive the constant acceleration equations,2026-12-21,1,8
```

Give each question a unique ID. Record its last attempt as YYYY-MM-DD, consecutive correct attempts as streak and estimated whole minutes. After practice, edit a personal copy to update the date and increment the streak on a correct answer or reset it to zero on a miss. Review intervals are 1, 3, 7, 14 and then 30 days for streaks 0 through 4 and higher. These are adjustable in the source and are only a planning heuristic. The tool sorts by days overdue, then lower streak, then ID. It skips tasks that do not fit. Without flags it uses the local date and 25 minutes.

## Contribute

Browse [20 improvement ideas](ISSUES.md) and the [contribution guide](CONTRIBUTING.md). Run `python -m unittest -v` before submitting changes.

[MIT license](LICENSE)
