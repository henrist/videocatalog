from videocatalog.spoken import spoken_dates


def dates(*texts, known=frozenset({1982, 1983})):
    lines = [{"start": i, "end": i + 1, "text": text} for i, text in enumerate(texts)]
    return [d["date"] for d in spoken_dates(lines, set(known))]


def test_reads_dates_and_feasts():
    assert dates("Det er lørdag 14. august 1982.", "Det er julaften 1982, og vi er hjemme.") == [
        "1982-08-14",
        "1982-12-24",
    ]


def test_misheard_years_follow_the_dates_around_them():
    assert dates(
        "Det er søndag 8. august 1942.",
        "Det var lørdag 14. august 1982.",
        "Det er lørdag 28. august 1980.",
        "13. oktober 1982.",
    ) == ["1982-08-08", "1982-08-14", "1982-08-28", "1982-10-13"]


def test_the_weekday_tells_june_from_july():
    assert dates("Det er søndag 12. juni 1983.", "Det er fredag 17. juli 1983.") == [
        "1983-06-12",
        "1983-06-17",
    ]


def test_a_date_without_a_year_gets_the_year_of_the_tape():
    assert dates("I dag er det 5. august.", known={1988}) == ["1988-08-05"]


def test_talking_about_a_date_does_not_count():
    assert dates("Jeg skal bli ferdig til 17. mai.", "Da blir det 17. mai.") == []
