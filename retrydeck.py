"""Plan a timed review of missed questions."""
from datetime import date, timedelta

FIELDS = "id subject prompt reviewed streak minutes"


def rank(rows, day, subjects=None):
    """Check every card and sort the selected ones by urgency."""
    selected = set(subjects or ())
    cards, seen = [], set()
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
        cards.append(dict(id=key, subject=row["subject"], prompt=row["prompt"],
                          minutes=cost, days_overdue=overdue, streak=streak))
    return sorted(cards, key=lambda x: (-x["days_overdue"], x["streak"], x["id"]))


def analyze(rows, today=None, budget=25, subjects=None):
    day = date.fromisoformat(today) if today else date.today()
    if budget < 1:
        raise ValueError("budget must be positive")
    plan, deferred = [], []
    remaining = budget
    for item in rank(rows, day, subjects):
        if item["days_overdue"] < 0:
            continue
        if item["minutes"] <= remaining:
            plan.append(item)
            remaining -= item["minutes"]
        else:
            deferred.append(item["id"])
    return dict(day=str(day), minutes=budget - remaining, plan=plan, deferred=deferred)


def schedule(rows, exam, today=None, budget=25, subjects=None):
    """Place each card once, on the first day before the exam with room for it."""
    day = date.fromisoformat(today) if today else date.today()
    exam_day = date.fromisoformat(exam)
    if budget < 1:
        raise ValueError("budget must be positive")
    if exam_day <= day:
        raise ValueError("exam date must be after today")
    days, unplaced = [], []
    for item in rank(rows, day, subjects):
        cost = item["minutes"]
        slot = next((d for d in days if d["minutes"] + cost <= budget), None)
        if slot is None:
            if cost > budget or len(days) == (exam_day - day).days:
                unplaced.append(item["id"])
                continue
            slot = dict(day=str(day + timedelta(days=len(days))), minutes=0, cards=[])
            days.append(slot)
        slot["cards"].append(item)
        slot["minutes"] += cost
    return dict(day=str(day), exam=str(exam_day), days=days, unplaced=unplaced)


def options(parser):
    parser.add_argument("--today", help="YYYY-MM-DD, defaults to local date")
    parser.add_argument("--budget", type=int, default=25, help="minutes")
    parser.add_argument("--subject", dest="subjects", action="append", metavar="SUBJECT",
                        help="include this subject in the plan (repeat for more subjects)")
    parser.add_argument("--exam", metavar="YYYY-MM-DD",
                        help="spread one pass over all cards across the days before this date")


def checkbox(item):
    return f"[ ] {item['id']} ({item['minutes']} min) {item['subject']} — {item['prompt']}"


def render_schedule(report):
    lines = [f"Exam on {report['exam']}"]
    for day in report["days"]:
        lines.append(f"{day['day']} • {day['minutes']} minutes planned")
        lines.extend(checkbox(item) for item in day["cards"])
    if report["unplaced"]:
        lines.append("Did not fit before the exam: " + ", ".join(report["unplaced"]))
    return "\n".join(lines)


def render(report):
    lines = [f"{report['day']} • {report['minutes']} minutes planned"]
    lines.extend(checkbox(item) for item in report["plan"])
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
    exam = args.pop("exam")
    show = render if exam is None else render_schedule
    try:
        rows = load(path)
        report = analyze(rows, **args) if exam is None else schedule(rows, exam, **args)
    except (OSError, ValueError, csv.Error, OverflowError) as error:
        parser.error(str(error))
    print(json.dumps(report, indent=2) if as_json else show(report))


if __name__ == "__main__":
    main()
