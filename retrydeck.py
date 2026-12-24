"""Plan a timed review of missed questions."""
from datetime import date

FIELDS = "id subject prompt reviewed streak minutes"


def invalid(record, column, problem):
    return ValueError(f"record {record}, column {column}: {problem}")


def convert(row, record, column, parse, expected):
    try:
        return parse(row[column])
    except ValueError:
        raise invalid(record, column, f"expected {expected}") from None


def analyze(rows, today=None, budget=25, subjects=None):
    day = date.fromisoformat(today) if today else date.today()
    if budget < 1:
        raise ValueError("budget must be positive")
    selected = set(subjects or ())
    due, seen = [], set()
    for record, row in enumerate(rows, 1):
        key = row["id"]
        last = convert(row, record, "reviewed", date.fromisoformat, "a YYYY-MM-DD date")
        streak = convert(row, record, "streak", int, "a whole number")
        cost = convert(row, record, "minutes", int, "a whole number")
        if key in seen:
            raise invalid(record, "id", f"duplicate ID {key!r}")
        if last > day:
            raise invalid(record, "reviewed", f"date is after {day}")
        if streak < 0:
            raise invalid(record, "streak", "must be zero or more")
        if cost < 1:
            raise invalid(record, "minutes", "must be at least 1")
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


def options(parser):
    parser.add_argument("--today", help="YYYY-MM-DD, defaults to local date")
    parser.add_argument("--budget", type=int, default=25, help="minutes")
    parser.add_argument("--subject", dest="subjects", action="append", metavar="SUBJECT",
                        help="include this subject in the plan (repeat for more subjects)")


def render(report):
    lines = [f"{report['day']} • {report['minutes']} minutes planned"]
    for item in report["plan"]:
        lines.append(f"[ ] {item['id']} ({item['minutes']} min) {item['subject']} — {item['prompt']}")
    if report["deferred"]:
        lines.append("Due but deferred: " + ", ".join(report["deferred"]))
    return "\n".join(lines)


def load(path):
    import csv

    with open(path, encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        if reader.fieldnames != FIELDS.split():
            raise ValueError(f"expected header {','.join(FIELDS.split())}")
        rows = []
        try:
            for record, row in enumerate(reader, 1):
                if None in row or not all(v and v.strip() for v in row.values()):
                    raise ValueError(f"record {record}: missing or extra field near line {reader.line_num}")
                rows.append({k: v.strip() for k, v in row.items()})
        except csv.Error as error:
            raise csv.Error(f"record {len(rows) + 1}: {error}") from None
        if not rows:
            raise ValueError("no data rows")
        return rows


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
    try:
        report = analyze(load(path), **args)
    except (OSError, ValueError, csv.Error, OverflowError) as error:
        parser.error(str(error))
    print(json.dumps(report, indent=2) if as_json else render(report))


if __name__ == "__main__":
    main()
