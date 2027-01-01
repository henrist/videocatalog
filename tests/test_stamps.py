from datetime import date

import pytest

from videocatalog.catalog import merge_dates
from videocatalog.stamps import believable, parse_stamp, without_misread


@pytest.mark.parametrize(
    ("text", "meant"),
    [
        ("29. 5.93", date(1993, 5, 29)),
        ("17 3 2000", date(2000, 3, 17)),
        ("29.12,94", date(1994, 12, 29)),
        ("1. 1.87", None),  # a clock nobody has set
        ("31. 2.93", None),
        ("18:50:52", None),
        ("N 21.30 SUNDAY", None),
        ("20.05", None),
    ],
)
def test_reads_dates_as_cameras_write_them(text, meant):
    assert parse_stamp(text) == meant


def test_years_far_from_the_label_are_a_wrong_clock():
    stamps = [{"time": 1, "date": "1987-12-12"}, {"time": 2, "date": "2000-01-31"}]
    assert believable(stamps, {1987, 1988}) == stamps[:1]
    assert believable(stamps, set()) == stamps


@pytest.mark.parametrize(
    ("said", "fits"),
    [("1993-06-01", True), ("1993-12-24", False), ("1993-05-01", False)],
)
def test_what_is_said_must_fit_what_is_seen(said, fits):
    seen = [{"time": 10, "date": "1993-05-17"}, {"time": 90, "date": "1993-06-18"}]
    heard = {"time": 50, "date": said}
    assert (heard in merge_dates(seen, [heard])) == fits


def test_said_outside_what_is_seen():
    seen = [{"time": 10, "date": "1993-05-17"}]
    early, late = {"time": 1, "date": "1993-05-01"}, {"time": 20, "date": "1993-06-01"}
    assert merge_dates(seen, [early, late]) == [early, *seen, late]
    assert merge_dates([], [early]) == [early]
    assert (
        merge_dates(seen, [{**early, "date": "1993-06-01"}, {**late, "date": "1993-05-01"}]) == seen
    )


def test_a_copy_of_an_older_tape_goes_back_in_time():
    seen = [{"time": 10, "date": "1993-05-17"}, {"time": 90, "date": "1990-06-18"}]
    heard = {"time": 50, "date": "1990-06-01"}
    assert heard in merge_dates(seen, [heard])


def test_a_date_in_the_middle_of_another_is_misread():
    right, wrong, later = date(1993, 6, 18), date(1993, 6, 8), date(1993, 7, 27)
    once = date(1993, 7, 1)
    found = [(10, right), (20, wrong), (30, right), (40, wrong), (50, right)]
    found += [(60, once), (70, later), (80, later)]
    assert without_misread(found) == [(t, d) for t, d in found if d in (right, later)]


def test_an_older_copy_in_the_middle_is_kept():
    day, older = date(1993, 6, 18), date(1990, 5, 2)
    found = [(10, day), (20, day), (30, older), (40, older), (50, day)]
    assert without_misread(found) == found
