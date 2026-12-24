"""Plan a timed review of missed questions."""
from datetime import date, timedelta

FIELDS = "id subject prompt reviewed streak minutes"
TAG_FIELDS = "id tag"
RESULT_FIELDS = "id result"
HINT_FIELDS = "id hint"
INTERVALS = (1, 3, 7, 14, 30)


def invalid(record, column, problem):
    return ValueError(f"record {record}, column {column}: {problem}")


def convert(row, record, column, parse, expected):
    try:
        return parse(row[column])
    except ValueError:
        raise invalid(record, column, f"expected {expected}") from None


def forecast(cards, day):
    """Group (due date, streak, ID) tuples into seven days, overdue cards first."""
    week = [dict(day=str(day + timedelta(days=n)), ids=[]) for n in range(7)]
    for due, _, key in sorted(cards):
        offset = max((due - day).days, 0)
        if offset < 7:
            week[offset]["ids"].append(key)
    return week


def find_duplicates(rows):
    """Group IDs whose prompts match within a subject, ignoring case and spacing."""
    groups = {}
    for row in rows:
        prompt = " ".join(row["prompt"].split()).casefold()
        groups.setdefault((row["subject"], prompt), []).append(row["id"])
    return [dict(subject=subject, ids=ids)
            for (subject, _), ids in groups.items() if len(ids) > 1]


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


def pick(due, budget, count=None, round_robin=False, break_after=None, break_minutes=5):
    """Choose cards that fit, taking one per subject per round if asked."""
    limit = len(due) if count is None else count
    queues = {}
    for item in due:
        queues.setdefault(item["subject"] if round_robin else None, []).append(item)
    waiting = list(queues.values())
    plan, worked = [], 0
    while waiting and len(plan) < limit:
        for queue in waiting:
            # A card that does not fit gives its turn to the next in its subject.
            while queue and len(plan) < limit:
                item = queue.pop(0)
                pause = break_minutes if break_after is not None and worked >= break_after else 0
                if pause + item["minutes"] <= budget:
                    if pause:
                        item["break_before"] = pause
                        worked = 0
                    plan.append(item)
                    budget -= pause + item["minutes"]
                    worked += item["minutes"]
                    break
        waiting = [queue for queue in waiting if queue]
    return plan


def rank(rows, day, subjects=None, intervals=INTERVALS, tags=None, mappings=None):
    """Check every card and sort the selected ones by urgency."""
    if not intervals or intervals[0] < 1 or any(a >= b for a, b in zip(intervals, intervals[1:])):
        raise ValueError("intervals must be positive and increasing, e.g. 2,5")
    selected = set(subjects or ())
    wanted = set(tags or ())
    if wanted and mappings is None:
        raise ValueError("--tag needs a --tags file")
    tagged = {row["id"] for row in mappings or () if row["tag"] in wanted}
    cards, seen = [], set()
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
        if wanted and key not in tagged:
            continue
        overdue = (day - last).days - intervals[min(streak, len(intervals) - 1)]
        cards.append(dict(id=key, subject=row["subject"], prompt=row["prompt"],
                          minutes=cost, days_overdue=overdue, streak=streak))
    unknown = {row["id"] for row in mappings or ()} - seen
    if unknown:
        raise ValueError(f"unknown ID in tags file: {', '.join(sorted(unknown))}")
    return sorted(cards, key=lambda x: (-x["days_overdue"], x["streak"], x["id"]))


def analyze(rows, today=None, budget=25, subjects=None, count=None, **details):
    report, _, _ = _analyze_with_details(rows, today, budget, subjects, count, **details)
    return report


def _analyze_with_details(rows, today, budget, subjects, count, duplicates=False,
                          week=False, intervals=INTERVALS, due_minutes=False,
                          tags=None, mappings=None, break_after=None, break_minutes=None,
                          round_robin=False, maximize=False):
    day = date.fromisoformat(today) if today else date.today()
    if budget < 1:
        raise ValueError("budget must be positive")
    if count is not None and count < 1:
        raise ValueError("count must be positive")
    if break_after is None and break_minutes is not None:
        raise ValueError("--break-minutes needs --break-after")
    if break_minutes is None:
        break_minutes = 5
    if break_minutes < 1 or (break_after is not None and break_after < 1):
        raise ValueError("break times must be positive")
    cards = rank(rows, day, subjects, intervals, tags, mappings)
    due = [card for card in cards if card["days_overdue"] >= 0]
    tomorrow = [{name: value for name, value in card.items() if name != "days_overdue"}
                for card in cards if card["days_overdue"] == -1]
    backlog = sum(item["minutes"] for item in due)
    if maximize and break_after is not None:
        raise ValueError("--maximize cannot be combined with --break-after")
    chosen = fit_most(due, budget, count) if maximize else {item["id"] for item in due}
    plan = pick([item for item in due if item["id"] in chosen], budget, count, round_robin, break_after, break_minutes)
    planned = {item["id"] for item in plan}
    deferred = [item["id"] for item in due if item["id"] not in planned]
    used = sum(item["minutes"] + item.get("break_before", 0) for item in plan)
    report = dict(day=str(day), minutes=used, plan=plan, deferred=deferred)
    if due_minutes:
        report["due_minutes"] = backlog
    if week:
        report["week"] = forecast(((day - timedelta(days=card["days_overdue"]), card["streak"], card["id"])
                                   for card in cards), day)
    if duplicates:
        shown = {card["id"] for card in cards}
        report["duplicates"] = find_duplicates(row for row in rows if row["id"] in shown)
    return report, backlog, tomorrow


def schedule(rows, exam, today=None, budget=25, subjects=None, **filters):
    """Place each card once, on the first day before the exam with room for it."""
    day = date.fromisoformat(today) if today else date.today()
    exam_day = date.fromisoformat(exam)
    if budget < 1:
        raise ValueError("budget must be positive")
    if exam_day <= day:
        raise ValueError("exam date must be after today")
    days, unplaced = [], []
    for item in rank(rows, day, subjects, **filters):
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


def parse_intervals(value):
    import argparse

    tokens = [token.strip() for token in value.split(",")]
    if not all(token.isascii() and token.isdigit() for token in tokens):
        raise argparse.ArgumentTypeError("expected whole days separated by commas, e.g. 2,5")
    return tuple(int(token) for token in tokens)


def options(parser):
    parser.add_argument("--today", help="YYYY-MM-DD, defaults to local date")
    parser.add_argument("--budget", type=int, default=25, help="minutes")
    parser.add_argument("--count", type=int, help="maximum number of scheduled questions")
    parser.add_argument("--subject", dest="subjects", action="append", metavar="SUBJECT",
                        help="include this subject in the plan (repeat for more subjects)")
    parser.add_argument("--tags", dest="tag_file", metavar="FILE",
                        help="CSV with id,tag columns, one tag per row")
    parser.add_argument("--tag", dest="tags", action="append", metavar="TAG",
                        help="include questions with this tag, needs --tags (repeat for more tags)")
    parser.add_argument("--results", metavar="FILE",
                        help="CSV with id,result columns, each result correct or missed")
    parser.add_argument("--output", metavar="FILE", help="new CSV for the updated questions")
    parser.add_argument("--exam", metavar="YYYY-MM-DD",
                        help="spread one pass over all cards across the days before this date")
    parser.add_argument("--progress", metavar="FILE",
                        help="save the plan here, or resume it if the file exists")
    parser.add_argument("--done", action="append", default=[], metavar="ID",
                        help="mark a card in the saved plan as done (repeat for more cards)")
    parser.add_argument("--maximize", action="store_true",
                        help="fit as many questions as possible, then the most overdue days")
    parser.add_argument("--round-robin", action="store_true",
                        help="take turns between subjects")
    parser.add_argument("--break-after", type=int, metavar="N",
                        help="take a break after at least N minutes of work")
    parser.add_argument("--break-minutes", type=int, metavar="M",
                        help="length of each break, defaults to 5")
    parser.add_argument("--intervals", type=parse_intervals, default=INTERVALS, metavar="DAYS",
                        help="increasing days between reviews by streak (default: 1,3,7,14,30)")
    parser.add_argument("--week", action="store_true",
                        help="also list cards by next due date for seven days")
    parser.add_argument("--duplicates", action="store_true",
                        help="also list repeated prompts within a subject")


def render_item(item):
    return f"[ ] {item['id']} ({item['minutes']} min) {item['subject']} — {item['prompt']}"


def render_schedule(report):
    lines = [f"Exam on {report['exam']}"]
    for day in report["days"]:
        lines.append(f"{day['day']} • {day['minutes']} minutes planned")
        lines.extend(render_item(item) for item in day["cards"])
    if report["unplaced"]:
        lines.append("Did not fit before the exam: " + ", ".join(report["unplaced"]))
    return "\n".join(lines)


def render(report, explain=False, *, round_robin=False, budget=None, backlog=None, tomorrow=None):
    state = "left" if "done" in report else "planned"
    lines = [f"{report['day']} • {report['minutes']} minutes {state}"]
    lines.extend(f"Warning: {warning}" for warning in report.get("warnings", ()))
    if "due_minutes" in report:
        lines.append(f"{report['due_minutes']} minutes due")
    if explain:
        order = "Subjects take turns, most overdue first within each." if round_robin else "Most overdue first."
        lines.append(f"{order} Ties go to the lower streak, then ascending ID.")
    for item in report["plan"]:
        if "break_before" in item:
            lines.append(f"    Break ({item['break_before']} min)")
        lines.append(render_item(item))
        if explain:
            days = item["days_overdue"]
            due = f"{days} day{'s' if days != 1 else ''} overdue"
            if days == 0:
                due = f"Due today ({due})"
            lines.append(f"    {due}, streak {item['streak']}")
    if report.get("done"):
        lines.append("Done: " + ", ".join(report["done"]))
    if budget is not None:
        remaining = budget - report["minutes"]
        unit = "minute" if remaining == 1 else "minutes"
        lines.append(f"{remaining} {unit} remaining")
    if report["deferred"]:
        lines.append("Due but deferred: " + ", ".join(report["deferred"]))
    if backlog is not None:
        unit = "minute" if backlog == 1 else "minutes"
        lines.append(f"Backlog: {backlog} {unit} due")
    if tomorrow is not None:
        lines.extend(["", "Due tomorrow:"])
        if not tomorrow:
            lines.append("No questions due tomorrow.")
        for item in tomorrow:
            lines.append(f"{item['id']} ({item['minutes']} min) {item['subject']} — {item['prompt']}")
    if "week" in report:
        lines.append("Next seven days:")
        for entry in report["week"]:
            lines.append(f"  {entry['day']}  {', '.join(entry['ids']) or 'none'}")
    if "duplicates" in report:
        lines.append("Repeated prompts:")
        lines.extend(f"  {group['subject']}: {', '.join(group['ids'])}"
                     for group in report["duplicates"])
        if not report["duplicates"]:
            lines.append("  none")
    return "\n".join(lines)


def escape_markdown(text):
    # Keep multiline CSV fields on one line so they cannot add list items.
    text = " ".join(text.splitlines())
    return "".join("\\" + char if char in "\\`*_{}[]()#+!|~<>&" else char for char in text)


def render_markdown(report):
    lines = [f"# Review for {report['day']}", "", f"{report['minutes']} minutes planned"]
    groups = {}
    for item in report["plan"]:
        groups.setdefault(item["subject"], []).append(item)
    if not groups:
        lines.extend(["", "No questions scheduled."])
    for subject, items in groups.items():
        lines.extend(["", "## " + escape_markdown(subject), ""])
        for item in items:
            key = escape_markdown(item["id"])
            prompt = escape_markdown(item["prompt"])
            lines.append(f"- [ ] {key} ({item['minutes']} min) — {prompt}")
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
    print(f"{report['day']} • {report['minutes']} minutes {'left' if 'done' in report else 'planned'}")
    for item in report["plan"]:
        if "break_before" in item:
            print(f"    Break ({item['break_before']} min)")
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
    parser.add_argument("--tomorrow", action="store_true",
                        help="preview questions due tomorrow in plain text")
    parser.add_argument("--backlog", action="store_true",
                        help="show total minutes due in plain text, including deferred questions")
    parser.add_argument("--explain", action="store_true",
                        help="show review order, overdue days and streaks in plain text")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--json", action="store_true")
    output.add_argument("--markdown", action="store_true", help="print a Markdown checklist by subject")
    parser.add_argument("--due-minutes", action="store_true", help="show total minutes due before budgeting")
    parser.add_argument("--interactive", action="store_true",
                        help="step through the plan one question at a time")
    parser.add_argument("--hints", metavar="FILE",
                        help="CSV with id,hint columns, needs --interactive")
    options(parser)
    args = vars(parser.parse_args())
    path = args.pop("file")
    show_tomorrow = args.pop("tomorrow")
    show_backlog = args.pop("backlog")
    explain = args.pop("explain")
    as_json = args.pop("json")
    as_markdown = args.pop("markdown")
    interactive, hint_file = args.pop("interactive"), args.pop("hints")
    if hint_file is not None and not interactive:
        parser.error("--hints needs --interactive")
    if interactive and (as_json or as_markdown):
        parser.error("--interactive cannot be combined with --json or --markdown")
    tag_file = args.pop("tag_file")
    results, output = args.pop("results"), args.pop("output")
    if (results is None) != (output is None):
        parser.error("use --results and --output together")
    exam = args.pop("exam")
    allowed = ("today", "budget", "subjects", "tags", "intervals")
    if exam is not None and (interactive or as_markdown or explain or show_backlog or show_tomorrow
                             or any(value != parser.get_default(name)
                                    for name, value in args.items() if name not in allowed)):
        parser.error("--exam only works with --today, --budget, --subject, --tags, --tag, "
                     "--intervals, --results, --output and --json")
    progress, done = args.pop("progress"), args.pop("done")
    if done and progress is None:
        parser.error("--done needs --progress")
    if progress is not None and args["break_after"] is not None:
        parser.error("--progress cannot be combined with --break-after")
    try:
        args["mappings"] = load(tag_file, TAG_FIELDS) if tag_file is not None else None
        rows = load(path)
        hints = match_hints(rows, load(hint_file, HINT_FIELDS)) if hint_file is not None else {}
        if results is not None:
            rows = record(rows, load(results, RESULT_FIELDS), args["today"])
        if exam is None:
            report, backlog, tomorrow = _analyze_with_details(rows, **args)
        else:
            report = schedule(rows, exam, mappings=args["mappings"], **{name: args[name] for name in allowed})
        if progress is not None:
            saved = read_progress(progress)
            is_new = saved is None
            if is_new:
                saved = dict(day=report["day"], plan=report["plan"],
                             deferred=report["deferred"], done=[])
            report = {**report, **resume(rows, saved, done)}
            if is_new or report["done"] != saved["done"]:
                write_progress(progress, dict(saved, done=report["done"]))
        if output is not None:
            save(output, rows)
    except (OSError, ValueError, csv.Error, OverflowError) as error:
        parser.error(str(error))
    if interactive:
        review(report, hints)
    elif as_json:
        print(json.dumps(report, indent=2))
    elif as_markdown:
        print(render_markdown(report))
    elif exam is not None:
        print(render_schedule(report))
    else:
        print(render(report, explain=explain, round_robin=args["round_robin"], budget=args["budget"] if progress is None else None,
                     backlog=backlog if show_backlog else None,
                     tomorrow=tomorrow if show_tomorrow else None))


if __name__ == "__main__":
    main()
