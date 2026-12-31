"""Dates people say while filming, such as "Det er lørdag 14. august 1982"."""

import re
from datetime import date

MONTHS = [
    "januar",
    "februar",
    "mars",
    "april",
    "mai",
    "juni",
    "juli",
    "august",
    "september",
    "oktober",
    "november",
    "desember",
]
WEEKDAYS = ["mandag", "tirsdag", "onsdag", "torsdag", "fredag", "lørdag", "søndag"]
FEASTS = {"julaften": (24, 12), "nyttårsaften": (31, 12)}
SPOKEN = re.compile(
    r"(?:^|\b(?:er|var|på)\s+(?:(?:det|nå|fremdeles|fortsatt|i dag|på)\s+)*)"
    rf"(?:(?P<weekday>{'|'.join(WEEKDAYS)})\s+)?(?:den\s+)?"
    rf"(?:(?P<day>\d{{1,2}})\.?\s+(?P<month>{'|'.join(MONTHS)})|(?P<feast>{'|'.join(FEASTS)}))\b"
    r"(?:\s+(?P<year>(?:19|20)\d\d))?",
    re.IGNORECASE,
)

# How much each doubt counts against a reading. Leaving a date out costs SKIP.
WRONG_YEAR, WRONG_WEEKDAY, OTHER_MONTH, OUTSIDE = 1.5, 1.0, 0.5, 1.0
SKIP = 3.0


def _readings(said: re.Match, years: list[int], known: set[int]) -> list[tuple[date, float]]:
    """Dates that may have been meant. Years are often misheard, and so are June and July."""
    if feast := said["feast"]:
        day, month = FEASTS[feast.lower()]
    else:
        day, month = int(said["day"]), MONTHS.index(said["month"].lower()) + 1
    months = [(month, 0.0)]
    if month in (6, 7):
        months.append((13 - month, OTHER_MONTH))
    found = []
    for year in years:
        for m, doubt in months:
            try:
                meant = date(year, m, day)
            except ValueError:
                continue
            if said["year"] and int(said["year"]) != year:
                doubt += WRONG_YEAR
            if said["weekday"] and WEEKDAYS[meant.weekday()] != said["weekday"].lower():
                doubt += WRONG_WEEKDAY
            if known and year not in known:
                doubt += OUTSIDE
            found.append((meant, doubt))
    return found


def spoken_dates(lines: list[dict], known: set[int]) -> list[dict]:
    """When dates were said, and which. Tapes are filmed in order, so the dates must be too.

    `known` holds the years the tape is known to be from, if any.
    """
    said = [(line["start"], m) for line in lines if (m := SPOKEN.search(line["text"]))]
    heard = {int(m["year"]) for _, m in said if m["year"]}
    years = sorted(known | heard)
    # Cheapest way to read all dates so far, for each date the last one may be.
    best: dict[date, tuple[float, list[dict]]] = {date.min: (0.0, [])}
    for time, match in said:
        after = {last: (cost + SKIP, chosen) for last, (cost, chosen) in best.items()}
        for meant, doubt in _readings(match, years, known):
            cost, chosen = min((b for last, b in best.items() if last <= meant), key=lambda b: b[0])
            if cost + doubt < after.get(meant, (float("inf"),))[0]:
                after[meant] = (cost + doubt, [*chosen, {"time": time, "date": meant.isoformat()}])
        best = after
    return min(best.values(), key=lambda b: b[0])[1]
