"""Plan a timed review of missed questions."""
from datetime import date

FIELDS = "id subject prompt reviewed streak minutes"


def fit_most(cards, budget, count=None):
    """Pick the most cards that fit, then the most overdue days."""
    budget = min(budget, sum(card["minutes"] for card in cards))
    most = len(cards) if count is None else min(count, len(cards))
    # best[n] maps minutes used by n cards to (overdue days, chosen cards).
    best = [{0: (0, ())}] + [{} for _ in range(most)]
    for card in cards:
        for n in range(most, 0, -1):
            for used, (days, chosen) in best[n - 1].items():
                total = used + card["minutes"]
                score = days + card["days_overdue"]
                if total <= budget and score > best[n].get(total, (-1,))[0]:
                    best[n][total] = (score, (card["id"], chosen))
    options = next(level for level in reversed(best) if level)
    used = min(options, key=lambda minutes: (-options[minutes][0], minutes))
    ids, chosen = set(), options[used][1]
    while chosen:
        ids.add(chosen[0])
        chosen = chosen[1]
    return ids


def analyze(rows, today=None, budget=25, subjects=None, count=None, maximize=False):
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
    chosen = fit_most(due, budget, count) if maximize else None
    for item in sorted(due, key=lambda x: (-x["days_overdue"], x["streak"], x["id"])):
        if maximize:
            fits = item["id"] in chosen
        else:
            fits = item["minutes"] <= remaining and (count is None or len(plan) < count)
        if fits:
            plan.append(item)
            remaining -= item["minutes"]
        else:
            deferred.append(item["id"])
    return dict(day=str(day), minutes=budget - remaining, plan=plan, deferred=deferred)


def options(parser):
    parser.add_argument("--today", help="YYYY-MM-DD, defaults to local date")
    parser.add_argument("--budget", type=int, default=25, help="minutes")
    parser.add_argument("--count", type=int, help="maximum number of scheduled questions")
    parser.add_argument("--maximize", action="store_true",
                        help="fit as many questions as possible, then the most overdue days")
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
