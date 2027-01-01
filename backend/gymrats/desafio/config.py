"""Configuration and date windows for the standalone challenge."""

from __future__ import annotations

import calendar
import json
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ..collection.client import DEFAULT_CHALLENGE_ID


@dataclass(frozen=True)
class Challenge:
    id: int
    name: str
    start: date
    end: date | None
    timezone: str
    participants: dict[str, bool]

    @classmethod
    def read(cls, path: Path) -> Challenge:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            challenge = cls(
                data["challenge_id"],
                data["name"],
                date.fromisoformat(data["start"]),
                date.fromisoformat(data["end"]) if data["end"] is not None else None,
                data["timezone"],
                data["participants"],
            )
            participants = challenge.participants
            if (
                type(challenge.id) is not int
                or challenge.id < 1
                or challenge.id == DEFAULT_CHALLENGE_ID
                or not isinstance(challenge.name, str)
                or not challenge.name.strip()
                or (challenge.end is not None and challenge.end < challenge.start)
                or not isinstance(participants, dict)
                or not participants
                or any(
                    not key.isascii()
                    or not key.isdecimal()
                    or key.startswith("0")
                    or type(bonus) is not bool
                    for key, bonus in participants.items()
                )
            ):
                raise ValueError
            ZoneInfo(challenge.timezone)
        except (KeyError, OSError, TypeError, ValueError, ZoneInfoNotFoundError):
            raise ValueError(
                "Confira o ID, período, fuso e cadastro em challenge.json."
            ) from None
        return challenge


@dataclass(frozen=True)
class Window:
    start: date
    end: date
    annual_start: date
    closed: bool
    partial_day: bool

    @property
    def month(self) -> str:
        return self.start.isoformat()[:7]


def windows(challenge: Challenge, today: date, include_today: bool):
    if today < challenge.start:
        return
    cutoff = (
        today
        if include_today or today.day == 1 or today == challenge.start
        else today - timedelta(days=1)
    )
    last = min(cutoff, challenge.end) if challenge.end else cutoff
    start = challenge.start
    while start <= last:
        month_end = start.replace(day=calendar.monthrange(start.year, start.month)[1])
        period_end = min(month_end, challenge.end) if challenge.end else month_end
        end = min(period_end, last)
        yield Window(
            start=start,
            end=end,
            annual_start=max(challenge.start, date(start.year, 1, 1)),
            closed=period_end < today,
            partial_day=end == today,
        )
        if end == last:
            break
        start = month_end + timedelta(days=1)
