"""Plan a timed review of missed questions."""
from datetime import date

FIELDS = "id subject prompt reviewed streak minutes"
RESULT_FIELDS = "id result"


def analyze(rows, today=None, budget=25, subjects=None):
    day = date.fromisoformat(today) if today else date.today()
    if budget < 1:
        raise ValueError("budget must be positive")
    selected = set(subjects or ())
    due, seen = [], set()
    for row in rows:
        key = row["id"]
        streak, cost = int(row["streak"]), int(row["minutes"])
        last = date.fromisoformat(row["reviewed"])
        if key in seen or last > day or streak < 0 or cost < 1:
            raise ValueError(f"check ID, date, streak and time for {key}")
        seen.add(key)
        if selected and row["subject"] not in selected:
            continue
        wait = (1, 3, 7, 14, 30)[min(streak, 4)]
        overdue = (day - last).days - wait
        if overdue >= 0:
            due.append(dict(id=key, subject=row["subject"], prompt=row["prompt"],
                            minutes=cost, days_overdue=overdue, streak=streak))
    plan, deferred = [], []
    remaining = budget
    for item in sorted(due, key=lambda x: (-x["days_overdue"], x["streak"], x["id"])):
        if item["minutes"] <= remaining:
            plan.append(item)
            remaining -= item["minutes"]
        else:
            deferred.append(item["id"])
    return dict(day=str(day), minutes=budget - remaining, plan=plan, deferred=deferred)


def record(rows, results, today=None):
    day = analyze(rows, today)["day"]  # also checks the original rows
    known, outcomes = {row["id"] for row in rows}, {}
    for row in results:
        key, result = row["id"], row["result"]
        if key not in known:
            raise ValueError(f"unknown ID in results: {key}")
        if key in outcomes:
            raise ValueError(f"duplicate ID in results: {key}")
        if result not in ("correct", "missed"):
            raise ValueError(f"result for {key} must be correct or missed")
        outcomes[key] = result
    updated = []
    for row in rows:
        row = dict(row)
        if row["id"] in outcomes:
            correct = outcomes[row["id"]] == "correct"
            row.update(reviewed=day, streak=str(int(row["streak"]) + 1 if correct else 0))
        updated.append(row)
    return updated


def options(parser):
    parser.add_argument("--today", help="YYYY-MM-DD, defaults to local date")
    parser.add_argument("--budget", type=int, default=25, help="minutes")
    parser.add_argument("--subject", dest="subjects", action="append", metavar="SUBJECT",
                        help="include this subject in the plan (repeat for more subjects)")
    parser.add_argument("--results", metavar="FILE",
                        help="CSV with id,result columns, each result correct or missed")
    parser.add_argument("--output", metavar="FILE", help="new CSV for the updated questions")


def render(report):
    lines = [f"{report['day']} • {report['minutes']} minutes planned"]
    for item in report["plan"]:
        lines.append(f"[ ] {item['id']} ({item['minutes']} min) {item['subject']} — {item['prompt']}")
    if report["deferred"]:
        lines.append("Due but deferred: " + ", ".join(report["deferred"]))
    return "\n".join(lines)


def load(path, fields=FIELDS):
    import csv

    with open(path, encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        if reader.fieldnames != fields.split():
            raise ValueError(f"expected header {','.join(fields.split())}")
        rows = []
        for row in reader:
            if None in row or not all(v and v.strip() for v in row.values()):
                raise ValueError(f"missing or extra field near line {reader.line_num}")
            rows.append({k: v.strip() for k, v in row.items()})
        if not rows:
            raise ValueError("no data rows")
        return rows


def save(path, rows):
    import csv
    import os

    with open(path, "x", encoding="utf-8", newline="") as stream:
        try:
            writer = csv.DictWriter(stream, FIELDS.split())
            writer.writeheader()
            writer.writerows(rows)
            stream.flush()
            if load(path) != rows:
                raise ValueError(f"could not verify {path}")
        except BaseException:
            stream.close()
            os.remove(path)
            raise


def main():
    import argparse
    import csv
    import json

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file")
    parser.add_argument("--json", action="store_true")
    options(parser)
    args = vars(parser.parse_args())
    path = args.pop("file")
    as_json = args.pop("json")
    results, output = args.pop("results"), args.pop("output")
    if (results is None) != (output is None):
        parser.error("use --results and --output together")
    try:
        rows = load(path)
        if results is not None:
            rows = record(rows, load(results, RESULT_FIELDS), args["today"])
        report = analyze(rows, **args)
        if output is not None:
            save(output, rows)
    except (OSError, ValueError, csv.Error, OverflowError) as error:
        parser.error(str(error))
    print(json.dumps(report, indent=2) if as_json else render(report))


if __name__ == "__main__":
    main()
