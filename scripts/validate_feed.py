"""Check official-prices.json before it reaches the app.

Usage:  python scripts/validate_feed.py [official-prices.json] [official-prices.schema.json]
                                        [--max-age-days N]

1. The file must match the JSON Schema (fields, types, item names, date and
   link formats).
2. Then the rules a schema can't express:
   - min <= max in every range
   - no item appears twice for the same date
   - ranges are sorted by date, then item
   - newest_date is the newest date in ranges
   - generated_at is not before newest_date

With --max-age-days N it also fails when the newest TCB list is more than N days
older than today (Dhaka time): the daily update has stopped.

Problems are printed as GitHub Actions errors and make the script exit with 1.
An item with no range on the newest date is only a warning: TCB's list can
leave an item out on some days.
"""

import argparse
import json
import sys
from datetime import date, datetime, timedelta, timezone

import jsonschema

DEFAULT_FILE = "official-prices.json"
DEFAULT_SCHEMA = "official-prices.schema.json"
DHAKA = timezone(timedelta(hours=6))


def schema_problems(data, schema):
    validator = jsonschema.Draft202012Validator(
        schema, format_checker=jsonschema.Draft202012Validator.FORMAT_CHECKER
    )
    problems = []
    for error in sorted(validator.iter_errors(data), key=lambda e: list(e.path)):
        where = "/".join(str(part) for part in error.path) or "(top level)"
        problems.append(f"{where}: {error.message}")
    return problems


def rule_problems(data):
    problems = []
    ranges = data["ranges"]

    for number, entry in enumerate(ranges):
        if entry["min"] > entry["max"]:
            problems.append(
                f"ranges/{number}: min {entry['min']} is more than max {entry['max']}"
                f" ({entry['item']}, {entry['date']})"
            )

    keys = [(entry["date"], entry["item"]) for entry in ranges]
    seen = set()
    for number, key in enumerate(keys):
        if key in seen:
            problems.append(f"ranges/{number}: {key[1]} on {key[0]} appears more than once")
        seen.add(key)
    if keys != sorted(keys):
        first_wrong = next(n for n in range(1, len(keys)) if keys[n] < keys[n - 1])
        problems.append(f"ranges/{first_wrong}: ranges are not sorted by date, then item")

    newest = max(entry["date"] for entry in ranges)
    if data["newest_date"] != newest:
        problems.append(
            f"newest_date: is {data['newest_date']}, but the newest range is from {newest}"
        )

    try:
        built = datetime.fromisoformat(data["generated_at"]).date()
    except ValueError:
        built = None  # the schema check already reported it
    if built is not None and built.isoformat() < data["newest_date"]:
        problems.append(
            f"generated_at: {data['generated_at']} is before newest_date {data['newest_date']}"
        )
    return problems


def warnings_for(data):
    """Things worth a look that don't make the file wrong."""
    ranges = data["ranges"]
    newest = data["newest_date"]
    items = {entry["item"] for entry in ranges}
    newest_items = {entry["item"] for entry in ranges if entry["date"] == newest}
    return [
        f"{item} has no range on the newest date, {newest}" for item in sorted(items - newest_items)
    ]


def validate(data, schema):
    """List of problems with the prices file; empty when it is fine."""
    problems = schema_problems(data, schema)
    if problems:
        return problems  # the other rules assume the shape is right
    return rule_problems(data)


def staleness_problem(data, max_age_days, today=None):
    """A problem text if the newest list is older than max_age_days, else None."""
    today = today or datetime.now(DHAKA).date()
    age = (today - date.fromisoformat(data["newest_date"])).days
    if age > max_age_days:
        return (
            f"newest_date: {data['newest_date']} is {age} days old (limit {max_age_days}),"
            " so the daily update has stopped"
        )
    return None


def main(arguments):
    parser = argparse.ArgumentParser(description="Check the BazarDor prices file.")
    parser.add_argument("file", nargs="?", default=DEFAULT_FILE)
    parser.add_argument("schema", nargs="?", default=DEFAULT_SCHEMA)
    parser.add_argument("--max-age-days", type=int, metavar="N")
    options = parser.parse_args(arguments)
    file_name = options.file

    with open(options.schema, encoding="utf-8") as file:
        schema = json.load(file)
    try:
        with open(file_name, encoding="utf-8") as file:
            data = json.load(file)
    except (OSError, ValueError) as error:
        print(f"::error file={file_name}::Can't read {file_name}: {error}")
        return 1

    problems = validate(data, schema)
    if not problems and options.max_age_days is not None:
        stale = staleness_problem(data, options.max_age_days)
        if stale:
            problems.append(stale)
    for problem in problems:
        print(f"::error file={file_name}::{problem}")
    if problems:
        print(f"{file_name}: {len(problems)} problem(s)")
        return 1
    for warning in warnings_for(data):
        print(f"::warning file={file_name}::{warning}")
    ranges = data["ranges"]
    days = len({entry["date"] for entry in ranges})
    print(f"{file_name} is valid: {len(ranges)} ranges over {days} TCB lists, ", end="")
    print(f"newest {data['newest_date']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
