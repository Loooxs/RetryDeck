"""Plan a timed review of missed questions."""
from datetime import date

FIELDS = "id subject prompt reviewed streak minutes"
HINT_FIELDS = "id hint"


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


def options(parser):
    parser.add_argument("--today", help="YYYY-MM-DD, defaults to local date")
    parser.add_argument("--budget", type=int, default=25, help="minutes")
    parser.add_argument("--subject", dest="subjects", action="append", metavar="SUBJECT",
                        help="include this subject in the plan (repeat for more subjects)")


def render_item(item):
    return f"[ ] {item['id']} ({item['minutes']} min) {item['subject']} — {item['prompt']}"


def render(report):
    lines = [f"{report['day']} • {report['minutes']} minutes planned"]
    for item in report["plan"]:
        lines.append(render_item(item))
    if report["deferred"]:
        lines.append("Due but deferred: " + ", ".join(report["deferred"]))
    return "\n".join(lines)


def match_hints(rows, hint_rows):
    known, hints = {row["id"] for row in rows}, {}
    for row in hint_rows:
        if row["id"] not in known:
            raise ValueError(f"unknown ID in hints: {row['id']}")
        if row["id"] in hints:
            raise ValueError(f"duplicate ID in hints: {row['id']}")
        hints[row["id"]] = row["hint"]
    return hints


def review(report, hints):
    print(f"{report['day']} • {report['minutes']} minutes planned")
    for item in report["plan"]:
        print(render_item(item))
        while True:
            try:
                command = input("hint, next or quit: ").strip().lower()
            except EOFError:
                print()
                return
            if command == "hint":
                print("Hint: " + hints[item["id"]] if item["id"] in hints else "No hint for this question.")
            elif command == "next":
                break
            elif command == "quit":
                return
            else:
                print("Type hint, next or quit.")
    print("End of plan.")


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


def main():
    import argparse
    import csv
    import json

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--interactive", action="store_true",
                        help="step through the plan one question at a time")
    parser.add_argument("--hints", metavar="FILE",
                        help="CSV with id,hint columns, needs --interactive")
    options(parser)
    args = vars(parser.parse_args())
    path = args.pop("file")
    as_json = args.pop("json")
    interactive, hint_file = args.pop("interactive"), args.pop("hints")
    if hint_file is not None and not interactive:
        parser.error("--hints needs --interactive")
    if interactive and as_json:
        parser.error("--interactive cannot be combined with --json")
    try:
        rows = load(path)
        report = analyze(rows, **args)
        hints = match_hints(rows, load(hint_file, HINT_FIELDS)) if hint_file is not None else {}
    except (OSError, ValueError, csv.Error, OverflowError) as error:
        parser.error(str(error))
    if interactive:
        review(report, hints)
        return
    print(json.dumps(report, indent=2) if as_json else render(report))


if __name__ == "__main__":
    main()
