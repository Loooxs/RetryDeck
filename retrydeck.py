"""Plan a timed review of missed questions."""
from datetime import date

FIELDS = "id subject prompt reviewed streak minutes"


def find_duplicates(rows):
    """Group IDs whose prompts match within a subject, ignoring case and spacing."""
    groups = {}
    for row in rows:
        prompt = " ".join(row["prompt"].split()).casefold()
        groups.setdefault((row["subject"], prompt), []).append(row["id"])
    return [dict(subject=subject, ids=ids)
            for (subject, _), ids in groups.items() if len(ids) > 1]


def analyze(rows, today=None, budget=25, subjects=None, duplicates=False):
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
    report = dict(day=str(day), minutes=budget - remaining, plan=plan, deferred=deferred)
    if duplicates:
        report["duplicates"] = find_duplicates(
            row for row in rows if not selected or row["subject"] in selected)
    return report


def options(parser):
    parser.add_argument("--today", help="YYYY-MM-DD, defaults to local date")
    parser.add_argument("--budget", type=int, default=25, help="minutes")
    parser.add_argument("--subject", dest="subjects", action="append", metavar="SUBJECT",
                        help="include this subject in the plan (repeat for more subjects)")
    parser.add_argument("--duplicates", action="store_true",
                        help="also list repeated prompts within a subject")


def render(report):
    lines = [f"{report['day']} • {report['minutes']} minutes planned"]
    for item in report["plan"]:
        lines.append(f"[ ] {item['id']} ({item['minutes']} min) {item['subject']} — {item['prompt']}")
    if report["deferred"]:
        lines.append("Due but deferred: " + ", ".join(report["deferred"]))
    if "duplicates" in report:
        lines.append("Repeated prompts:")
        lines.extend(f"  {group['subject']}: {', '.join(group['ids'])}"
                     for group in report["duplicates"])
        if not report["duplicates"]:
            lines.append("  none")
    return "\n".join(lines)


def load(path):
    import csv

    with open(path, encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        if reader.fieldnames != FIELDS.split():
            raise ValueError(f"expected header {','.join(FIELDS.split())}")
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
