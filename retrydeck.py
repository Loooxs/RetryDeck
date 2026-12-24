"""Plan a timed review of missed questions."""
from datetime import date

FIELDS = "id subject prompt reviewed streak minutes"


def analyze(rows, today=None, budget=25, subjects=None, count=None):
    day = date.fromisoformat(today) if today else date.today()
    if budget < 1:
        raise ValueError("budget must be positive")
    if count is not None and count < 1:
        raise ValueError("count must be positive")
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
        if item["minutes"] <= remaining and (count is None or len(plan) < count):
            plan.append(item)
            remaining -= item["minutes"]
        else:
            deferred.append(item["id"])
    return dict(day=str(day), minutes=budget - remaining, plan=plan, deferred=deferred)


def read_progress(path):
    """Return a saved plan, or None if the file does not exist yet."""
    import json

    try:
        with open(path, encoding="utf-8") as stream:
            saved = json.load(stream)
        ids = {item["id"] for item in saved["plan"] if isinstance(item["prompt"], str)}
        valid = (len(ids) == len(saved["plan"]) and set(saved["done"]) <= ids
                 and isinstance(saved["day"], str) and isinstance(saved["deferred"], list))
    except FileNotFoundError:
        return None
    except (ValueError, KeyError, TypeError):
        valid = False
    if not valid:
        raise ValueError(f"{path} is not a RetryDeck progress file")
    return saved


def write_progress(path, saved):
    """Replace the file in one step so an interruption cannot damage it."""
    import json
    import os

    draft = f"{path}.tmp"
    with open(draft, "w", encoding="utf-8") as stream:
        json.dump(saved, stream, indent=2)
    os.replace(draft, path)


def resume(rows, saved, done=()):
    """Mark cards as done and return what is left of a saved plan."""
    planned = [item["id"] for item in saved["plan"]]
    for key in done:
        if key not in planned:
            raise ValueError(f"{key} is not in the saved plan")
    finished = [key for key in planned if key in saved["done"] or key in done]
    deck = {row["id"]: row for row in rows}
    plan, warnings = [], []
    for item in saved["plan"]:
        key = item["id"]
        row = deck.get(key)
        if row is None:
            warnings.append(f"{key} is no longer in the deck")
            continue
        if row["prompt"] != item["prompt"]:
            warnings.append(f"the prompt for {key} changed")
        if key not in finished:
            plan.append(dict(item, subject=row["subject"], prompt=row["prompt"],
                             minutes=int(row["minutes"])))
    return dict(day=saved["day"], minutes=sum(item["minutes"] for item in plan), plan=plan,
                deferred=saved["deferred"], done=finished, warnings=warnings)


def options(parser):
    parser.add_argument("--today", help="YYYY-MM-DD, defaults to local date")
    parser.add_argument("--budget", type=int, default=25, help="minutes")
    parser.add_argument("--count", type=int, help="maximum number of scheduled questions")
    parser.add_argument("--subject", dest="subjects", action="append", metavar="SUBJECT",
                        help="include this subject in the plan (repeat for more subjects)")
    parser.add_argument("--progress", metavar="FILE",
                        help="save the plan here, or resume it if the file exists")
    parser.add_argument("--done", action="append", default=[], metavar="ID",
                        help="mark a card in the saved plan as done (repeat for more cards)")


def render(report):
    state = "left" if "done" in report else "planned"
    lines = [f"{report['day']} • {report['minutes']} minutes {state}"]
    lines.extend(f"Warning: {warning}" for warning in report.get("warnings", ()))
    for item in report["plan"]:
        lines.append(f"[ ] {item['id']} ({item['minutes']} min) {item['subject']} — {item['prompt']}")
    if report.get("done"):
        lines.append("Done: " + ", ".join(report["done"]))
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
    progress = args.pop("progress")
    done = args.pop("done")
    if done and progress is None:
        parser.error("--done needs --progress")
    try:
        rows = load(path)
        report = analyze(rows, **args)
        if progress is not None:
            saved = read_progress(progress)
            is_new = saved is None
            if is_new:
                saved = dict(day=report["day"], plan=report["plan"],
                             deferred=report["deferred"], done=[])
            report = resume(rows, saved, done)
            if is_new or report["done"] != saved["done"]:
                write_progress(progress, dict(saved, done=report["done"]))
    except (OSError, ValueError, csv.Error, OverflowError) as error:
        parser.error(str(error))
    print(json.dumps(report, indent=2) if as_json else render(report))


if __name__ == "__main__":
    main()
