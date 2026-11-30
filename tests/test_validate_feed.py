import copy
import json
from pathlib import Path

import pytest

import validate_feed

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = json.loads((ROOT / "official-prices.schema.json").read_text(encoding="utf-8"))
URL = "https://example.org/tcb/list.xlsx"


def entry(day, item, low, high):
    return {"item": item, "date": day, "min": low, "max": high, "source_url": URL}


@pytest.fixture
def feed():
    """A small valid file: two TCB lists, two items each."""
    return {
        "version": 1,
        "source": "tcb",
        "attribution": "Official price ranges: Trading Corporation of Bangladesh (tcb.gov.bd).",
        "generated_at": "2026-11-24T17:30:00+06:00",
        "newest_date": "2026-11-24",
        "ranges": [
            entry("2026-11-23", "Onion (Local)", 45.0, 55.0),
            entry("2026-11-23", "Potato", 25.0, 30.0),
            entry("2026-11-24", "Onion (Local)", 45.0, 55.0),
            entry("2026-11-24", "Potato", 25.0, 30.0),
        ],
    }


def test_the_published_file_is_valid():
    data = json.loads((ROOT / "official-prices.json").read_text(encoding="utf-8"))
    assert validate_feed.validate(data, SCHEMA) == []


def test_a_small_valid_file(feed):
    assert validate_feed.validate(feed, SCHEMA) == []
    assert validate_feed.warnings_for(feed) == []


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (lambda d: d.update(version=2), "version"),
        (lambda d: d.pop("attribution"), "'attribution' is a required property"),
        (lambda d: d.update(extra=True), "'extra' was unexpected"),
        (lambda d: d.update(generated_at="2026-11-24 17:30"), "generated_at"),
        (lambda d: d["ranges"][0].update(item="Mango"), "ranges/0/item"),
        (lambda d: d["ranges"][1].update(date="2026-02-30"), "ranges/1/date"),
        (lambda d: d["ranges"][2].update(min=0), "ranges/2/min"),
        (lambda d: d["ranges"][3].update(max="55"), "ranges/3/max"),
        (lambda d: d["ranges"][0].update(source_url="http://tcb.gov.bd/x"), "source_url"),
        (lambda d: d.update(ranges=[]), "ranges"),
    ],
)
def test_schema_problems_are_reported(feed, change, expected):
    change(feed)
    problems = validate_feed.validate(feed, SCHEMA)
    assert any(expected in problem for problem in problems), problems


def test_min_above_max(feed):
    feed["ranges"][1]["min"] = 31.0
    assert validate_feed.validate(feed, SCHEMA) == [
        "ranges/1: min 31.0 is more than max 30.0 (Potato, 2026-11-23)"
    ]


def test_an_item_twice_on_one_date(feed):
    feed["ranges"][1] = entry("2026-11-23", "Onion (Local)", 45.0, 55.0)
    problems = validate_feed.validate(feed, SCHEMA)
    assert "ranges/1: Onion (Local) on 2026-11-23 appears more than once" in problems


def test_ranges_out_of_order(feed):
    feed["ranges"].reverse()
    problems = validate_feed.validate(feed, SCHEMA)
    assert "ranges/1: ranges are not sorted by date, then item" in problems


def test_newest_date_must_match_the_ranges(feed):
    feed["newest_date"] = "2026-11-23"
    problems = validate_feed.validate(feed, SCHEMA)
    assert problems[0] == "newest_date: is 2026-11-23, but the newest range is from 2026-11-24"


def test_generated_before_the_newest_list(feed):
    feed["generated_at"] = "2026-11-23T17:30:00+06:00"
    assert validate_feed.validate(feed, SCHEMA) == [
        "generated_at: 2026-11-23T17:30:00+06:00 is before newest_date 2026-11-24"
    ]


def test_an_item_missing_from_the_newest_list_is_only_a_warning(feed):
    del feed["ranges"][3]
    assert validate_feed.validate(feed, SCHEMA) == []
    assert validate_feed.warnings_for(feed) == [
        "Potato has no range on the newest date, 2026-11-24"
    ]


def test_main_exit_codes(tmp_path, feed, capsys):
    good = tmp_path / "good.json"
    good.write_text(json.dumps(feed), encoding="utf-8")
    schema = str(ROOT / "official-prices.schema.json")
    assert validate_feed.main([str(good), schema]) == 0
    assert "is valid: 4 ranges over 2 TCB lists" in capsys.readouterr().out

    bad_feed = copy.deepcopy(feed)
    bad_feed["ranges"][0]["min"] = 99.0
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(bad_feed), encoding="utf-8")
    assert validate_feed.main([str(bad), schema]) == 1
    assert "::error file=" in capsys.readouterr().out

    broken = tmp_path / "broken.json"
    broken.write_text('{"version": 1,', encoding="utf-8")
    assert validate_feed.main([str(broken), schema]) == 1
