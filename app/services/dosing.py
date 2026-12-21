"""Turn a written frequency into the time between doses.

Unclear text returns None. The caller must then say that no reminder was set,
because a guessed interval is worse than none.
"""
import re
from datetime import datetime, timedelta
from typing import Optional

NUMBERS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "eight": 8, "ten": 10, "twelve": 12,
}
NUMBER = r"(\d+|" + "|".join(NUMBERS) + r")"
TIMES_A_DAY = {"once": 1, "twice": 2, "thrice": 3, "od": 1, "bd": 2, "bid": 2, "tds": 3, "tid": 3, "qds": 4, "qid": 4}
DAILY = r"(?:daily|(?:a|per|each|every)\s+day)"


def _number(text: str) -> int:
    return int(text) if text.isdigit() else NUMBERS[text]


def dose_interval(frequency: Optional[str]) -> Optional[timedelta]:
    text = (frequency or "").lower().replace(".", "").strip()
    hours = None

    if re.search(r"\b(needed|prn|week|weekly|month|monthly|alternate|other)\b", text):
        return None
    if match := re.search(rf"\b(?:every|each|q)\s*{NUMBER}\s*(?:h|hrs?|hours?|hourly)\b", text):
        hours = _number(match[1])
    elif match := re.search(rf"\b{NUMBER}\s*(?:times|x)\s*{DAILY}", text):
        times = _number(match[1])
        hours = 24 / times if times else None
    elif match := re.search(rf"\b(once|twice|thrice)\s*{DAILY}", text):
        hours = 24 / TIMES_A_DAY[match[1]]
    elif text in TIMES_A_DAY and text != "once":
        hours = 24 / TIMES_A_DAY[text]
    elif re.fullmatch(r"daily|every day|each day|every morning|every night|nightly", text):
        hours = 24

    if not hours or not 1 <= hours <= 24 * 7:
        return None
    return timedelta(hours=hours)


def first_dose_reminder(frequency: Optional[str], now: datetime) -> Optional[datetime]:
    interval = dose_interval(frequency)
    return now + interval if interval else None


def following_dose(due: datetime, frequency: Optional[str], now: datetime) -> Optional[datetime]:
    """The dose after `due`, on the original timetable, skipping any already in the past."""
    interval = dose_interval(frequency)
    if not interval:
        return None
    due += interval
    while due <= now:
        due += interval
    return due
